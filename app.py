import os
import re
import logging
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

# Налаштування
TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_ID = 8901528133
ADMIN = "rylesi"

URL = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
SECRET = os.environ.get("WEBHOOK_SECRET", "")
PATH = f"/webhook/{SECRET}"

API = f"https://api.telegram.org/bot{TOKEN}" if TOKEN else ""

# Ціни ігрової валюти за 1 мільйон
PRICES = {
    "01": 8,
    "02": 7,
    "03": 6,
    "04": 6,
    "05": 6,
    "06": 7,
    "07": 9
}

# Ціни Telegram Stars
STARS = {
    "100": 70,
    "200": 130,
    "300": 190,
    "500": 370
}

# Тестові позиції каталогу
SCRIPTS = {
    "apple": ("AHK на яблука", 40),
    "catch": ("AHK на ловлю", 80)
}

# Тимчасові стани користувачів
states = {}


def tg(method, data):
    if not TOKEN:
        raise RuntimeError("Не задано BOT_TOKEN у Render Environment Variables.")

    response = requests.post(
        API + "/" + method,
        json=data,
        timeout=20
    )
    response.raise_for_status()

    result = response.json()
    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram API error"))

    return result.get("result")


def send(chat, text, markup=None):
    data = {
        "chat_id": chat,
        "text": text
    }

    if markup:
        data["reply_markup"] = markup

    return tg("sendMessage", data)


def buttons(rows):
    return {"inline_keyboard": rows}


def main_menu():
    return {
        "keyboard": [
            [{"text": "🛟 Підтримка"}, {"text": "🎮 Ігрова валюта"}],
            [{"text": "🧩 Скрипти"}, {"text": "📱 Телеграм акаунти"}],
            [{"text": "🎮 Акаунти Ukr GTA"}, {"text": "⭐ Зірки Telegram"}],
            [{"text": "🖥 Заміна серійника"}]
        ],
        "resize_keyboard": True
    }


def back_button():
    return [[{
        "text": "🏠 Головне меню",
        "callback_data": "home"
    }]]


def notify(order, user):
    username = (
        "@" + user["username"]
        if user.get("username")
        else "не вказаний"
    )

    text = (
        "🛒 ТЕСТОВА ЗАЯВКА\n\n"
        + order
        + f"\n\nПокупець: {user.get('first_name', '')}"
        + f"\nUsername: {username}"
        + f"\nID: {user.get('id', 'невідомий')}"
    )

    tg("sendMessage", {
        "chat_id": ADMIN_ID,
        "text": text
    })


def finish_order(chat, user, order):
    try:
        notify(order, user)
    except Exception:
        logging.exception("Не вдалося надіслати заявку адміністратору")
        send(
            chat,
            "Не вдалося надіслати заявку адміністратору. "
            "Перевір, чи адміністратор натиснув /start у боті.",
            main_menu()
        )
        return

    states.pop(chat, None)

    send(
        chat,
        "✅ Тестову заявку надіслано адміністратору!\n\n"
        f"Адміністратор: https://t.me/{ADMIN}",
        main_menu()
    )


def start(chat):
    states.pop(chat, None)
    send(
        chat,
        "Вітаємо у тестовому магазині!\n\nОберіть розділ:",
        main_menu()
    )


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
        logging.exception("Помилка обробки Telegram update")

    return jsonify({"ok": True})


