
import os
import logging
import hmac
import requests

from flask import Flask, request, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

# Налаштування
TOKEN = os.environ.get("BOT_TOKEN", "").strip()
SECRET = os.environ.get("WEBHOOK_SECRET", "").strip()
URL = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")

ADMIN_ID = int(os.environ.get("ADMIN_ID", "8901528133"))
ADMIN = "rylesi"

API = f"https://api.telegram.org/bot{TOKEN}"

# Ціни
PRICES = {
    "01": 8,
    "02": 7,
    "03": 6,
    "04": 6,
    "05": 6,
    "06": 7,
    "07": 9
}

STARS = {
    "100": 70,
    "200": 130,
    "300": 190,
    "500": 370
}

SCRIPTS = {
    "apple": ("AHK на яблука", 40),
    "catch": ("AHK на ловлю", 80)
}

# Тимчасові стани користувачів
states = {}


# Telegram API
def tg(method, data=None):
    if not TOKEN:
        logging.error("BOT_TOKEN відсутній")
        return {}

    try:
        response = requests.post(
            f"{API}/{method}",
            json=data or {},
            timeout=20
        )
        result = response.json()

        if not result.get("ok"):
            logging.error("Telegram API error: %s", result)

        return result

    except Exception:
        logging.exception("Помилка Telegram API")
        return {}


def send(chat_id, text, markup=None):
    data = {
        "chat_id": chat_id,
        "text": text
    }

    if markup:
        data["reply_markup"] = markup

    return tg("sendMessage", data)


def keyboard(rows):
    return {"inline_keyboard": rows}


def button(text, callback):
    return {
        "text": text,
        "callback_data": callback
    }


def main_menu():
    return keyboard([
        [button("🛟 Підтримка", "support")],
        [button("🎮 Ігрова валюта", "currency")],
        [button("🧩 Скрипти", "scripts")],
        [button("📱 Telegram акаунти", "accounts")],
        [button("🎮 Акаунти Ukr GTA", "ukrgta")],
        [button("⭐ Зірки Telegram", "stars")],
        [button("🖥 Заміна серійника", "serial")]
    ])


def back_button():
    return [button("⬅️ Назад", "home")]


def notify(text):
    return send(ADMIN_ID, text)


def finish_order(chat, user, order):
    username = user.get("username")
    first_name = user.get("first_name", "Користувач")

    username_text = f"@{username}" if username else "немає"

    message = (
        "📥 Нова тестова заявка\n\n"
        f"Ім'я: {first_name}\n"
        f"Username: {username_text}\n"
        f"ID: {chat}\n\n"
        f"{order}"
    )

    notify(message)

    send(
        chat,
        "✅ Тестову заявку сформовано.\n"
        "Оплата не проводилася.\n\n"
        f"Для зв'язку з адміністратором: https://t.me/{ADMIN}",
        main_menu()
    )

    states.pop(chat, None)


# Старт
def start(chat):
    states.pop(chat, None)

    send(
        chat,
        "👋 Вітаємо у магазині!\n\n"
        "Оберіть потрібний розділ:",
        main_menu()
    )


# Обробка повідомлень
def message_handler(message):
    chat = message["chat"]["id"]
    user = message.get("from", {})
    text = message.get("text", "").strip()

    if text == "/start":
        start(chat)
        return

    if text == "/menu":
        start(chat)
        return

    state = states.get(chat)

    if state and state.get("step") == "amount":
        try:
            amount = float(text.replace(",", "."))

            if amount <= 0 or amount > 100000:
                raise ValueError

        except ValueError:
            send(chat, "Введіть коректну кількість мільйонів.")
            return

        server = state["server"]
        total = amount * PRICES[server]

        states[chat] = {
            "step": "payment",
            "server": server,
            "amount": amount,
            "total": total
        }

        send(
            chat,
            f"📦 Сервер: {server}\n"
            f"Кількість: {amount:g} млн\n"
            f"Ціна: {PRICES[server]} грн за 1 млн\n"
            f"Сума: {total:g} грн\n\n"
            "Оберіть тестовий спосіб оплати:",
            keyboard([
                [button("💳 Банківська картка (тест)", "pay:Картка")],
                [button("🤖 Crypto Bot (тест)", "pay:Crypto Bot")],
                [button("⭐ Telegram Stars (тест)", "pay:Telegram Stars")],
                back_button()
            ])
        )
        return

    send(chat, "Оберіть розділ у меню:", main_menu())


