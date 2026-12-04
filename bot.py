import asyncio
import logging
import os
import aiohttp
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import Message

# --- НАСТРОЙКИ (ВСТАВЬТЕ СВОИ КЛЮЧИ) ---
TELEGRAM_TOKEN = "9077319001:AAH4f1YHqogXT7vtRq_CSSe1zw9uSJPEJ1c"
YANDEX_API_KEY = "AQVN3qYAl04pd4eAt_pxLUOg1LCVCJyXN6chGnj4"
SPORTWIRE_API_KEY = "sw_9b1f4778fc12b6fcf6b84c842260cc1ca38da89bab5975bc"

# Настройка логирования
logging.basicConfig(level=logging.INFO)

# Инициализация бота и диспетчера
bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()

# --- ФУНКЦИЯ ЗАПРОСА К SPORTWIRE ---
async def get_football_data():
    url = "https://api.sportwire.ru/v1/events?sport=football&date=2026-08-02&limit=2"
    headers = {"x-api-key": SPORTWIRE_API_KEY}
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(url, headers=headers, timeout=10) as response:
                if response.status == 200:
                    data = await response.json()
                    return data
                else:
                    return {"error": f"Ошибка API: {response.status}"}
        except Exception as e:
            return {"error": f"Ошибка сети: {str(e)}"}

# --- ФУНКЦИЯ ЗАПРОСА К YANDEX GPT ---
async def ask_yandex(prompt):
    # Адрес OpenAI-совместимого API Yandex
    url = "https://ai.api.cloud.yandex.net/v1/chat/completions"
    
    headers = {
        "Authorization": f"Api-Key {YANDEX_API_KEY}", 
        "Content-Type": "application/json"
    }
    
    # Ваш ID каталога из ссылки
    folder_id = "b1gse1995bf0dgp3nttb" 
    
    payload = {
        # Формат модели для Yandex
        "model": f"gpt://{folder_id}/yandexgpt/latest",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.7,
        "max_tokens": 1000
    }
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.post(url, headers=headers, json=payload, timeout=30) as response:
                if response.status == 200:
                    data = await response.json()
                    return data['choices'][0]['message']['content']
                else:
                    error_text = await response.text()
                    return f"❌ Ошибка ИИ (Yandex): {response.status} - {error_text}"
        except Exception as e:
            return f"❌ Ошибка сети ИИ: {str(e)}"

# --- ОБРАБОТЧИКИ КОМАНД ---
@dp.message(Command("start"))
async def cmd_start(message: Message):
    welcome_text = (
        "👋 *Привет! Я AI Sports Analytics бот.*\n\n"
        "⚽ Я умею анализировать футбольные матчи с помощью нейросети YandexGPT.\n"
        "📊 Нажми /analyze, чтобы получить прогноз на ближайшие матчи.\n\n"
        "⚠️ *Внимание!*\n"
        "Данный сервис предоставляет информационно-аналитические данные на основе статистики и алгоритмов ИИ. "
        "Сервис не является букмекерской конторой, не принимает ставки и не гарантирует выигрыш. "
        "Любое решение о ставке пользователь принимает самостоятельно и под свою ответственность. 🛡️"
    )
    await message.answer(welcome_text, parse_mode="Markdown")

@dp.message(Command("analyze"))
async def cmd_analyze(message: Message):
    # ⚠️ ВАЖНО: все строки внутри функции должны иметь отступ (4 пробела)
    await message.answer("⏳ Собираю данные о матчах... 🔍")
    
    # 1. Получаем данные
    sport_data = await get_football_data()
    
    if "error" in sport_data:
        await message.answer(f"❌ Не удалось получить данные: {sport_data['error']}")
        return
        
    # 2. Формируем запрос для ИИ
    prompt = f"""
    Ты профессиональный спортивный аналитик. 
    Вот данные о футбольных матчах (JSON):
    {sport_data}
    
    Пожалуйста, проанализируй эти матчи и дай краткий прогноз (например, на исход или тотал) для каждого матча. 
    Напиши ответ в Telegram-стиле (кратко, по делу, с эмодзи).
    """
    
    await message.answer("🧠 Анализирую данные с помощью YandexGPT... ⚡")
    
    # 3. Спрашиваем ИИ
    ai_response = await ask_yandex(prompt)
    
    # 4. Отправляем ответ
    await message.answer(ai_response, parse_mode="Markdown")

# --- ЗАПУСК ---
async def main():
    print("🚀 Бот запущен и готов к работе!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
