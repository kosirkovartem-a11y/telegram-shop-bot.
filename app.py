
import os
import re
import sqlite3
import logging
import requests

from flask import Flask, request, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

# ---------- SETTINGS ----------

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = 8901528133
ADMIN = "rylesi"

API = f"https://api.telegram.org/bot{TOKEN}"
URL = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
SECRET = os.environ["WEBHOOK_SECRET"]
DB_PATH = os.environ.get("DB_PATH", "shop.db")

states = {}

SERVER_PRICES = {
    "01": 8, "02": 7, "03": 6,
    "04": 6, "05": 7, "06": 7, "07": 9
}

STAR_PRICES = {
    "100": 70, "200": 130,
    "300": 190, "500": 370
}


# ---------- DATABASE ----------

def db():
    con = sqlite3.connect(DB_PATH, timeout=20)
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


# ---------- TELEGRAM API ----------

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
    data = {
        "chat_id": chat,
        "text": text
    }

    if markup:
        data["reply_markup"] = markup

    return tg("sendMessage", data)


def inline(rows):
    return {"inline_keyboard": rows}


def is_admin(user):
    return user.get("id") == ADMIN_ID


def notify_admin(order, user):
    username = (
        "@" + user["username"]
        if user.get("username")
        else "не вказаний"
    )

    text = (
        "🛒 НОВЕ ЗАМОВЛЕННЯ\n\n"
        + order
        + f"\n\nПокупець: {user.get('first_name', '')}"
        + f"\nUsername: {username}"
        + f"\nID: {user.get('id')}"
    )

    tg("sendMessage", {
        "chat_id": ADMIN_ID,
        "text": text
    })


# ---------- MAIN MENU ----------

def main_menu(user):
    keyboard = []

    # Категорії показуються всім користувачам.
    with db() as con:
        categories = con.execute(
            "SELECT id, name FROM categories ORDER BY id"
        ).fetchall()

    for category in categories:
        keyboard.append([{
            "text": "🛍 " + category["name"]
        }])

    keyboard.extend([
        [{"text": "🎮 Ігрова валюта"}],
        [{"text": "⭐ Telegram Stars"}],
        [{"text": "🛟 Підтримка"}]
    ])

    if is_admin(user):
        keyboard.append([{"text": "⚙️ Адмін-панель"}])

    return {
        "keyboard": keyboard,
        "resize_keyboard": True
    }


def start(chat, user):
    states.pop(chat, None)
    send(
        chat,
        "Вітаємо в магазині!\nОберіть потрібний розділ:",
        main_menu(user)
    )


# ---------- ADMIN PANEL ----------

def admin_menu(chat):
    send(
        chat,
        "⚙️ АДМІН-ПАНЕЛЬ\n\nОберіть дію:",
        inline([
            [{
                "text": "➕ Додати категорію",
                "callback_data": "admin:addcat"
            }],
            [{
                "text": "➕ Додати товар",
                "callback_data": "admin:addproduct"
            }],
            [{
                "text": "📦 Список товарів",
                "callback_data": "admin:list"
            }],
            [{
                "text": "✏️ Змінити ціну",
                "callback_data": "admin:editprice"
            }],
            [{
                "text": "🗑 Видалити товар",
                "callback_data": "admin:delete"
            }],
            [{
                "text": "🏠 Головне меню",
                "callback_data": "home"
            }]
        ])
    )


def show_products(chat, category_id):
    with db() as con:
        products = con.execute(
            """
            SELECT id, name, price
            FROM products
            WHERE category_id = ?
            ORDER BY id
            """,
            (category_id,)
        ).fetchall()

    if not products:
        send(chat, "У цій категорії поки немає товарів.")
        return

    rows = []

    for product in products:
        rows.append([{
            "text": f"{product['name']} — {product['price']:g} грн",
            "callback_data": f"product:{product['id']}"
        }])

    rows.append([{
        "text": "🏠 Головне меню",
        "callback_data": "home"
    }])

    send(chat, "Оберіть товар:", inline(rows))


# ---------- WEBHOOK ----------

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


# ---------- MESSAGE HANDLER ----------