# Обробка кнопок
def callback_handler(callback):
    data = callback.get("data", "")
    user = callback.get("from", {})
    chat = user.get("id")

    callback_id = callback.get("id")

    tg("answerCallbackQuery", {
        "callback_query_id": callback_id
    })

    if not chat:
        return

    if data == "home":
        start(chat)
        return

    if data == "support":
        send(
            chat,
            f"🛟 Підтримка:\nhttps://t.me/{ADMIN}",
            main_menu()
        )
        return

    # Ігрова валюта
    if data == "currency":
        rows = []

        for server, price in PRICES.items():
            rows.append([
                button(
                    f"Сервер {server} — {price} грн / 1 млн",
                    f"server:{server}"
                )
            ])

        rows.append(back_button())

        send(chat, "🎮 Оберіть сервер:", keyboard(rows))
        return

    if data.startswith("server:"):
        server = data.split(":", 1)[1]

        if server not in PRICES:
            return

        states[chat] = {
            "step": "amount",
            "server": server
        }

        send(
            chat,
            f"Сервер {server}\n"
            f"Ціна: {PRICES[server]} грн за 1 млн.\n\n"
            "Введіть кількість мільйонів:"
        )
        return

    # Тестова оплата
    if data.startswith("pay:"):
        state = states.get(chat)

        if not state or state.get("step") != "payment":
            send(chat, "Заявка застаріла. Почніть знову.", main_menu())
            return

        payment = data.split(":", 1)[1]

        order = (
            "Ігрова валюта (тестова заявка)\n"
            f"Сервер: {state['server']}\n"
            f"Кількість: {state['amount']:g} млн\n"
            f"Сума: {state['total']:g} грн\n"
            f"Спосіб оплати: {payment}\n"
            "Статус: не оплачено, тестовий режим"
        )

        finish_order(chat, user, order)
        return

    # Скрипти
    if data == "scripts":
        send(
            chat,
            "🧩 Каталог скриптів:",
            keyboard([
                [button("🍎 AHK на яблука — 40 грн", "script:apple")],
                [button("🎯 AHK на ловлю — 80 грн", "script:catch")],
                [button("Недоступне ПЗ — 500 грн", "unavailable:boost")],
                back_button()
            ])
        )
        return

    if data.startswith("script:"):
        key = data.split(":", 1)[1]

        if key not in SCRIPTS:
            return

        name, price = SCRIPTS[key]

        order = (
            "Скрипт (тестова заявка)\n"
            f"Назва: {name}\n"
            f"Ціна: {price} грн"
        )

        finish_order(chat, user, order)
        return

    # Telegram акаунти — демонстраційний розділ
    if data == "accounts":
        send(
            chat,
            "📱 Демонстраційний каталог країн:",
            keyboard([
                [button("Колумбія +57", "country:co")],
                [button("США +1", "country:us")],
                [button("Україна +380", "country:ua")],
                [button("Росія +7", "country:ru")],
                [button("Чехія +420", "country:cz")],
                back_button()
            ])
        )
        return

    if data.startswith("country:"):
        countries = {
            "co": "Колумбія +57",
            "us": "США +1",
            "ua": "Україна +380",
            "ru": "Росія +7",
            "cz": "Чехія +420"
        }

        code = data.split(":", 1)[1]

        if code in countries:
            send(
                chat,
                f"Вибрано: {countries[code]}\n\n"
                "Це демонстраційний пункт. "
                "Замовлення на акаунти не оформлюються.",
                keyboard([back_button()])
            )
        return

    # Ukr GTA — демонстраційний розділ
    if data == "ukrgta":
        send(
            chat,
            "🎮 Акаунти Ukr GTA\n\n"
            "Демонстраційна позиція: 300 грн.\n"
            "Оформлення продажу акаунтів вимкнено.",
            keyboard([back_button()])
        )
        return

    # Telegram Stars
    if data == "stars":
        rows = []

        for qty, price in STARS.items():
            rows.append([
                button(f"{qty} ⭐ — {price} грн", f"stars:{qty}")
            ])

        rows.append(back_button())

        send(chat, "⭐ Оберіть кількість Stars:", keyboard(rows))
        return

    if data.startswith("stars:"):
        qty = data.split(":", 1)[1]

        if qty not in STARS:
            return

        order = (
            "Telegram Stars (тестова заявка)\n"
            f"Кількість: {qty}\n"
            f"Сума: {STARS[qty]} грн\n"
            "Статус: тестова заявка, не оплачено"
        )

        finish_order(chat, user, order)
        return

    # Серійний номер — демонстраційний розділ
    if data == "serial":
        send(
            chat,
            "🖥 Заміна серійного номера\n\n"
            "Цей пункт доступний лише як демонстрація. "
            "Зміна серійних номерів та IP не виконується.",
            keyboard([back_button()])
        )
        return

    if data.startswith("unavailable:"):
        send(
            chat,
            "Ця позиція недоступна в тестовому боті.",
            keyboard([back_button()])
        )
        return


# Перевірка роботи сервера
@app.route("/", methods=["GET"])
def index():
    return "Telegram bot is running!", 200


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"}), 200


# Webhook Telegram
@app.route("/webhook/<secret>", methods=["POST"])
def webhook(secret):
    if not SECRET or not hmac.compare_digest(secret, SECRET):
        return "Forbidden", 403

    received_secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token", ""
    )

    if not hmac.compare_digest(received_secret, SECRET):
        return "Unauthorized", 401

    update = request.get_json(silent=True) or {}

    try:
        if "message" in update:
            message_handler(update["message"])

        elif "callback_query" in update:
            callback_handler(update["callback_query"])

    except Exception:
        logging.exception("Помилка обробки Telegram update")

    return jsonify({"ok": True}), 200


# Автоматичне встановлення webhook
def setup_webhook():
    if not TOKEN:
        logging.error("Не задано BOT_TOKEN у Render Environment")
        return

    if not SECRET:
        logging.error("Не задано WEBHOOK_SECRET у Render Environment")
        return

    if not URL:
        logging.error("Не задано RENDER_EXTERNAL_URL")
        return

    webhook_url = f"{URL}/webhook/{SECRET}"

    result = tg("setWebhook", {
        "url": webhook_url,
        "secret_token": SECRET,
        "allowed_updates": ["message", "callback_query"]
    })

    logging.info("Результат setWebhook: %s", result)


setup_webhook()
