
import os
import re
import logging
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = 8901528133
ADMIN = "rylesi"

API = f"https://api.telegram.org/bot{TOKEN}"
URL = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
SECRET = os.environ.get("WEBHOOK_SECRET", "change-this-secret")
PATH = f"/webhook/{SECRET}"

PRICES = {
    "01": 8, "02": 7, "03": 6,
    "04": 6, "05": 6, "06": 7, "07": 9
}

STARS = {
    "100": 70, "200": 130,
    "300": 190, "500": 370
}

states = {}

def tg(method, data):
    r = requests.post(API + "/" + method, json=data, timeout=20)
    r.raise_for_status()
    result = r.json()
    if not result.get("ok"):
        raise RuntimeError(result.get("description"))
    return result.get("result")

def send(chat, text, markup=None):
    data = {"chat_id": chat, "text": text}
    if markup:
        data["reply_markup"] = markup
    tg("sendMessage", data)

def menu():
    return {
        "keyboard": [
            [{"text": "🎮 Ігрова валюта"}],
            [{"text": "⭐ Telegram Stars"}],
            [{"text": "🛟 Підтримка"}]
        ],
        "resize_keyboard": True
    }

def buttons(rows):
    return {"inline_keyboard": rows}

def notify(order, user):
    username = "@" + user["username"] if user.get("username") else "не вказаний"
    text = (
        "🛒 НОВЕ ЗАМОВЛЕННЯ\n\n" + order +
        f"\n\nПокупець: {user.get('first_name', '')}"
        f"\nUsername: {username}\nID: {user['id']}"
    )
    tg("sendMessage", {"chat_id": ADMIN_ID, "text": text})

def start(chat):
    states.pop(chat, None)
    send(chat, "Вітаємо! Оберіть розділ:", menu())

@app.route("/")
def home():
    return "Bot is running!"

@app.route(PATH, methods=["POST"])
def webhook():
    update = request.get_json(silent=True) or {}
    try:
        if "message" in update:
            message(update["message"])
        elif "callback_query" in update:
            callback(update["callback_query"])
    except Exception:
        logging.exception("Update error")
    return jsonify({"ok": True})

def message(m):
    chat = m["chat"]["id"]
    user = m.get("from", {})
    text = (m.get("text") or "").strip()

    if text == "/start" or text == "🏠 Головне меню":
        start(chat)
        return

    if text == "🛟 Підтримка":
        send(chat, f"Адміністратор: https://t.me/{ADMIN}", menu())
        return

    if text == "🎮 Ігрова валюта":
        rows = [
            [{"text": f"Сервер {s} — {p} грн / 1kk",
              "callback_data": f"server:{s}"}]
            for s, p in PRICES.items()
        ]
        rows.append([{"text": "🏠 Головне меню", "callback_data": "home"}])
        send(chat, "Оберіть сервер:", buttons(rows))
        return

    if text == "⭐ Telegram Stars":
        rows = [
            [{"text": f"{q} Stars — {p} грн",
              "callback_data": f"stars:{q}"}]
            for q, p in STARS.items()
        ]
        rows.append([{"text": "🏠 Головне меню", "callback_data": "home"}])
        send(chat, "Оберіть кількість:", buttons(rows))
        return

    state = states.get(chat)
    if state and state.get("step") == "amount":
        value = text.replace(",", ".")
        if not re.fullmatch(r"\d{1,6}(\.\d{1,3})?", value):
            send(chat, "Введіть кількість мільйонів, наприклад 2 або 2.5.")
            return

        amount = float(value)
        if amount <= 0 or amount > 100000:
            send(chat, "Некоректна кількість.")
            return

        server = state["server"]
        price = PRICES[server]
        total = round(amount * price, 2)

        states[chat] = {
            "step": "payment",
            "server": server,
            "amount": amount,
            "price": price,
            "total": total
        }

        send(
            chat,
            f"Сервер: {server}\nКількість: {amount:g} млн\n"
            f"Ціна: {price} грн за 1 млн\nСума: {total:g} грн\n\n"
            "Оберіть оплату:",
            buttons([
                [{"text": "Банківська картка", "callback_data": "pay:Картка"}],
                [{"text": "Crypto Bot", "callback_data": "pay:Crypto Bot"}],
                [{"text": "Telegram Stars", "callback_data": "pay:Telegram Stars"}],
                [{"text": "Скасувати", "callback_data": "home"}]
            ])
        )
        return

    send(chat, "Оберіть розділ у меню.", menu())

def callback(c):
    data = c.get("data", "")
    chat = c["message"]["chat"]["id"]
    user = c["from"]

    tg("answerCallbackQuery", {"callback_query_id": c["id"]})

    if data == "home":
        start(chat)
        return

    if data.startswith("server:"):
        server = data.split(":")[1]
        if server not in PRICES:
            return
        states[chat] = {"step": "amount", "server": server}
        send(
            chat,
            f"Сервер {server}. Ціна {PRICES[server]} грн за 1kk.\n"
            "Напишіть кількість мільйонів:"
        )
        return

    if data.startswith("pay:"):
        state = states.get(chat)
        if not state or state.get("step") != "payment":
            send(chat, "Замовлення застаріло. Почніть знову.", menu())
            return

        payment = data.split(":", 1)[1]
        order = (
            f"Ігрова валюта\nСервер: {state['server']}\n"
            f"Кількість: {state['amount']:g} млн\n"
            f"Сума: {state['total']:g} грн\nОплата: {payment}"
        )
        notify(order, user)
        states.pop(chat, None)
        send(
            chat,
            f"✅ Заявку надіслано адміністратору!\n"
            f"Для завершення: https://t.me/{ADMIN}",
            menu()
        )
        return

    if data.startswith("stars:"):
        qty = data.split(":")[1]
        if qty not in STARS:
            return
        notify(
            f"Telegram Stars\nКількість: {qty}\nСума: {STARS[qty]} грн",
            user
        )
        send(
            chat,
            f"✅ Заявку надіслано!\nАдміністратор: https://t.me/{ADMIN}",
            menu()
        )

if URL:
    try:
        tg("setWebhook", {
            "url": URL + PATH,
            "allowed_updates": ["message", "callback_query"]
        })
    except Exception:
        logging.exception("Webhook setup failed")

