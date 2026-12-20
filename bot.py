# -*- coding: utf-8 -*-
# Бот-перекладач Болгарська <-> Українська для Render.com (безкоштовний хостинг)
# Токен береться з змінної оточення TOKEN (задається в налаштуваннях Render)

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
BASE_URL = os.environ.get("RENDER_EXTERNAL_URL", "")  # Render дає це сам
WEBHOOK_PATH = "/webhook"

logging.basicConfig(level=logging.INFO)

bot = Bot(token=TOKEN)
dp = Dispatcher()

# Напрямок перекладу для кожного користувача: 'bg' = болг->укр, 'uk' = укр->болг
user_dir = {}


def keyboard():
    return ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
        [KeyboardButton(text="🔁 Змінити напрямок")],
    ])


async def translate_text(text: str, from_lang: str, to_lang: str) -> str:
    url = f"https://api.mymemory.translated.net/get?q={quote(text)}&langpair={from_lang}|{to_lang}"
    async with aiohttp.ClientSession() as s:
        async with s.get(url, timeout=30) as r:
            data = await r.json()
    if data.get("responseStatus") != 200:
        return "❌ Сервіс перекладу не відповів. Спробуй ще раз."
    return data["responseData"]["translatedText"]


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


async def on_startup(bot_instance):
    if BASE_URL:
        await bot_instance.set_webhook(f"{BASE_URL}{WEBHOOK_PATH}")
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
