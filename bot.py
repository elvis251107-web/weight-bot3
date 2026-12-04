import asyncio
import json
import logging
from datetime import datetime
import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton

# --- НАСТРОЙКИ ---
TELEGRAM_TOKEN = "9077319001:AAH4f1YHqogXT7vtRq_CSSe1zw9uSJPEJ1c"
YANDEX_API_KEY = "AQVN3qYAl04pd4eAt_pxLUOg1LCVCJyXN6chGnj4"
SPORTWIRE_API_KEY = "sw_9b1f4778fc12b6fcf6b84c842260cc1ca38da89bab5975bc"

logging.basicConfig(level=logging.INFO)

bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()

main_keyboard = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="📊 Анализ матчей")]],
    resize_keyboard=True
)

def find_odds_block(data):
    if isinstance(data, dict):
        for key in ("odds", "markets", "bookmakers", "prices", "lines", "prematch_odds"):
            if key in data and data[key]:
                return data[key]
        for value in data.values():
            found = find_odds_block(value)
            if found:
                return found
    elif isinstance(data, list):
        for item in data[:3]:
            found = find_odds_block(item)
            if found:
                return found
    return None

def compact_match_data(raw_match: dict) -> dict:
    event = raw_match.get("event", {})
    details = raw_match.get("details", {})
    insights = raw_match.get("insights", {})
    
    source = details if isinstance(details, dict) and details else event
    if isinstance(source, dict) and "data" in source and isinstance(source["data"], dict):
        source = source["data"]

    compact = {
        "id": event.get("id"),
        "tournament": source.get("tournament") or source.get("league") or event.get("tournament"),
        "start_time": source.get("start_time") or source.get("date") or event.get("start_time"),
        "home_team": source.get("home_team") or source.get("home") or event.get("home_team"),
        "away_team": source.get("away_team") or source.get("away") or event.get("away_team"),
        "weather": source.get("weather"),
        "referee": source.get("referee"),
    }

    odds = find_odds_block(raw_match)
    if odds:
        compact["odds"] = json.dumps(odds, ensure_ascii=False)[:2000]

    if insights:
        compact["insights"] = json.dumps(insights, ensure_ascii=False)[:1500]

    return compact

async def get_football_data():
    today = datetime.now().strftime("%Y-%m-%d")
    base_url = "https://" + "api.sportwire.ru/v1"
    events_url = f"{base_url}/events?sport=football&date={today}&limit=2"
    headers = {"x-api-key": SPORTWIRE_API_KEY}
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(events_url, headers=headers, timeout=10) as response:
                if response.status != 200:
                    return {"error": f"Ошибка API списка матчей: {response.status}"}
                events_data = await response.json()
            
            events_list = events_data if isinstance(events_data, list) else events_data.get("data", events_data.get("events", []))
            if not events_list:
                return {"error": "На сегодня матчи не найдены."}

            detailed_matches = []
            
            for event in events_list[:2]:
                event_id = event.get("id")
                match_info = {"event": event}
                
                if event_id:
                    async with session.get(f"{base_url}/event/{event_id}", headers=headers, timeout=10) as detail_resp:
                        if detail_resp.status == 200:
                            match_info["details"] = await detail_resp.json()
                            
                    async with session.get(f"{base_url}/event/{event_id}/odds", headers=headers, timeout=10) as odds_resp:
                        if odds_resp.status == 200:
                            match_info["odds_endpoint"] = await odds_resp.json()

                    async with session.get(f"{base_url}/event/{event_id}/insights", headers=headers, timeout=10) as ins_resp:
                        if ins_resp.status == 200:
                            match_info["insights"] = await ins_resp.json()
                            
                detailed_matches.append(compact_match_data(match_info))
                
            return detailed_matches
            
        except Exception as e:
            return {"error": f"Ошибка сети: {str(e)}"}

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
                return f"❌ Ошибка при формировании прогноза: {response.status} - {error_text}"
        except Exception as e:
            return f"❌ Ошибка сети: {str(e)}"

