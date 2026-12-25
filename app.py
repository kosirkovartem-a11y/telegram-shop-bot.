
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
DB_PATH = os.environ.get("DB_PATH", "shop.db")

states = {}


# =============== DATABASE ===============

def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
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
                price REAL NOT NULL,
                kind TEXT NOT NULL DEFAULT 'normal'
            )
        """)

        # Migration for an older database
        columns = [
            row["name"]
            for row in con.execute("PRAGMA table_info(products)").fetchall()
        ]

        if "kind" not in columns:
            con.execute(
                "ALTER TABLE products ADD COLUMN kind TEXT NOT NULL DEFAULT 'normal'"
            )

        # Create default categories
        defaults = ["Ігрова валюта", "Telegram Stars"]

        for name in defaults:
            con.execute(
                "INSERT OR IGNORE INTO categories(name) VALUES (?)",
                (name,)
            )

        currency_cat = con.execute(
            "SELECT id FROM categories WHERE name = ?",
            ("Ігрова валюта",)
        ).fetchone()["id"]

        stars_cat = con.execute(
            "SELECT id FROM categories WHERE name = ?",
            ("Telegram Stars",)
        ).fetchone()["id"]

        # Seed game currency products
        currency_prices = {
            "Сервер 01 — 1kk": 8,
            "Сервер 02 — 1kk": 7,
            "Сервер 03 — 1kk": 6,
            "Сервер 04 — 1kk": 6,
            "Сервер 05 — 1kk": 6,
            "Сервер 06 — 1kk": 7,
            "Сервер 07 — 1kk": 9
        }

        for name, price in currency_prices.items():
            exists = con.execute(
                "SELECT id FROM products WHERE name = ? AND kind = 'currency'",
                (name,)
            ).fetchone()

            if not exists:
                con.execute("""
                    INSERT INTO products
                    (category_id, name, description, price, kind)
                    VALUES (?, ?, ?, ?, 'currency')
                """, (
                    currency_cat,
                    name,
                    "Ціна вказана за 1 мільйон.",
                    price
                ))

        # Seed Telegram Stars products
        star_prices = {
            "100 Telegram Stars": 70,
            "200 Telegram Stars": 130,
            "300 Telegram Stars": 190,
            "500 Telegram Stars": 370
        }

        for name, price in star_prices.items():
            exists = con.execute(
                "SELECT id FROM products WHERE name = ? AND kind = 'stars'",
                (name,)
            ).fetchone()

            if not exists:
                con.execute("""
                    INSERT INTO products
                    (category_id, name, description, price, kind)
                    VALUES (?, ?, ?, ?, 'stars')
                """, (
                    stars_cat,
                    name,
                    "Пакет Telegram Stars.",
                    price
                ))


init_db()


# =============== TELEGRAM ===============

def tg(method, data):
    response = requests.post(
        API + "/" + method,
        json=data,
        timeout=20
    )
    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(result.get("description"))

    return result.get("result")


def send(chat, text, markup=None):
    data = {"chat_id": chat, "text": text}

    if markup:
        data["reply_markup"] = markup

    return tg("sendMessage", data)


def inline(rows):
    return {"inline_keyboard": rows}


def is_admin(user):
    return user.get("id") == ADMIN_ID


def answer_callback(callback_id):
    tg("answerCallbackQuery", {
        "callback_query_id": callback_id
    })


def notify_admin(order, user):
    username = (
        "@" + user["username"]
        if user.get("username")
        else "не вказаний"
    )

    send(
        ADMIN_ID,
        "🛒 НОВЕ ЗАМОВЛЕННЯ\n\n"
        + order
        + f"\n\nПокупець: {user.get('first_name', '')}"
        + f"\nUsername: {username}"
        + f"\nID: {user.get('id')}"
    )


# =============== MENUS ===============

def main_menu(chat):
    with db() as con:
        categories = con.execute(
            "SELECT * FROM categories ORDER BY id"
        ).fetchall()

    rows = []

    for category in categories:
        rows.append([{
            "text": "🛍 " + category["name"],
            "callback_data": f"cat:{category['id']}"
        }])

    rows.append([{
        "text": "🛟 Підтримка",
        "callback_data": "support"
    }])

    send(chat, "Вітаємо в магазині! Оберіть категорію:", inline(rows))


def admin_menu(chat):
    send(
        chat,
        "⚙️ АДМІН-ПАНЕЛЬ\n\nОберіть дію:",
        inline([
            [{"text": "➕ Створити категорію", "callback_data": "a:addcat"}],
            [{"text": "➕ Додати товар у категорію", "callback_data": "a:addproduct"}],
            [{"text": "📦 Усі товари", "callback_data": "a:list"}],
            [{"text": "✏️ Редагувати товар", "callback_data": "a:edit"}],
            [{"text": "🗑 Видалити товар", "callback_data": "a:delete"}],
            [{"text": "🏠 Головне меню", "callback_data": "home"}]
        ])
    )


def product_list(chat, category_id):
    with db() as con:
        category = con.execute(
            "SELECT * FROM categories WHERE id = ?",
            (category_id,)
        ).fetchone()

        products = con.execute(
            "SELECT * FROM products WHERE category_id = ? ORDER BY id",
            (category_id,)
        ).fetchall()

    if not category:
        send(chat, "Категорію не знайдено.")
        return

    if not products:
        send(chat, "У цій категорії поки немає товарів.")
        return

    rows = []

    for p in products:
        rows.append([{
            "text": f"{p['name']} — {p['price']:g} грн",
            "callback_data": f"p:{p['id']}"
        }])

    rows.append([{
        "text": "⬅️ До категорій",
        "callback_data": "home"
    }])

    send(chat, f"Категорія: {category['name']}", inline(rows))


def admin_products(chat, action):
    with db() as con:
        products = con.execute("""
            SELECT p.*, c.name AS category
            FROM products p
            LEFT JOIN categories c ON c.id = p.category_id
            ORDER BY c.id, p.id
        """).fetchall()

    if not products:
        send(chat, "Товарів поки немає.")
        return

    rows = []

    for p in products:
        name = f"{p['name']} — {p['price']:g} грн"
        rows.append([{
            "text": name[:60],
            "callback_data": f"{action}:{p['id']}"
        }])

    send(chat, "Оберіть товар:", inline(rows))


# =============== WEBHOOK ===============

@app.route("/")
def index():
    return "Bot is running!"


@app.route("/webhook/<secret>", methods=["POST"])
def webhook(secret):
    if secret != SECRET:
        return jsonify({"ok": False}), 403

    update = request.get_json(silent=True) or {}

    try:
        if "message" in update:
            message(update["message"])

        elif "callback_query" in update:
            callback(update["callback_query"])

    except Exception:
        logging.exception("Update error")

    return jsonify({"ok": True})


# =============== MESSAGES ===============

def message(m):
    chat = m["chat"]["id"]
    user = m.get("from", {})
    text = (m.get("text") or "").strip()

    if text in ("/start", "🏠 Головне меню"):
        states.pop(chat, None)
        main_menu(chat)
        return

    if text == "/admin":
        if not is_admin(user):
            send(chat, "⛔ Доступ заборонено.")
            return

        states.pop(chat, None)
        admin_menu(chat)
        return

    state = states.get(chat)

    # Add category
    if state and state.get("step") == "category_name":
        if not is_admin(user):
            states.pop(chat, None)
            send(chat, "⛔ Доступ заборонено.")
            return

        if len(text) < 2 or len(text) > 40:
            send(chat, "Назва має бути від 2 до 40 символів.")
            return

        try:
            with db() as con:
                con.execute(
                    "INSERT INTO categories(name) VALUES (?)",
                    (text,)
                )

            states.pop(chat, None)
            send(chat, "✅ Категорію створено!")
            admin_menu(chat)

        except sqlite3.IntegrityError:
            send(chat, "Така категорія вже існує.")
        return

    # Add product name
    if state and state.get("step") == "product_name":
        if not is_admin(user):
            states.pop(chat, None)
            return

        if len(text) < 2 or len(text) > 60:
            send(chat, "Назва має бути від 2 до 60 символів.")
            return

        state["name"] = text
        state["step"] = "product_description"
        send(chat, "Введи опис товару:")
        return

    # Add product description
    if state and state.get("step") == "product_description":
        if not is_admin(user):
            states.pop(chat, None)
            return

        state["description"] = text[:500]
        state["step"] = "product_price"
        send(chat, "Введи ціну товару в гривнях:")
        return

    # Add product price
    if state and state.get("step") == "product_price":
        if not is_admin(user):
            states.pop(chat, None)
            return

        try:
            price = float(text.replace(",", "."))
            if not 0 < price <= 1000000:
                raise ValueError
        except ValueError:
            send(chat, "Введи правильну ціну, наприклад 100 або 49.50.")
            return

        state["price"] = price

        with db() as con:
            categories = con.execute(
                "SELECT * FROM categories ORDER BY id"
            ).fetchall()

        if not categories:
            states.pop(chat, None)
            send(chat, "Спочатку створи категорію.")
            return

        state["step"] = "product_category"

        rows = []

        for cat in categories:
            rows.append([{
                "text": cat["name"],
                "callback_data": f"savecat:{cat['id']}"
            }])

        send(chat, "У яку категорію додати товар?", inline(rows))
        return

    # Edit product price
    if state and state.get("step") == "edit_price":
        if not is_admin(user):
            states.pop(chat, None)
            return

        try:
            price = float(text.replace(",", "."))
            if not 0 < price <= 1000000:
                raise ValueError
        except ValueError:
            send(chat, "Введи правильну ціну.")
            return

        with db() as con:
            con.execute(
                "UPDATE products SET price = ? WHERE id = ?",
                (price, state["product_id"])
            )

        states.pop(chat, None)
        send(chat, "✅ Ціну успішно змінено!")
        admin_menu(chat)
        return

    # Edit product name
    if state and state.get("step") == "edit_name":
        if not is_admin(user):
            states.pop(chat, None)
            return

        if len(text) < 2 or len(text) > 60:
            send(chat, "Назва має бути від 2 до 60 символів.")
            return

        with db() as con:
            con.execute(
                "UPDATE products SET name = ? WHERE id = ?",
                (text, state["product_id"])
            )

        states.pop(chat, None)
        send(chat, "✅ Назву змінено!")
        admin_menu(chat)
        return

    # Game currency quantity
    if state and state.get("step") == "currency_amount":
        value = text.replace(",", ".")

        if not re.fullmatch(r"\d{1,6}(\.\d{1,3})?", value):
            send(chat, "Введи кількість мільйонів, наприклад 2 або 2.5.")
            return

        amount = float(value)

        if not 0 < amount <= 100000:
            send(chat, "Некоректна кількість.")
            return

        total = round(amount * state["price"], 2)

        notify_admin(
            f"Ігрова валюта\n"
            f"Товар: {state['name']}\n"
            f"Кількість: {amount:g} млн\n"
            f"Ціна за 1 млн: {state['price']:g} грн\n"
            f"Сума: {total:g} грн",
            user
        )

        states.pop(chat, None)
        send(chat, "✅ Заявку передано адміністратору.")
        return

    send(chat, "Скористайся меню або введи /start.")


# =============== CALLBACKS ===============

def callback(c):
    data = c.get("data", "")
    chat = c["message"]["chat"]["id"]
    user = c.get("from", {})

    answer_callback(c["id"])

    if data == "home":
        states.pop(chat, None)
        main_menu(chat)
        return

    if data == "support":
        send(chat, f"Адміністратор: https://t.me/{ADMIN}")
        return

    # Protect every admin callback
    if data.startswith("a:") or data.startswith("savecat:") or \
       data.startswith("del:") or data.startswith("confirmdel:") or \
       data.startswith("edit:"):

        if not is_admin(user):
            send(chat, "⛔ Доступ заборонено.")
            return

    # Open admin menu
    if data == "a:menu":
        admin_menu(chat)
        return

    # Add category
    if data == "a:addcat":
        states[chat] = {"step": "category_name"}
        send(chat, "Введи назву нової категорії:")
        return

    # Start adding product
    if data == "a:addproduct":
        states[chat] = {"step": "product_name"}
        send(chat, "Введи назву товару:")
        return

    # List every product, including currency and Stars
    if data == "a:list":
        with db() as con:
            products = con.execute("""
                SELECT p.*, c.name AS category
                FROM products p
                LEFT JOIN categories c ON c.id = p.category_id
                ORDER BY c.id, p.id
            """).fetchall()

        if not products:
            send(chat, "Список товарів порожній.")
            return

        text = "📦 УСІ ТОВАРИ\n\n"

        for p in products:
            text += (
                f"ID: {p['id']}\n"
                f"Категорія: {p['category'] or 'Без категорії'}\n"
                f"Назва: {p['name']}\n"
                f"Ціна: {p['price']:g} грн\n"
                f"Тип: {p['kind']}\n\n"
            )

        send(chat, text[:4000])
        return

    # Choose product for editing
    if data == "a:edit":
        admin_products(chat, "edit")
        return

    if data.startswith("edit:"):
        product_id = int(data.split(":")[1])

        with db() as con:
            p = con.execute(
                "SELECT * FROM products WHERE id = ?",
                (product_id,)
            ).fetchone()

        if not p:
            send(chat, "Товар не знайдено.")
            return

        states[chat] = {
            "step": "edit_price",
            "product_id": product_id
        }

        send(
            chat,
            f"Товар: {p['name']}\n"
            f"Поточна ціна: {p['price']:g} грн\n\n"
            "Введи нову ціну:"
        )
        return

    # Choose product for deletion
    if data == "a:delete":
        admin_products(chat, "del")
        return

    if data.startswith("del:"):
        product_id = int(data.split(":")[1])

        with db() as con:
            p = con.execute(
                "SELECT * FROM products WHERE id = ?",
                (product_id,)
            ).fetchone()

        if not p:
            send(chat, "Товар уже не існує.")
            return

        send(
            chat,
            f"Точно видалити товар «{p['name']}»?",
            inline([
                [{"text": "✅ Так, видалити",
                  "callback_data": f"confirmdel:{product_id}"}],
                [{"text": "❌ Скасувати",
                  "callback_data": "a:menu"}]
            ])
        )
        return

    # Confirm deletion
    if data.startswith("confirmdel:"):
        product_id = int(data.split(":")[1])

        with db() as con:
            result = con.execute(
                "DELETE FROM products WHERE id = ?",
                (product_id,)
            )

        if result.rowcount:
            send(chat, "✅ Товар видалено.")
        else:
            send(chat, "Товар не знайдено.")

        admin_menu(chat)
        return

    # Save product into selected category
    if data.startswith("savecat:"):
        state = states.get(chat)

        if not state or state.get("step") != "product_category":
            send(chat, "Додавання товару застаріло. Почни знову.")
            return

        category_id = int(data.split(":")[1])

        with db() as con:
            category = con.execute(
                "SELECT id FROM categories WHERE id = ?",
                (category_id,)
            ).fetchone()

            if not category:
                send(chat, "Категорію не знайдено.")
                return

            con.execute("""
                INSERT INTO products
                (category_id, name, description, price, kind)
                VALUES (?, ?, ?, ?, 'normal')
            """, (
                category_id,
                state["name"],
                state["description"],
                state["price"]
            ))

        states.pop(chat, None)

        send(chat, "✅ Товар додано до категорії!")
        admin_menu(chat)
        return

    # Customer opens category
    if data.startswith("cat:"):
        category_id = int(data.split(":")[1])
        product_list(chat, category_id)
        return

    # Customer opens product
    if data.startswith("p:"):
        product_id = int(data.split(":")[1])

        with db() as con:
            p = con.execute(
                "SELECT * FROM products WHERE id = ?",
                (product_id,)
            ).fetchone()

        if not p:
            send(chat, "Товар не знайдено.")
            return

        send(
            chat,
            f"🛍 {p['name']}\n\n"
            f"{p['description'] or 'Опис відсутній'}\n\n"
            f"💰 Ціна: {p['price']:g} грн",
            inline([[
                {"text": "🛒 Замовити", "callback_data": f"order:{product_id}"}
            ]])
        )
        return

    # Customer orders product
    if data.startswith("order:"):
        product_id = int(data.split(":")[1])

        with db() as con:
            p = con.execute(
                "SELECT * FROM products WHERE id = ?",
                (product_id,)
            ).fetchone()

        if not p:
            send(chat, "Товар не знайдено.")
            return

        if p["kind"] == "currency":
            states[chat] = {
                "step": "currency_amount",
                "name": p["name"],
                "price": p["price"]
            }
            send(
                chat,
                f"{p['name']}\n"
                f"Ціна за 1 млн: {p['price']:g} грн.\n"
                "Введи кількість мільйонів:"
            )
            return

        notify_admin(
            f"Товар: {p['name']}\n"
            f"Ціна: {p['price']:g} грн",
            user
        )

        send(chat, "✅ Заявку надіслано адміністратору!")
        return


# =============== SET WEBHOOK ===============

if URL:
    try:
        tg("setWebhook", {
            "url": URL + "/webhook/" + SECRET,
            "allowed_updates": ["message", "callback_query"]
        })
        logging.info("Webhook configured")
    except Exception:
        logging.exception("Webhook setup failed")
