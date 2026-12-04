import asyncio
import json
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

# --- ОЧИСТКА ЛИШНИХ ДАННЫХ, ЧТОБЫ НЕ ПРЕВЫШАТЬ ЛИМИТ ЗАПРОСА ---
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
    }

    odds = source.get("odds") or source.get("markets") or event.get("odds")
    if isinstance(odds, list):
        compact["odds"] = odds[:5]
    elif isinstance(odds, dict):
        compact["odds"] = dict(list(odds.items())[:5])

    if insights:
        ins_str = json.dumps(insights, ensure_ascii=False)
        compact["insights"] = ins_str[:1500]

    if not compact.get("home_team") and not compact.get("odds"):
        fallback = json.dumps(source, ensure_ascii=False)
        return {"raw_summary": fallback[:3500]}

    return compact

# --- ФУНКЦИЯ ЗАПРОСА К SPORTWIRE (МАТЧИ + КОЭФФИЦИЕНТЫ) ---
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
                            
                    async with session.get(f"{base_url}/event/{event_id}/insights", headers=headers, timeout=10) as ins_resp:
                        if ins_resp.status == 200:
                            match_info["insights"] = await ins_resp.json()
                            
                detailed_matches.append(compact_match_data(match_info))
                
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
                return f"❌ Ошибка при формировании прогноза: {response.status} - {error_text}"
        except Exception as e:
            return f"❌ Ошибка сети: {str(e)}"

# --- ОБРАБОТЧИКИ КОМАНД ---
@dp.message(Command("start"))
async def cmd_start(message: Message):
    welcome_text = (
        "👋 *Привет! Я бот спортивной аналитики.*\n\n"
        "⚽ Команда опытных аналитиков готовит для вас разборы футбольных матчей и актуальных коэффициентов.\n"
        "📊 Нажми /analyze, чтобы получить прогноз на ближайшие матчи.\n\n"
        "⚠️ *Внимание!*\n"
        "Данный сервис предоставляет информационно-аналитические материалы, подготовленные опытными спортивными аналитиками на основе статистики и текущей линии. "
        "Сервис не является букмекерской конторой, не принимает ставки и не гарантирует выигрыш. "
        "Любое решение о ставке пользователь принимает самостоятельно и под свою ответственность. 🛡️"
    )
    await message.answer(welcome_text, parse_mode="Markdown")

@dp.message(Command("analyze"))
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
    2. Приведи основные коэффициенты (П1, Х, П2, тоталы — если они есть в данных; если для этого матча коэффициенты не переданы, отметь это).
    3. Дай краткий прогноз с обоснованием от имени эксперта-аналитика (без упоминания нейросетей и ИИ).
    
    Напиши ответ в Telegram-стиле (кратко, структурированно, по делу, с эмодзи).
    """
    
    await message.answer("📋 Аналитики изучают статистику и линию... ⚡")
    ai_response = await ask_yandex(prompt)
    await message.answer(ai_response)

# --- ЗАПУСК ---
async def main():
    print("🚀 Бот запущен и готов к работе!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
