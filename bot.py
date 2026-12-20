# -*- coding: utf-8 -*-
# Бот-перекладач Болгарська <-> Українська (Render, безкоштовний)
# Токен задається змінною оточення TOKEN

import logging
import os
from io import BytesIO
from urllib.parse import quote

import aiohttp
import pytesseract
from aiohttp import web
from PIL import Image
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

TOKEN = os.environ["TOKEN"]
BASE_URL = os.environ.get("RENDER_EXTERNAL_URL", "")
WEBHOOK_PATH = "/webhook"

logging.basicConfig(level=logging.INFO)

bot = Bot(token=TOKEN)
dp = Dispatcher()

user_dir = {}

# Запасні безкоштовні сервіси перекладу (якщо один не відповідає — беремо наступний)
LINGVA_HOSTS = [
    "https://lingva.lunar.icu",
    "https://translate.tiekoetter.com",
    "https://lingva.garudalinux.org",
    "https://lingva.pussthecat.org",
]


def keyboard():
    return ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
        [KeyboardButton(text="🔁 Змінити напрямок")],
    ])


async def translate_text(text: str, from_lang: str, to_lang: str) -> str:
    # 1) Google (неофіційна безкоштовна точка)
    try:
        url = (f"https://translate.googleapis.com/translate_a/single?client=gtx"
               f"&sl={from_lang}&tl={to_lang}&dt=t&q={quote(text)}")
        async with aiohttp.ClientSession() as s:
            async with s.get(url, timeout=20) as r:
                if r.status == 200:
                    data = await r.json()
                    out = "".join(p[0] for p in data[0] if p and p[0]).strip()
                    if out:
                        return out
    except Exception:
        pass

    # 2) Lingva (дзеркала Google Перекладача)
    async with aiohttp.ClientSession() as s:
        for host in LINGVA_HOSTS:
            try:
                url = f"{host}/api/v1/{from_lang}/{to_lang}/{quote(text)}"
                async with s.get(url, timeout=15, ssl=False) as r:
                    if r.status == 200:
                        d = await r.json()
                        out = (d.get("translation") or "").strip()
                        if out:
                            return out
            except Exception:
                continue

    # 3) MyMemory (останній шанс)
    try:
        url = (f"https://api.mymemory.translated.net/get?q={quote(text)}"
               f"&langpair={from_lang}|{to_lang}")
        async with aiohttp.ClientSession() as s:
            async with s.get(url, timeout=20) as r:
                data = await r.json()
        if data.get("responseStatus") == 200:
            out = (data["responseData"].get("translatedText") or "").strip()
            if out:
                return out
    except Exception:
        pass

    return "❌ Сервіси перекладу тимчасово недоступні. Спробуй за хвилину."


@dp.message(Command("start"))
async def cmd_start(m: Message):
    user_dir[m.chat.id] = "bg"
    await m.answer(
        "🇧🇬🇺🇦 <b>Привіт!</b> Я перекладаю болгарську ⇄ українську.\n\n"
        "Просто надішли мені:\n"
        "• текст — і я перекладу\n"
        "• фото/скріншот з текстом — я розпізнаю і перекладу\n\n"
        "Кнопка 🔁 міняє напрямок перекладу.",
        reply_markup=keyboard(), parse_mode="HTML"
    )


@dp.message(F.text == "🔁 Змінити напрямок")
async def cmd_swap(m: Message):
    cur = user_dir.get(m.chat.id, "bg")
    user_dir[m.chat.id] = "uk" if cur == "bg" else "bg"
    new = user_dir[m.chat.id]
    label = "Українська ➡ Болгарська" if new == "uk" else "Болгарська ➡ Українська"
    await m.answer(f"Напрямок: <b>{label}</b>", parse_mode="HTML")


@dp.message(F.photo)
async def handle_photo(m: Message):
    status = await m.answer("⏳ Розпізнаю текст на фото...")
    try:
        file = await bot.download(m.photo[-1])
        img = Image.open(BytesIO(file.read()))
        ocr_lang = "bul" if user_dir.get(m.chat.id, "bg") == "bg" else "ukr"
        text = pytesseract.image_to_string(img, lang=ocr_lang).strip()
        if not text:
            await status.edit_text("❌ Текст не розпізнано. Спробуй чіткіше фото.")
            return
        d = user_dir.get(m.chat.id, "bg")
        res = await translate_text(text, d, "uk" if d == "bg" else "bg")
        await status.edit_text(
            f"🔎 Розпізнано:\n<i>{text[:800]}</i>\n\n🇺🇦 Переклад:\n<b>{res}</b>",
            parse_mode="HTML"
        )
    except Exception as e:
        logging.exception("photo error")
        await status.edit_text(f"❌ Помилка: {e}")


@dp.message(F.text)
async def handle_text(m: Message):
    d = user_dir.get(m.chat.id, "bg")
    res = await translate_text(m.text, d, "uk" if d == "bg" else "bg")
    await m.answer(res)


async def on_startup():
    if BASE_URL:
        await bot.set_webhook(f"{BASE_URL}{WEBHOOK_PATH}")
        logging.info("Webhook встановлено: %s%s", BASE_URL, WEBHOOK_PATH)


def main():
    dp.startup.register(on_startup)
    app = web.Application()

    async def health(request):
        return web.Response(text="ok")

    app.router.add_get("/", health)
    SimpleRequestHandler(dispatcher=dp, bot=bot).register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)
    port = int(os.environ.get("PORT", 10000))
    web.run_app(app, host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
