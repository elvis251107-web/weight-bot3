import asyncio
import json
import logging
import os
import sqlite3
from datetime import datetime, timedelta
import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message,
    ReplyKeyboardMarkup,
    KeyboardButton,
    LabeledPrice,
    PreCheckoutQuery,
)

# --- НАСТРОЙКИ ---
TELEGRAM_TOKEN = "9077319001:AAH4f1YHqogXT7vtRq_CSSe1zw9uSJPEJ1c"
YANDEX_API_KEY = "AQVN3qYAl04pd4eAt_pxLUOg1LCVCJyXN6chGnj4"
SPORTWIRE_API_KEY = "sw_9b1f4778fc12b6fcf6b84c842260cc1ca38da89bab5975bc"

FREE_LIMIT = 3          # Количество бесплатных запросов
SUB_PRICE_STARS = 100   # Цена подписки в Telegram Stars (Звёздах)
SUB_DAYS = 30           # Срок подписки в днях

DB_PATH = "/data/users.db" if os.path.exists("/data") else "users.db"

logging.basicConfig(level=logging.INFO)

bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()

main_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📊 Анализ матчей")],
        [KeyboardButton(text="👤 Мой статус"), KeyboardButton(text="💎 Купить подписку")],
    ],
    resize_keyboard=True
)

# --- РАБОТА С БАЗОЙ ДАННЫХ (SQLITE) ---
def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            free_used INTEGER DEFAULT 0,
            sub_until TEXT DEFAULT NULL
        )
    """)
    conn.commit()
    conn.close()

def get_user(user_id: int):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT free_used, sub_until FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if not row:
        cursor.execute("INSERT INTO users (user_id, free_used, sub_until) VALUES (?, 0, NULL)", (user_id,))
        conn.commit()
        row = (0, None)
    conn.close()
    return row

def has_active_sub(sub_until_str: str | None) -> bool:
    if not sub_until_str:
        return False
    try:
        sub_until = datetime.fromisoformat(sub_until_str)
        return datetime.now() < sub_until
    except ValueError:
        return False

def increment_free_used(user_id: int):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET free_used = free_used + 1 WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

def activate_subscription(user_id: int, days: int):
    free_used, sub_until_str = get_user(user_id)
    now = datetime.now()
    if has_active_sub(sub_until_str):
        new_until = datetime.fromisoformat(sub_until_str) + timedelta(days=days)
    else:
        new_until = now + timedelta(days=days)
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET sub_until = ? WHERE user_id = ?", (new_until.isoformat(), user_id))
    conn.commit()
    conn.close()
    return new_until

# --- ПОИСК КОЭФФИЦИЕНТОВ И СБОР ДАННЫХ ---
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
        "stats": source.get("form") or source.get("standings") or source.get("h2h"),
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
        "temperature": 0.4,
        "max_tokens": 900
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

# --- ПЛАТЕЖИ (TELEGRAM STARS) ---
async def send_subscription_invoice(message: Message):
    await message.answer_invoice(
        title="VIP-подписка на аналитику (30 дней)",
        description="Безлимитный доступ к прогнозам и разборам матчей от команды спортивных аналитиков на 30 дней.",
        payload="vip_sub_30_days",
        currency="XTR",
        prices=[LabeledPrice(label="Подписка на 30 дней", amount=SUB_PRICE_STARS)],
    )

@dp.pre_checkout_query()
async def process_pre_checkout(pre_checkout_query: PreCheckoutQuery):
    await pre_checkout_query.answer(ok=True)

@dp.message(F.successful_payment)
async def process_successful_payment(message: Message):
    new_until = activate_subscription(message.from_user.id, SUB_DAYS)
    formatted_date = new_until.strftime("%d.%m.%Y %H:%M")
    await message.answer(
        f"✅ Оплата прошла успешно! Спасибо за доверие.\n"
        f"💎 Ваша VIP-подписка активна до: *{formatted_date}*\n\n"
        f"Теперь вы можете запрашивать прогнозы без ограничений!",
        parse_mode="Markdown"
    )

# --- ОБРАБОТЧИКИ КОМАНД ---
@dp.message(Command("start"))
async def cmd_start(message: Message):
    free_used, sub_until = get_user(message.from_user.id)
    left = max(0, FREE_LIMIT - free_used)
    
    welcome_text = (
        "👋 *Привет! Я бот спортивной аналитики.*\n\n"
        "⚽ Команда опытных аналитиков готовит для вас краткие и точные разборы футбольных матчей.\n"
        f"🎁 Вам доступно *{left} из {FREE_LIMIT}* бесплатных разборов. Далее доступ открывается по подписке.\n\n"
        "📊 Нажмите *«📊 Анализ матчей»*, чтобы получить свежие прогнозы.\n\n"
        "⚠️ *Внимание!*\n"
        "Данный сервис предоставляет информационно-аналитические материалы, подготовленные опытными спортивными аналитиками на основе статистики и текущей линии. "
        "Сервис не является букмекерской конторой, не принимает ставки и не гарантирует выигрыш. "
        "Любое решение о ставке пользователь принимает самостоятельно и под свою ответственность. 🛡️"
    )
    await message.answer(welcome_text, parse_mode="Markdown", reply_markup=main_keyboard)

@dp.message(F.text == "👤 Мой статус")
async def cmd_status(message: Message):
    free_used, sub_until = get_user(message.from_user.id)