def message(m):
    chat = m["chat"]["id"]
    user = m.get("from", {})
    text = (m.get("text") or "").strip()

    if text in ("/start", "🏠 Головне меню"):
        start(chat, user)
        return

    if text == "/admin" or text == "⚙️ Адмін-панель":
        if not is_admin(user):
            send(chat, "⛔ У тебе немає доступу.")
            return

        admin_menu(chat)
        return

    if text == "🛟 Підтримка":
        send(
            chat,
            f"Адміністратор: https://t.me/{ADMIN}",
            main_menu(user)
        )
        return

    if text == "🎮 Ігрова валюта":
        rows = []

        for server, price in SERVER_PRICES.items():
            rows.append([{
                "text": f"Сервер {server} — {price} грн / 1kk",
                "callback_data": f"server:{server}"
            }])

        rows.append([{
            "text": "🏠 Головне меню",
            "callback_data": "home"
        }])

        send(chat, "Оберіть сервер:", inline(rows))
        return

    if text == "⭐ Telegram Stars":
        rows = []

        for quantity, price in STAR_PRICES.items():
            rows.append([{
                "text": f"{quantity} Stars — {price} грн",
                "callback_data": f"stars:{quantity}"
            }])

        send(chat, "Оберіть кількість:", inline(rows))
        return

    # Category buttons are ordinary reply-keyboard buttons.
    if text.startswith("🛍 "):
        category_name = text[3:]

        with db() as con:
            category = con.execute(
                "SELECT id FROM categories WHERE name = ?",
                (category_name,)
            ).fetchone()

        if category:
            show_products(chat, category["id"])
            return

    state = states.get(chat)

    # Add category
    if state and state.get("step") == "add_category":
        if len(text) < 2 or len(text) > 40:
            send(chat, "Назва має містити від 2 до 40 символів.")
            return

        try:
            with db() as con:
                con.execute(
                    "INSERT INTO categories(name) VALUES (?)",
                    (text,)
                )

            states.pop(chat, None)

            send(chat, "✅ Категорію додано!")
            send(
                chat,
                "Онови меню командою /start, щоб побачити категорію."
            )
            admin_menu(chat)

        except sqlite3.IntegrityError:
            send(chat, "Така категорія вже існує.")

        return

    # Add product: name
    if state and state.get("step") == "product_name":
        if len(text) < 2 or len(text) > 60:
            send(chat, "Назва має містити від 2 до 60 символів.")
            return

        states[chat] = {
            "step": "product_description",
            "name": text
        }

        send(chat, "Введи опис товару:")
        return

    # Add product: description
    if state and state.get("step") == "product_description":
        states[chat]["description"] = text[:500]
        states[chat]["step"] = "product_price"

        send(chat, "Введи ціну товару в гривнях:")
        return

    # Add product: price
    if state and state.get("step") == "product_price":
        try:
            price = float(text.replace(",", "."))

            if price <= 0 or price > 1000000:
                raise ValueError

        except ValueError:
            send(chat, "Введи коректну ціну, наприклад 100 або 49.50.")
            return

        states[chat]["price"] = price
        states[chat]["step"] = "product_category"

        with db() as con:
            categories = con.execute(
                "SELECT id, name FROM categories ORDER BY id"
            ).fetchall()

        if not categories:
            states.pop(chat, None)
            send(chat, "Спочатку створи категорію.")
            return

        rows = []

        for category in categories:
            rows.append([{
                "text": category["name"],
                "callback_data": f"choosecat:{category['id']}"
            }])

        send(
            chat,
            "Оберіть категорію для товару:",
            inline(rows)
        )
        return

    # Edit product price
    if state and state.get("step") == "edit_price":
        try:
            price = float(text.replace(",", "."))

            if price <= 0 or price > 1000000:
                raise ValueError

        except ValueError:
            send(chat, "Введи коректну ціну.")
            return

        product_id = state["product_id"]

        with db() as con:
            con.execute(
                "UPDATE products SET price = ? WHERE id = ?",
                (price, product_id)
            )

        states.pop(chat, None)

        send(chat, "✅ Ціну змінено!")
        admin_menu(chat)
        return

    # Game currency quantity
    if state and state.get("step") == "amount":
        value = text.replace(",", ".")

        if not re.fullmatch(r"\d{1,6}(\.\d{1,3})?", value):
            send(chat, "Введи кількість мільйонів, наприклад 2 або 2.5.")
            return

        amount = float(value)

        if amount <= 0 or amount > 100000:
            send(chat, "Некоректна кількість.")
            return

        server = state["server"]
        price = SERVER_PRICES[server]
        total = round(amount * price, 2)

        states[chat] = {
            "step": "payment",
            "server": server,
            "amount": amount,
            "total": total
        }

        send(
            chat,
            f"Сервер: {server}\n"
            f"Кількість: {amount:g} млн\n"
            f"Ціна: {price} грн за 1 млн\n"
            f"Сума: {total:g} грн\n\n"
            "Оберіть спосіб оплати:",
            inline([
                [{"text": "Банківська картка", "callback_data": "pay:Картка"}],
                [{"text": "Crypto Bot", "callback_data": "pay:Crypto Bot"}],
                [{"text": "Telegram Stars", "callback_data": "pay:Telegram Stars"}],
                [{"text": "Скасувати", "callback_data": "home"}]
            ])
        )
        return

    send(chat, "Оберіть розділ у меню.", main_menu(user))


