import os
import logging
import asyncio
import aiohttp
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from openai import AsyncOpenAI

# --- Загрузка ключей из переменных окружения ---
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
SPORTWIRE_API_KEY = os.getenv("SPORTWIRE_API_KEY")

# --- Инициализация клиента DeepSeek ---
# DeepSeek API совместим с OpenAI, поэтому мы используем библиотеку openai
deepseek_client = AsyncOpenAI(
    api_key=DEEPSEEK_API_KEY,
    base_url="https://api.deepseek.com"
)

# --- Настройка логирования ---
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

# --- Вспомогательная функция для запроса к SportWire ---
async def fetch_sportwire_data(endpoint: str, params: dict = None):
    """Асинхронный GET-запрос к API SportWire."""
    url = f"https://api.sportwire.ru/v1/{endpoint}"
    headers = {"x-api-key": SPORTWIRE_API_KEY}
    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers, params=params) as response:
            response.raise_for_status()
            return await response.json()

# --- Обработчики команд ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    disclaimer = (
        "Внимание! Данный сервис предоставляет информационно-аналитические данные "
        "на основе статистики и алгоритмов ИИ. Сервис не является букмекерской конторой, "
        "не принимает ставки и не гарантирует выигрыш. Любое решение о ставке "
        "пользователь принимает самостоятельно и под свою ответственность."
    )
    await update.message.reply_text(
        f"Привет! Я бот для спортивной аналитики.\n\n{disclaimer}\n\n"
        "Отправь мне название команды или матча, и я попробую найти данные."
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Просто напиши мне любой вопрос о спорте, и я постараюсь помочь.")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = update.message.text
    await update.message.reply_text("Думаю...")

    # 1. (Опционально) Здесь можно попробовать получить данные от SportWire
    #    на основе пользовательского запроса. Например, найти команду.
    #    sportwire_data = await fetch_sportwire_data("participants/search", {"q": user_text})
    #    context_for_ai = f"Данные из SportWire: {sportwire_data}"

    # 2. Формируем запрос к DeepSeek
    messages = [
        {"role": "system", "content": "Ты — спортивный аналитик. Отвечай кратко и по делу."},
        {"role": "user", "content": user_text}
    ]

    try:
        response = await deepseek_client.chat.completions.create(
            model="deepseek-chat",
            messages=messages,
            stream=False
        )
        ai_reply = response.choices[0].message.content
        await update.message.reply_text(ai_reply[:4096]) # Ограничение длины сообщения в Telegram
    except Exception as e:
        logger.error(f"Ошибка при запросе к DeepSeek: {e}")
        await update.message.reply_text("Произошла ошибка при обработке вашего запроса.")

# --- Основная функция запуска ---
def main():
    application = Application.builder().token(TELEGRAM_TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("Бот запущен...")
    application.run_polling()

if __name__ == '__main__':
    main()