def message(m):
    chat = m["chat"]["id"]
    user = m.get("from", {})
    text = (m.get("text") or "").strip()

    if text in ("/start", "🏠 Головне меню"):
        start(chat)
        return

    if text == "/cancel":
        states.pop(chat, None)
        send(chat, "Дію скасовано.", main_menu())
        return

    # Підтримка
    if text == "🛟 Підтримка":
        send(
            chat,
            f"🛟 Підтримка\n\nАдміністратор: https://t.me/{ADMIN}",
            main_menu()
        )
        return

    # Ігрова валюта
    if text == "🎮 Ігрова валюта":
        rows = [
            [{
                "text": f"Сервер {server} — {price} грн / 1 млн",
                "callback_data": f"server:{server}"
            }]
            for server, price in PRICES.items()
        ]
        rows += back_button()

        send(chat, "🎮 Оберіть сервер:", buttons(rows))
        return

    # Скрипти
    if text == "🧩 Скрипти":
        rows = [
            [{
                "text": f"{name} — {price} грн",
                "callback_data": f"script:{key}"
            }]
            for key, (name, price) in SCRIPTS.items()
        ]

        rows.append([{
            "text": "Софт для накрутки грошей — 500 грн (недоступно)",
            "callback_data": "unavailable:boost"
        }])
        rows += back_button()

        send(
            chat,
            "🧩 Каталог скриптів\n\n"
            "Оберіть позицію для тестової заявки:",
            buttons(rows)
        )
        return

    # Telegram акаунти — демонстраційний список
    if text == "📱 Телеграм акаунти":
        countries = [
            ("Колумбія +57", "country:co"),
            ("США +1", "country:us"),
            ("Україна +380", "country:ua"),
            ("Росія +7", "country:ru"),
            ("Чехія +420", "country:cz")
        ]

        rows = [
            [{"text": name, "callback_data": data}]
            for name, data in countries
        ]
        rows += back_button()

        send(
            chat,
            "📱 Демонстраційний список країн.\n"
            "Оформлення замовлень на акаунти не доступне.",
            buttons(rows)
        )
        return

    # Ukraine GTA — демонстраційна картка
    if text == "🎮 Акаунти Ukr GTA":
        send(
            chat,
            "🎮 Ukraine GTA\n\n"
            "Нульовий акаунт без 2FA — 300 грн.\n\n"
            "Це демонстраційна картка. Оформлення замовлень "
            "на акаунти не доступне.",
            buttons(back_button())
        )
        return

    # Telegram Stars
    if text == "⭐ Зірки Telegram":
        rows = [
            [{
                "text": f"{qty} Stars — {price} грн",
                "callback_data": f"stars:{qty}"
            }]
            for qty, price in STARS.items()
        ]
        rows += back_button()

        send(chat, "⭐ Оберіть кількість Telegram Stars:", buttons(rows))
        return

    # Серійник — демонстраційне меню
    if text == "🖥 Заміна серійника":
        send(
            chat,
            "🖥 Демонстраційний розділ\n\n"
            "Заміна серійника — 100 грн\n"
            "Серійник + IP — 200 грн\n\n"
            "Операції зі зміною ідентифікаторів пристрою "
            "або IP тут не виконуються.",
            buttons(back_button())
        )
        return

    # Введення кількості ігрової валюти
    state = states.get(chat)

    if state and state.get("step") == "amount":
        value = text.replace(",", ".")

        if not re.fullmatch(r"\d{1,6}(\.\d{1,3})?", value):
            send(chat, "Введіть число, наприклад 2 або 2.5.")
            return

        amount = float(value)

        if amount <= 0 or amount > 100000:
            send(chat, "Некоректна кількість. Спробуйте ще раз.")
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
            f"🎮 Сервер: {server}\n"
            f"Кількість: {amount:g} млн\n"
            f"Ціна: {price} грн за 1 млн\n"
            f"Сума: {total:g} грн\n\n"
            "Оберіть тестовий спосіб оплати:",
            buttons([
                [{"text": "Банківська картка", "callback_data": "pay:Картка"}],
                [{"text": "Crypto Bot", "callback_data": "pay:Crypto Bot"}],
                [{"text": "Telegram Stars", "callback_data": "pay:Telegram Stars"}],
                [{"text": "Скасувати", "callback_data": "home"}]
            ])
        )
        return

    send(chat, "Оберіть розділ у меню або введіть /start.", main_menu())


def callback(c):
    data = c.get("data", "")
    user = c.get("from", {})
    message_data = c.get("message", {})
    chat = message_data.get("chat", {}).get("id")

    tg("answerCallbackQuery", {
        "callback_query_id": c["id"]
    })

    if chat is None:
        return

    if data == "home":
        start(chat)
        return

    # Вибір сервера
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

    # Вибір тестової оплати
    if data.startswith("pay:"):
        state = states.get(chat)

        if not state or state.get("step") != "payment":
            send(chat, "Замовлення застаріло. Почніть знову.", main_menu())
            return

        payment = data.split(":", 1)[1]

        order = (
            "Ігрова валюта (тестова заявка)\n"
            f"Сервер: {state['server']}\n"
            f"Кількість: {state['amount']:g} млн\n"
            f"Сума: {state['total']:g} грн\n"
            f"Спосіб оплати: {payment}\n"
            "Статус оплати: не оплачено, тестовий режим"
        )

        finish_order(chat, user, order)
        return

    # Скрипти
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

    # Telegram Stars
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

    # Демонстраційні країни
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
                "Це демонстраційний пункт. Замовлення на акаунти "
                "через бота не оформлюються.",
                buttons(back_button())
            )
        return

    # Недоступний демонстраційний пункт
    if data.startswith("unavailable:"):
        send(
            chat,
            "Ця позиція недоступна в тестовому боті.",
            buttons(back_button())
        )
        return


# Встановлення webhook під час запуску
if TOKEN and URL and SECRET:
    try:
        result = tg("setWebhook", {
            "url": URL + PATH,
            "allowed_updates": ["message", "callback_query"]
        })
        logging.info("Webhook встановлено: %s", result)
    except Exception:
        logging.exception("Не вдалося встановити webhook")
else:
    logging.warning(
        "Webhook не встановлено. Перевір BOT_TOKEN, "
        "RENDER_EXTERNAL_URL і WEBHOOK_SECRET."
    )
