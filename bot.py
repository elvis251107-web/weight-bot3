import asyncio, json, logging, os, sqlite3, aiohttp
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton, LabeledPrice, PreCheckoutQuery

TELEGRAM_TOKEN = "9077319001:AAH4f1YHqogXT7vtRq_CSSe1zw9uSJPEJ1c"
YANDEX_API_KEY = "AQVN3qYAl04pd4eAt_pxLUOg1LCVCJyXN6chGnj4"
SPORTWIRE_API_KEY = "sw_9b1f4778fc12b6fcf6b84c842260cc1ca38da89bab5975bc"

FREE_LIMIT = 10
SUB_PRICE_STARS = 100
SUB_DAYS = 30
DB_PATH = "/data/users.db" if os.path.exists("/data") else "users.db"

logging.basicConfig(level=logging.INFO)
bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()

kb = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📊 Анализ матчей")], [KeyboardButton(text="👤 Мой статус"), KeyboardButton(text="💎 Купить подписку")]], resize_keyboard=True)

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, free_used INTEGER DEFAULT 0, sub_until TEXT DEFAULT NULL)")
    conn.commit()
    conn.close()

def get_user(uid: int):
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("SELECT free_used, sub_until FROM users WHERE user_id = ?", (uid,)).fetchone()
    if not row:
        conn.execute("INSERT INTO users (user_id, free_used, sub_until) VALUES (?, 0, NULL)", (uid,))
        conn.commit()
        row = (0, None)
    conn.close()
    return row

def is_vip_active(sub_str):
    if not sub_str: return False
    try: return datetime.now() < datetime.fromisoformat(sub_str)
    except ValueError: return False

def add_free_use(uid: int):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("UPDATE users SET free_used = free_used + 1 WHERE user_id = ?", (uid,))
    conn.commit()
    conn.close()

def set_sub(uid: int, days: int):
    _, sub_str = get_user(uid)
    base = datetime.fromisoformat(sub_str) if is_vip_active(sub_str) else datetime.now()
    new_until = base + timedelta(days=days)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("UPDATE users SET sub_until = ? WHERE user_id = ?", (new_until.isoformat(), uid))
    conn.commit()
    conn.close()
    return new_until

def parse_name(val):
    if isinstance(val, dict):
        return val.get("name") or val.get("title") or str(val)
    return str(val) if val else ""

def extract_odds_str(obj):
    if not isinstance(obj, dict): return ""
    for k in ("odds", "markets", "bookmakers", "prices", "lines", "prematch_odds"):
        val = obj.get(k)
        if val:
            s = json.dumps(val, ensure_ascii=False)
            if len(s) > 4:
                return s[:120] + ("..." if len(s) > 120 else "")
    for v in obj.values():
        if isinstance(v, dict):
            res = extract_odds_str(v)
            if res: return res
    return ""

async def get_football_data():
    today = datetime.now().strftime("%Y-%m-%d")
    base_url = "https://" + "api.sportwire.ru/v1"
    headers = {"x-api-key": SPORTWIRE_API_KEY}
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(f"{base_url}/events?sport=football&date={today}&limit=2", headers=headers, timeout=10) as r:
                if r.status != 200: return {"error": f"Ошибка API: {r.status}"}
                data = await r.json()
            events = data if isinstance(data, list) else data.get("data", data.get("events", []))
            if not events: return {"error": "На сегодня матчи не найдены."}
            matches = []
            for ev in events[:2]:
                eid = ev.get("id")
                det = {}
                if eid:
                    async with session.get(f"{base_url}/event/{eid}", headers=headers, timeout=10) as r1:
                        if r1.status == 200:
                            d = await r1.json()
                            det = d.get("data", d) if isinstance(d, dict) else {}
                src = det if det else ev
                league = parse_name(src.get("tournament") or src.get("league") or ev.get("tournament") or "Футбол")
                date_str = str(src.get("start_time") or src.get("starts_at") or src.get("date") or ev.get("start_time") or "Сегодня")
                home = parse_name(src.get("home_team") or src.get("home") or ev.get("home_team"))
                away = parse_name(src.get("away_team") or src.get("away") or ev.get("away_team"))
                if not home and isinstance(src.get("teams"), list) and len(src["teams"]) >= 2:
                    home = parse_name(src["teams"][0])
                    away = parse_name(src["teams"][1])
                odds = extract_odds_str(src) or extract_odds_str(ev) or "нет в текущем тарифе API"
                matches.append({"league": league, "date": date_str, "home": home or "Команда 1", "away": away or "Команда 2", "odds": odds, "raw": str(ev)[:400]})
            return matches
        except Exception as e:
            return {"error": f"Ошибка сети: {str(e)}"}