# ---------- CALLBACK HANDLER ----------

def callback(c):
    data = c.get("data", "")
    chat = c["message"]["chat"]["id"]
    user = c["from"]

    tg("answerCallbackQuery", {
        "callback_query_id": c["id"]
    })

    # Main menu
    if data == "home":
        start(chat, user)
        return

    # All admin actions require admin ID.
    if data.startswith("admin:") or data.startswith("choosecat:") or data.startswith("delproduct:") or data.startswith("editproduct:"):
        if not is_admin(user):
            send(chat, "⛔ У тебе немає доступу.")
            return

    # Admin: add category
    if data == "admin:addcat":
        states[chat] = {"step": "add_category"}
        send(chat, "Введи назву нової категорії:")
        return

    # Admin: add product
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

    # Admin: list products
    if data == "admin:list":
        with db() as con:
            products = con.execute("""
                SELECT p.id, p.name, p.price, c.name AS category
                FROM products p
                JOIN categories c ON c.id = p.category_id
                ORDER BY p.id
            """).fetchall()

        if not products:
            send(chat, "Товарів поки немає.")
            return

        result = "📦 СПИСОК ТОВАРІВ\n\n"

        for p in products:
            result += (
                f"ID: {p['id']}\n"
                f"Назва: {p['name']}\n"
                f"Категорія: {p['category']}\n"
                f"Ціна: {p['price']:g} грн\n\n"
            )

        send(chat, result[:4000])
        return

    # Admin: delete product menu
    if data == "admin:delete":
        with db() as con:
            products = con.execute(
                "SELECT id, name, price FROM products ORDER BY id"
            ).fetchall()

        if not products:
            send(chat, "Немає товарів для видалення.")
            return

        rows = []

        for p in products:
            rows.append([{
                "text": f"🗑 {p['name']} — {p['price']:g} грн",
                "callback_data": f"delproduct:{p['id']}"
            }])

        send(chat, "Оберіть товар для видалення:", inline(rows))
        return

    # Admin: delete product
    if data.startswith("delproduct:"):
        product_id = data.split(":")[1]

        with db() as con:
            con.execute(
                "DELETE FROM products WHERE id = ?",
                (product_id,)
            )

        send(chat, "✅ Товар видалено.")
        admin_menu(chat)
        return

    # Admin: edit price menu
    if data == "admin:editprice":
        with db() as con:
            products = con.execute(
                "SELECT id, name, price FROM products ORDER BY id"
            ).fetchall()

        if not products:
            send(chat, "Немає товарів для редагування.")
            return

        rows = []

        for p in products:
            rows.append([{
                "text": f"✏️ {p['name']} — {p['price']:g} грн",
                "callback_data": f"editproduct:{p['id']}"
            }])

        send(chat, "Оберіть товар:", inline(rows))
        return

    # Admin: choose product to edit
    if data.startswith("editproduct:"):
        product_id = int(data.split(":")[1])

        with db() as con:
            product = con.execute(
                "SELECT id, name FROM products WHERE id = ?",
                (product_id,)
            ).fetchone()

        if not product:
            send(chat, "Товар не знайдено.")
            return

        states[chat] = {
            "step": "edit_price",
            "product_id": product_id
        }

        send(
            chat,
            f"Введи нову ціну для «{product['name']}»:"
        )
        return

    # Admin: save product in selected category
    if data.startswith("choosecat:"):
        state = states.get(chat)

        if not state or state.get("step") != "product_category":
            send(chat, "Дія застаріла. Почни додавання товару знову.")
            return

        try:
            category_id = int(data.split(":")[1])
        except ValueError:
            return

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
                (category_id, name, description, price)
                VALUES (?, ?, ?, ?)
            """, (
                category_id,
                state["name"],
                state.get("description", ""),
                state["price"]
            ))

        states.pop(chat, None)

        send(
            chat,
            "✅ Товар успішно додано!\n"
            "Покупці побачать його у відповідній категорії."
        )

        admin_menu(chat)
        return

    # Customer: open category
    if data.startswith("cat:"):
        try:
            category_id = int(data.split(":")[1])
        except ValueError:
            return

        show_products(chat, category_id)
        return

    # Customer: open product
    if data.startswith("product:"):
        try:
            product_id = int(data.split(":")[1])
        except ValueError:
            return

        with db() as con:
            product = con.execute(
                "SELECT * FROM products WHERE id = ?",
                (product_id,)
            ).fetchone()

        if not product:
            send(chat, "Товар більше не доступний.")
            return

        description = product["description"] or "Опис відсутній"

        send(
            chat,
            f"🛍 {product['name']}\n\n"
            f"{description}\n\n"
            f"💰 Ціна: {product['price']:g} грн",
            inline([[
                {
                    "text": "Замовити",
                    "callback_data": f"order:{product_id}"
                }
            ]])
        )
        return

    # Customer: order product
    if data.startswith("order:"):
        try:
            product_id = int(data.split(":")[1])
        except ValueError:
            return

        with db() as con:
            product = con.execute(
                "SELECT * FROM products WHERE id = ?",
                (product_id,)
            ).fetchone()

        if not product:
            send(chat, "Товар більше не доступний.")
            return

        notify_admin(
            f"Товар: {product['name']}\n"
            f"Ціна: {product['price']:g} грн",
            user
        )

        send(
            chat,
            "✅ Заявку надіслано адміністратору!\n"
            f"Для завершення: https://t.me/{ADMIN}"
        )
        return

    # Game currency: select server
    if data.startswith("server:"):
        server = data.split(":")[1]

        if server not in SERVER_PRICES:
            return

        states[chat] = {
            "step": "amount",
            "server": server
        }

        send(
            chat,
            f"Сервер {server}. "
            f"Ціна {SERVER_PRICES[server]} грн за 1kk.\n"
            "Напиши кількість мільйонів:"
        )
        return

    # Game currency: payment choice
    if data.startswith("pay:"):
        state = states.get(chat)

        if not state or state.get("step") != "payment":
            send(chat, "Замовлення застаріло. Почни знову.")
            return

        payment = data.split(":", 1)[1]

        notify_admin(
            f"Ігрова валюта\n"
            f"Сервер: {state['server']}\n"
            f"Кількість: {state['amount']:g} млн\n"
            f"Сума: {state['total']:g} грн\n"
            f"Обраний спосіб оплати: {payment}",
            user
        )

        states.pop(chat, None)

        send(
            chat,
            "✅ Заявку надіслано адміністратору!\n"
            f"Для завершення: https://t.me/{ADMIN}"
        )
        return

    # Telegram Stars request
    if data.startswith("stars:"):
        quantity = data.split(":")[1]

        if quantity not in STAR_PRICES:
            return

        notify_admin(
            f"Telegram Stars\n"
            f"Кількість: {quantity}\n"
            f"Сума: {STAR_PRICES[quantity]} грн",
            user
        )

        send(
            chat,
            "✅ Заявку надіслано адміністратору!\n"
            f"Адміністратор: https://t.me/{ADMIN}"
        )
        return


# ---------- SET WEBHOOK ----------

if URL:
    try:
        tg("setWebhook", {
            "url": URL + "/webhook/" + SECRET,
            "allowed_updates": ["message", "callback_query"]
        })
        logging.info("Telegram webhook configured")

    except Exception:
        logging.exception("Webhook setup failed")


