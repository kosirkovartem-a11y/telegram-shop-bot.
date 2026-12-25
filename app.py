
import os
import re
import sqlite3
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
SECRET = os.environ["WEBHOOK_SECRET"]
PATH = f"/webhook/{SECRET}"

DB = "shop.db"
states = {}


# ---------- DATABASE ----------

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                price REAL NOT NULL
            )
        """)


init_db()


# ---------- TELEGRAM ----------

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


def buttons(rows):
    return {"inline_keyboard": rows}


def is_admin(user):
    return user.get("id") == ADMIN_ID


def notify(order, user):
    username = "@" + user["username"] if user.get("username") else "не вказаний"
    text = (
        "🛒 НОВЕ ЗАМОВЛЕННЯ\n\n" + order +
        f"\n\nПокупець: {user.get('first_name', '')}"
        f"\nUsername: {username}\nID: {user['id']}"
    )
    tg("sendMessage", {"chat_id": ADMIN_ID, "text": text})


# ---------- MENUS ----------

def main_menu(user):
    rows = []

    with db() as con:
        categories = con.execute(
            "SELECT * FROM categories ORDER BY id"
        ).fetchall()

    for cat in categories:
        rows.append([{
            "text": "🛍 " + cat["name"],
            "callback_data": f"cat:{cat['id']}"
        }])

    keyboard = [
        [{"text": "🎮 Ігрова валюта"}],
        [{"text": "⭐ Telegram Stars"}],
        [{"text": "🛟 Підтримка"}]
    ]

    if is_admin(user):
        keyboard.append([{"text": "⚙️ Адмін-панель"}])

    return {
        "keyboard": keyboard,
        "resize_keyboard": True
    }


def start(chat, user):
    states.pop(chat, None)
    send(chat, "Вітаємо! Оберіть розділ:", main_menu(user))


def admin_menu(chat):
    send(
        chat,
        "⚙️ АДМІН-ПАНЕЛЬ\n\nОберіть дію:",
        buttons([
            [{"text": "➕ Додати категорію", "callback_data": "admin:addcat"}],
            [{"text": "➕ Додати товар", "callback_data": "admin:addproduct"}],
            [{"text": "📦 Список товарів", "callback_data": "admin:list"}],
            [{"text": "🗑 Видалити товар", "callback_data": "admin:delete"}],
            [{"text": "🏠 Головне меню", "callback_data": "home"}]
        ])
    )


# ---------- WEBHOOK ----------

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


# ---------- MESSAGES ----------

def message(m):
    chat = m["chat"]["id"]
    user = m.get("from", {})
    text = (m.get("text") or "").strip()

    if text == "/start" or text == "🏠 Головне меню":
        start(chat, user)
        return

    if text == "/admin" or text == "⚙️ Адмін-панель":
        if not is_admin(user):
            send(chat, "⛔ Немає доступу.")
            return
        admin_menu(chat)
        return

    if text == "🛟 Підтримка":
        send(chat, f"Адміністратор: https://t.me/{ADMIN}", main_menu(user))
        return

    if text == "🎮 Ігрова валюта":
        prices = {
            "01": 8, "02": 7, "03": 6,
            "04": 6, "05": 6, "06": 7, "07": 9
        }
        rows = [
            [{"text": f"Сервер {s} — {p} грн / 1kk",
              "callback_data": f"server:{s}"}]
            for s, p in prices.items()
        ]
        rows.append([{"text": "🏠 Головне меню", "callback_data": "home"}])
        send(chat, "Оберіть сервер:", buttons(rows))
        return

    if text == "⭐ Telegram Stars":
        stars = {"100": 70, "200": 130, "300": 190, "500": 370}
        rows = [
            [{"text": f"{q} Stars — {p} грн",
              "callback_data": f"stars:{q}"}]
            for q, p in stars.items()
        ]
        rows.append([{"text": "🏠 Головне меню", "callback_data": "home"}])
        send(chat, "Оберіть кількість:", buttons(rows))
        return

    state = states.get(chat)

    if state and state.get("step") == "add_category":
        if len(text) < 2 or len(text) > 40:
            send(chat, "Назва має містити від 2 до 40 символів.")
            return

        try:
            with db() as con:
                con.execute(
                    "INSERT INTO categories(name) VALUES (?)", (text,)
                )
            states.pop(chat, None)
            send(chat, "✅ Категорію додано.")
            admin_menu(chat)
        except sqlite3.IntegrityError:
            send(chat, "Така категорія вже існує. Введи іншу назву.")
        return

    if state and state.get("step") == "product_name":
        if len(text) < 2 or len(text) > 60:
            send(chat, "Назва має містити від 2 до 60 символів.")
            return
        states[chat] = {"step": "product_description", "name": text}
        send(chat, "Введи опис товару:")
        return

    if state and state.get("step") == "product_description":
        states[chat]["description"] = text[:500]
        states[chat]["step"] = "product_price"
        send(chat, "Введи ціну товару в гривнях:")
        return

    if state and state.get("step") == "product_price":
        try:
            price = float(text.replace(",", "."))
            if price <= 0 or price > 1000000:
                raise ValueError()
        except ValueError:
            send(chat, "Введи коректну ціну, наприклад 100 або 49.50.")
            return

        states[chat]["price"] = price
        states[chat]["step"] = "product_category"

        with db() as con:
            cats = con.execute(
                "SELECT * FROM categories ORDER BY id"
            ).fetchall()

        if not cats:
            states.pop(chat, None)
            send(chat, "Спочатку створи категорію через адмін-панель.")
            return

        rows = [[{
            "text": cat["name"],
            "callback_data": f"choosecat:{cat['id']}"
        }] for cat in cats]

        send(chat, "Оберіть категорію товару:", buttons(rows))
        return

    send(chat, "Оберіть розділ у меню.", main_menu(user))


# ---------- CALLBACKS ----------

def callback(c):
    data = c.get("data", "")
    chat = c["message"]["chat"]["id"]
    user = c["from"]

    tg("answerCallbackQuery", {"callback_query_id": c["id"]})

    if data == "home":
        start(chat, user)
        return

    # Admin protection
    if data.startswith("admin:") or data.startswith("choosecat:"):
        if not is_admin(user):
            send(chat, "⛔ Немає доступу.")
            return

    if data == "admin:addcat":
        states[chat] = {"step": "add_category"}
        send(chat, "Введи назву нової категорії:")
        return

    if data == "admin:addproduct":
        with db() as con:
            count = con.execute(
                "SELECT COUNT(*) FROM categories"
            ).fetchone()[0]

        if count == 0:
            send(chat, "Спочатку створи категорію.")
            return

        states[chat] = {"step": "product_name"}
        send(chat, "Введи назву нового товару:")
        return

    if data == "admin:list":
        with db() as con:
            products = con.execute("""
                SELECT p.*, c.name AS category
                FROM products p
                JOIN categories c ON c.id = p.category_id
                ORDER BY p.id
            """).fetchall()

        if not products:
            send(chat, "Товарів поки немає.")
            return

        result = "📦 ТОВАРИ:\n\n"
        for p in products:
            result += (
                f"ID: {p['id']}\n"
                f"Назва: {p['name']}\n"
                f"Категорія: {p['category']}\n"
                f"Ціна: {p['price']} грн\n\n"
            )
        send(chat, result[:4000])
        return

    if data == "admin:delete":
        with db() as con:
            products = con.execute(
                "SELECT * FROM products ORDER BY id"
            ).fetchall()

        if not products:
            send(chat, "Немає товарів для видалення.")
            return

        rows = [[{
            "text": f"🗑 {p['name']} — {p['price']} грн",
            "callback_data": f"delproduct:{p['id']}"
        }] for p in products]

        send(chat, "Оберіть товар для видалення:", buttons(rows))
        return

    if data.startswith("delproduct:"):
        if not is_admin(user):
            send(chat, "⛔ Немає доступу.")
            return

        product_id = data.split(":")[1]
        with db() as con:
            con.execute("DELETE FROM products WHERE id = ?", (product_id,))

        send(chat, "✅ Товар видалено.")
        admin_menu(chat)
        return

    if data.startswith("choosecat:"):
        state = states.get(chat)
        if not state or state.get("step") != "product_category":
            send(chat, "Дія застаріла. Почни додавання товару знову.")
            return

        category_id = int(data.split(":")[1])

        with db() as con:
            category = con.execute(
                "SELECT id FROM categories WHERE id = ?", (category_id,)
            ).fetchone()

            if not category:
                send(chat, "Категорію не знайдено.")
                return

            con.execute("""
                INSERT INTO products(category_id, name, description, price)
                VALUES (?, ?, ?, ?)
            """, (
                category_id,
                state["name"],
                state.get("description", ""),
                state["price"]
            ))

        states.pop(chat, None)
        send(chat, "✅ Товар успішно додано!")
        admin_menu(chat)
        return

    if data.startswith("cat:"):
        category_id = int(data.split(":")[1])

        with db() as con:
            products = con.execute(
                "SELECT * FROM products WHERE category_id = ?",
                (category_id,)
            ).fetchall()

        if not products:
            send(chat, "У цій категорії поки немає товарів.")
            return

        rows = [[{
            "text": f"{p['name']} — {p['price']} грн",
            "callback_data": f"product:{p['id']}"
        }] for p in products]

        rows.append([{"text": "🏠 Головне меню", "callback_data": "home"}])
        send(chat, "Оберіть товар:", buttons(rows))
        return

    if data.startswith("product:"):
        product_id = int(data.split(":")[1])

        with db() as con:
            p = con.execute(
                "SELECT * FROM products WHERE id = ?", (product_id,)
            ).fetchone()

        if not p:
            send(chat, "Товар більше не доступний.")
            return

        description = p["description"] or "Опис відсутній"
        send(
            chat,
            f"🛍 {p['name']}\n\n{description}\n\n"
            f"💰 Ціна: {p['price']} грн",
            buttons([[
                {"text": "Замовити", "callback_data": f"order:{p['id']}"}
            ]])
        )
        return

    if data.startswith("order:"):
        product_id = int(data.split(":")[1])

        with db() as con:
            p = con.execute(
                "SELECT * FROM products WHERE id = ?", (product_id,)
            ).fetchone()

        if not p:
            send(chat, "Товар більше не доступний.")
            return

        notify(
            f"Товар: {p['name']}\nЦіна: {p['price']} грн",
            user
        )
        send(
            chat,
            f"✅ Заявку надіслано!\nАдміністратор: https://t.me/{ADMIN}"
        )
        return

    # Existing server order
    if data.startswith("server:"):
        server = data.split(":")[1]
        prices = {
            "01": 8, "02": 7, "03": 6,
            "04": 6, "05": 6, "06": 7, "07": 9
        }

        if server not in prices:
            return

        states[chat] = {"step": "amount", "server": server}
        send(chat, f"Сервер {server}. Ціна {prices[server]} грн за 1kk.")
        return

    if data.startswith("stars:"):
        qty = data.split(":")[1]
        stars = {"100": 70, "200": 130, "300": 190, "500": 370}

        if qty not in stars:
            return

        notify(
            f"Telegram Stars\nКількість: {qty}\nСума: {stars[qty]} грн",
            user
        )
        send(chat, "✅ Заявку надіслано адміністратору.")
        return


# ---------- WEBHOOK SETUP ----------

if URL:
    try:
        tg("setWebhook", {
            "url": URL + PATH,
            "allowed_updates": ["message", "callback_query"]
        })
    except Exception:
        logging.exception("Webhook setup failed")