async def ask_yandex_match(league: str, home: str, away: str):
    url = "https://" + "ai.api.cloud.yandex.net/v1/chat/completions"
    headers = {"Authorization": f"Api-Key {YANDEX_API_KEY}", "Content-Type": "application/json"}
    prompt = f"Ты футбольный эксперт. Напиши краткий спортивный прогноз на матч {home} — {away} (турнир: {league}). Укажи наиболее вероятный исход (например: Победа {home}, Ничья или Тотал больше 2.5) и 1-2 коротких предложения с обоснованием по классу и стилю игры команд. Пиши кратко, без символов ** и без упоминания ставок или нейросетей."
    payload = {"model": "gpt://b1gse1995bf0dgp3nttb/yandexgpt/latest", "messages": [{"role": "user", "content": prompt}], "temperature": 0.5, "max_tokens": 300}
    async with aiohttp.ClientSession() as session:
        try:
            async with session.post(url, headers=headers, json=payload, timeout=25) as r:
                if r.status == 200:
                    d = await r.json()
                    return d['choices'][0]['message']['content'].strip()
                return f"Ошибка анализа ({r.status})"
        except Exception as e:
            return f"Ошибка сети ({str(e)})"

async def send_invoice(msg: Message):
    await msg.answer_invoice(title="VIP-подписка (30 дней)", description="Безлимитный доступ к прогнозам на 30 дней.", payload="vip_30", currency="XTR", prices=[LabeledPrice(label="VIP 30 дней", amount=SUB_PRICE_STARS)])

@dp.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery):
    await q.answer(ok=True)

@dp.message(F.successful_payment)
async def paid(msg: Message):
    until = set_sub(msg.from_user.id, SUB_DAYS)
    await msg.answer(f"✅ Оплата прошла! VIP-подписка активна до {until.strftime('%d.%m.%Y %H:%M')}.")

@dp.message(Command("raw"))
async def cmd_raw(msg: Message):
    data = await get_football_data()
    if isinstance(data, list) and data:
        await msg.answer(f"Сырые поля матча:\n{data[0]['raw']}")
    else:
        await msg.answer(str(data))

@dp.message(Command("start"))
async def cmd_start(msg: Message):
    used, _ = get_user(msg.from_user.id)
    left = max(0, FREE_LIMIT - used)
    await msg.answer(f"👋 Привет! Я бот спортивной аналитики.\n\n⚽ Опытные аналитики готовят краткие разборы матчей.\n🎁 Доступно {left} из {FREE_LIMIT} бесплатных разборов.\n\n⚠️ Информация носит ознакомительный характер и не является БК. 🛡️", reply_markup=kb)

@dp.message(F.text == "👤 Мой статус")
async def cmd_status(msg: Message):
    used, sub = get_user(msg.from_user.id)
    if is_vip_active(sub):
        await msg.answer(f"💎 Активна VIP-подписка до {datetime.fromisoformat(sub).strftime('%d.%m.%Y %H:%M')}.")
    else:
        await msg.answer(f"📊 Бесплатный доступ. Осталось прогнозов: {max(0, FREE_LIMIT - used)} из {FREE_LIMIT}.")

@dp.message(Command("buy"))
@dp.message(F.text == "💎 Купить подписку")
async def cmd_buy(msg: Message):
    await send_invoice(msg)

@dp.message(Command("analyze"))
@dp.message(F.text == "📊 Анализ матчей")
async def cmd_analyze(msg: Message):
    uid = msg.from_user.id
    used, sub = get_user(uid)
    vip = is_vip_active(sub)
    if not vip and used >= FREE_LIMIT:
        await msg.answer(f"🔒 Бесплатный лимит ({FREE_LIMIT} прогнозов) исчерпан. Оформите подписку:")
        await send_invoice(msg)
        return
    await msg.answer("⏳ Собираю данные о матчах... 🔍")
    matches = await get_football_data()
    if isinstance(matches, dict) and "error" in matches:
        await msg.answer(f"❌ {matches['error']}")
        return
    await msg.answer("📋 Аналитики готовят выжимку... ⚡")
    blocks = []
    for m in matches:
        forecast = await ask_yandex_match(m["league"], m["home"], m["away"])
        blocks.append(f"🏆 Лига: {m['league']}\n📅 Дата: {m['date']}\n⚽ Матч: {m['home']} — {m['away']}\n📊 Коэффициенты: {m['odds']}\n🎯 Прогноз: {forecast}")
    await msg.answer("\n\n".join(blocks))
    if not vip:
        add_free_use(uid)
        await msg.answer(f"ℹ️ Осталось бесплатных прогнозов: {max(0, FREE_LIMIT - used - 1)} из {FREE_LIMIT}.")

async def main():
    init_db()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())

