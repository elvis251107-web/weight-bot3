import asyncio
import logging
from datetime import datetime
import aiohttp
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message

# --- НАСТРОЙКИ ---
TELEGRAM_TOKEN = "9077319001:AAH4f1YHqogXT7vtRq_CSSe1zw9uSJPEJ1c"
YANDEX_API_KEY = "AQVN3qYAl04pd4eAt_pxLUOg1LCVCJyXN6chGnj4"
SPORTWIRE_API_KEY = "sw_9b1f4778fc12b6fcf6b84c842260cc1ca38da89bab5975bc"

logging.basicConfig(level=logging.INFO)

bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()

# --- ФУНКЦИЯ ЗАПРОСА К SPORTWIRE (МАТЧИ + КОЭФФИЦИЕНТЫ) ---
async def get_football_data():
    today = datetime.now().strftime("%Y-%m-%d")
    base_url = "https://" + "api.sportwire.ru/v1"
    events_url = f"{base_url}/events?sport=football&date={today}&limit=2"
    headers = {"x-api-key": SPORTWIRE_API_KEY}
    
    async with aiohttp.ClientSession() as session:
        try:
            # 1. Получаем список ближайших матчей
            async with session.get(events_url, headers=headers, timeout=10) as response:
                if response.status != 200:
                    return {"error": f"Ошибка API списка матчей: {response.status}"}
                events_data = await response.json()
            
            # Извлекаем список событий (поддержка разных структур ответа)
            events_list = events_data if isinstance(events_data, list) else events_data.get("data", events_data.get("events", []))
            if not events_list:
                return {"error": "На сегодня матчи не найдены."}

            detailed_matches = []
            
            # 2. Для каждого матча запрашиваем карточку с коэффициентами и инсайтами
            for event in events_list[:2]:
                event_id = event.get("id")
                match_info = {"event": event}
                
                if event_id:
                    # Запрос полной карточки матча (где лежат коэффициенты odds)
                    async with session.get(f"{base_url}/event/{event_id}", headers=headers, timeout=10) as detail_resp:
                        if detail_resp.status == 200:
                            match_info["details"] = await detail_resp.json()
                            
                    # Запрос модели/справедливых кэфов (если подключен модуль аналитики)
                    async with session.get(f"{base_url}/event/{event_id}/insights", headers=headers, timeout=10) as ins_resp:
                        if ins_resp.status == 200:
                            match_info["insights"] = await ins_resp.json()
                            
                detailed_matches.append(match_info)
                
            return detailed_matches
            
        except Exception as e:
            return {"error": f"Ошибка сети: {str(e)}"}

# --- ФУНКЦИЯ ЗАПРОСА К YANDEX GPT ---
async def ask_yandex(prompt):
    url = "https://" + "ai.api.cloud.yandex.net/v1/chat/completions"
    headers = {
        "Authorization": f"Api-Key {YANDEX_API_KEY}", 
        "Content-Type": "application/json"
    }
    folder_id = "b1gse1995bf0dgp3nttb" 
    payload = {
        "model": f"gpt://{folder_id}/yandexgpt/latest",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.7,
        "max_tokens": 1200
    }
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.post(url, headers=headers, json=payload, timeout=30) as response:
                if response.status == 200:
                    data = await response.json()
                    return data['choices'][0]['message']['content']
                error_text = await response.text()
                return f"❌ Ошибка ИИ (Yandex): {response.status} - {error_text}"
        except Exception as e:
            return f"❌ Ошибка сети ИИ: {str(e)}"

# --- ОБРАБОТЧИКИ КОМАНД ---
@dp.message(Command("start"))
async def cmd_start(message: Message):
    welcome_text = (
        "👋 *Привет! Я AI Sports Analytics бот.*\n\n"
        "⚽ Я умею анализировать футбольные матчи и коэффициенты с помощью нейросети YandexGPT.\n"
        "📊 Нажми /analyze, чтобы получить прогноз на ближайшие матчи.\n\n"
        "⚠️ *Внимание!*\n"
        "Данный сервис предоставляет информационно-аналитические данные на основе статистики и алгоритмов ИИ. "
        "Сервис не является букмекерской конторой, не принимает ставки и не гарантирует выигрыш. "
        "Любое решение о ставке пользователь принимает самостоятельно и под свою ответственность. 🛡️"
    )
    await message.answer(welcome_text, parse_mode="Markdown")

@dp.message(Command("analyze"))
async def cmd_analyze(message: Message):
    await message.answer("⏳ Собираю данные о матчах и коэффициентах... 🔍")
    sport_data = await get_football_data()
    
    if isinstance(sport_data, dict) and "error" in sport_data:
        await message.answer(f"❌ Не удалось получить данные: {sport_data['error']}")
        return
        
    prompt = f"""
    Ты профессиональный спортивный аналитик. 
    Вот данные о футбольных матчах, включая детали и коэффициенты (JSON):
    {sport_data}
    
    Пожалуйста, проанализируй каждый матч:
    1. Укажи команды и турнир.
    2. Приведи основные коэффициенты (П1, Х, П2, тоталы — если они есть в данных; если для этого матча на текущем тарифе коэффициенты не переданы, честно отметь это).
    3. Дай краткий прогноз с обоснованием.
    
    Напиши ответ в Telegram-стиле (кратко, структурированно, по делу, с эмодзи).
    """
    
    await message.answer("🧠 Анализирую данные и линию с помощью YandexGPT... ⚡")
    ai_response = await ask_yandex(prompt)
    await message.answer(ai_response)

# --- ЗАПУСК ---
async def main():
    print("🚀 Бот запущен и готов к работе!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