# --- ОТЛАДОЧНАЯ КОМАНДА ДЛЯ ПРОВЕРКИ СТРУКТУРЫ КЭФОВ ---
@dp.message(Command("debug"))
async def cmd_debug(message: Message):
    today = datetime.now().strftime("%Y-%m-%d")
    base_url = "https://" + "api.sportwire.ru/v1"
    headers = {"x-api-key": SPORTWIRE_API_KEY}
    
    async with aiohttp.ClientSession() as session:
        async with session.get(f"{base_url}/events?sport=football&date={today}&limit=1", headers=headers) as resp:
            events_data = await resp.json()
            events_list = events_data if isinstance(events_data, list) else events_data.get("data", events_data.get("events", []))
            if not events_list:
                await message.answer("Матчи не найдены")
                return
            event_id = events_list[0].get("id")
            
        async with session.get(f"{base_url}/event/{event_id}", headers=headers) as d_resp:
            details = await d_resp.json()
            
        async with session.get(f"{base_url}/event/{event_id}/odds", headers=headers) as o_resp:
            odds_status = o_resp.status
            odds_text = (await o_resp.text())[:500]
            
    keys_info = list(details.keys()) if isinstance(details, dict) else type(details).__name__
    if isinstance(details, dict) and "data" in details and isinstance(details["data"], dict):
        keys_info = list(details["data"].keys())
        
    await message.answer(
        f"ID матча: {event_id}\n"
        f"Поля карточки: {keys_info}\n"
        f"Статус /odds: {odds_status}\n"
        f"Ответ /odds: {odds_text}"
    )

@dp.message(Command("start"))
async def cmd_start(message: Message):
    welcome_text = (
        "👋 *Привет! Я бот спортивной аналитики.*\n\n"
        "⚽ Команда опытных аналитиков готовит для вас разборы футбольных матчей и актуальных коэффициентов.\n"
        "📊 Нажми кнопку *«📊 Анализ матчей»* внизу, чтобы получить прогноз на ближайшие игры.\n\n"
        "⚠️ *Внимание!*\n"
        "Данный сервис предоставляет информационно-аналитические материалы, подготовленные опытными спортивными аналитиками на основе статистики и текущей линии. "
        "Сервис не является букмекерской конторой, не принимает ставки и не гарантирует выигрыш. "
        "Любое решение о ставке пользователь принимает самостоятельно и под свою ответственность. 🛡️"
    )
    await message.answer(welcome_text, parse_mode="Markdown", reply_markup=main_keyboard)

@dp.message(Command("analyze"))
@dp.message(F.text == "📊 Анализ матчей")
async def cmd_analyze(message: Message):
    await message.answer("⏳ Собираю данные о матчах и актуальных коэффициентах... 🔍")
    sport_data = await get_football_data()
    
    if isinstance(sport_data, dict) and "error" in sport_data:
        await message.answer(f"❌ Не удалось получить данные: {sport_data['error']}")
        return

    data_text = json.dumps(sport_data, ensure_ascii=False)[:12000]
        
    prompt = f"""
    Ты профессиональный спортивный аналитик. 
    Вот данные о футбольных матчах и коэффициентах (JSON):
    {data_text}
    
    Пожалуйста, проанализируй каждый матч:
    1. Укажи команды и турнир.
    2. Если в поле odds есть коэффициенты — выпиши основные (П1, Х, П2, тоталы). Если коэффициентов в данных нет, не пиши «отсутствуют», а сразу переходи к разбору факторов матча (форма, судья, погода).
    3. Дай краткий прогноз с обоснованием от имени эксперта-аналитика (без упоминания нейросетей и ИИ).
    
    Напиши ответ в Telegram-стиле (кратко, структурированно, по делу, с эмодзи). Не используй символы ** в ответе.
    """
    
    await message.answer("📋 Аналитики изучают статистику и линию... ⚡")
    ai_response = await ask_yandex(prompt)
    await message.answer(ai_response)

async def main():
    print("🚀 Бот запущен и готов к работе!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
