
import os
import sqlite3
import logging
import requests

from flask import Flask, request, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

# ==================================================
# НАСТРОЙКИ
# ==================================================

TOKEN = os.environ["BOT_TOKEN"]
ORDERS_TOKEN = os.environ["ORDERS_BOT_TOKEN"]

ADMIN_ID = 8901528133
ORDERS_CHAT_ID = 8901528133

API = f"https://api.telegram.org/bot{TOKEN}"
ORDERS_API = f"https://api.telegram.org/bot{ORDERS_TOKEN}"

DOMAIN = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "")
URL = f"https://{DOMAIN}" if DOMAIN else ""
SECRET = os.environ.get("WEBHOOK_SECRET", "")

DB_PATH = "shop.db"
states = {}

PERMISSIONS = {
    "orders": "Управление заказами",
    "products": "Управление товарами и категориями",
    "broadcast": "Рассылка сообщений",
    "pause": "Остановка заказов"
}

# ==================================================
# БАЗА ДАННЫХ
# ==================================================

def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category_id INTEGER,
            name TEXT,
            price REAL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            name TEXT PRIMARY KEY,
            value TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS admins (
            user_id INTEGER PRIMARY KEY
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS permissions (
            user_id INTEGER,
            permission TEXT,
            enabled INTEGER DEFAULT 0,
            PRIMARY KEY(user_id, permission)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            product TEXT,
            amount TEXT,
            price REAL,
            status TEXT DEFAULT 'Новая',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        INSERT OR IGNORE INTO settings(name,value)
        VALUES('orders_paused','0')
    """)

    cur.execute("""
        INSERT OR IGNORE INTO settings(name,value)
        VALUES('defaults_created','0')
    """)

    cur.execute(
        "INSERT OR IGNORE INTO admins(user_id) VALUES(?)",
        (ADMIN_ID,)
    )

    created = cur.execute(
        "SELECT value FROM settings WHERE name='defaults_created'"
    ).fetchone()

    if not created or created["value"] != "1":

        for name in ["Игровая валюта", "Звёзды Telegram"]:
            cur.execute(
                "INSERT OR IGNORE INTO categories(name) VALUES(?)",
                (name,)
            )

        currency = cur.execute(
            "SELECT id FROM categories WHERE name='Игровая валюта'"
        ).fetchone()

        stars = cur.execute(
            "SELECT id FROM categories WHERE name='Звёзды Telegram'"
        ).fetchone()

        if currency:
            products = [
                ("Сервер 01 — 1kk", 8),
                ("Сервер 02 — 1kk", 7),
                ("Сервер 03 — 1kk", 6),
                ("Сервер 04 — 1kk", 6),
                ("Сервер 05 — 1kk", 6),
                ("Сервер 06 — 1kk", 7),
                ("Сервер 07 — 1kk", 9)
            ]

            for name, price in products:
                cur.execute("""
                    INSERT INTO products(category_id,name,price)
                    SELECT ?,?,?
                    WHERE NOT EXISTS(
                        SELECT 1 FROM products
                        WHERE category_id=? AND name=?
                    )
                """, (
                    currency["id"], name, price,
                    currency["id"], name
                ))

        if stars:
            products = [
                ("100 Telegram Stars", 70),
                ("200 Telegram Stars", 130),
                ("300 Telegram Stars", 190),
                ("500 Telegram Stars", 370)
            ]

            for name, price in products:
                cur.execute("""
                    INSERT INTO products(category_id,name,price)
                    SELECT ?,?,?
                    WHERE NOT EXISTS(
                        SELECT 1 FROM products
                        WHERE category_id=? AND name=?
                    )
                """, (
                    stars["id"], name, price,
                    stars["id"], name
                ))

        cur.execute(
            "UPDATE settings SET value='1' WHERE name='defaults_created'"
        )

    conn.commit()
    conn.close()


init_db()

# ==================================================
# TELEGRAM API
# ==================================================

def tg(method, data=None, bot=API):
    try:
        response = requests.post(
            f"{bot}/{method}",
            json=data or {},
            timeout=25
        )

        result = response.json()

        if not result.get("ok"):
            logging.error("Telegram API error: %s", result)

        return result

    except Exception:
        logging.exception("Telegram request error")
        return {"ok": False}


def send(chat_id, text, keyboard=None, bot=API):
    data = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML"
    }

    if keyboard:
        data["reply_markup"] = {
            "inline_keyboard": keyboard
        }

    return tg("sendMessage", data, bot)


def answer_callback(callback_id, text="", bot=API):
    return tg("answerCallbackQuery", {
        "callback_query_id": callback_id,
        "text": text
    }, bot)


def button(text, data):
    return {
        "text": text,
        "callback_data": data
    }


# ==================================================
# АДМИНИСТРАТОРЫ
# ==================================================

def is_admin(user_id):
    if user_id == ADMIN_ID:
        return True

    conn = db()
    row = conn.execute(
        "SELECT user_id FROM admins WHERE user_id=?",
        (user_id,)
    ).fetchone()
    conn.close()

    return bool(row)


def has_permission(user_id, permission):
    if user_id == ADMIN_ID:
        return True

    if not is_admin(user_id):
        return False

    conn = db()
    row = conn.execute("""
        SELECT enabled FROM permissions
        WHERE user_id=? AND permission=?
    """, (user_id, permission)).fetchone()
    conn.close()

    return bool(row and row["enabled"])


def admin_menu(user_id):
    keyboard = []

    if has_permission(user_id, "orders"):
        keyboard.append([
            button("📦 Заказы", "admin:orders")
        ])

    if has_permission(user_id, "products"):
        keyboard.append([
            button("📁 Категории", "admin:categories"),
            button("🛍 Товары", "admin:products")
        ])

    if has_permission(user_id, "broadcast"):
        keyboard.append([
            button("📢 Рассылка", "admin:broadcast")
        ])

    if has_permission(user_id, "pause"):
        if orders_paused():
            keyboard.append([
                button("▶️ Включить заказы", "admin:resume")
            ])
        else:
            keyboard.append([
                button("⏸ Остановить заказы", "admin:pause")
            ])

    if user_id == ADMIN_ID:
        keyboard.append([
            button("👮 Администраторы", "admin:admins")
        ])

    keyboard.append([
        button("🏠 Главное меню", "menu")
    ])

    send(user_id, "⚙️ <b>Панель администратора</b>", keyboard)


def show_admins(chat_id):
    conn = db()
    admins = conn.execute(
        "SELECT user_id FROM admins ORDER BY user_id"
    ).fetchall()
    conn.close()

    keyboard = [[
        button("➕ Добавить администратора", "admin:addadmin")
    ]]

    for admin in admins:
        uid = admin["user_id"]

        if uid == ADMIN_ID:
            continue

        keyboard.append([
            button(str(uid), f"admin:permissions:{uid}"),
            button("❌ Удалить", f"admin:remove:{uid}")
        ])

    keyboard.append([
        button("⬅️ Назад", "admin:back")
    ])

    send(chat_id, "👮 <b>Администраторы</b>", keyboard)


def show_permissions(chat_id, target):
    conn = db()
    keyboard = []

    for key, title in PERMISSIONS.items():
        row = conn.execute("""
            SELECT enabled FROM permissions
            WHERE user_id=? AND permission=?
        """, (target, key)).fetchone()

        enabled = bool(row and row["enabled"])
        mark = "✅" if enabled else "❌"

        keyboard.append([
            button(
                f"{mark} {title}",
                f"admin:perm:{target}:{key}"
            )
        ])

    conn.close()

    keyboard.append([
        button("⬅️ Назад", "admin:admins")
    ])

    send(
        chat_id,
        f"🔐 <b>Права администратора</b>\nID: <code>{target}</code>",
        keyboard
    )


# ==================================================
# МАГАЗИН
# ==================================================

def main_menu(chat_id):
    keyboard = [
        [button("🛍 Каталог товаров", "catalog")],
        [button("ℹ️ Информация", "info")]
    ]

    send(chat_id, "👋 <b>Добро пожаловать в магазин!</b>", keyboard)


def show_categories(chat_id):
    conn = db()
    categories = conn.execute(
        "SELECT * FROM categories ORDER BY id"
    ).fetchall()
    conn.close()

    keyboard = []

    for category in categories:
        keyboard.append([
            button(
                category["name"],
                f"category:{category['id']}"
            )
        ])

    keyboard.append([
        button("⬅️ Назад", "menu")
    ])

    send(chat_id, "📁 <b>Выберите категорию:</b>", keyboard)


def show_products(chat_id, category_id):
    conn = db()
    products = conn.execute(
        "SELECT * FROM products WHERE category_id=? ORDER BY id",
        (category_id,)
    ).fetchall()
    conn.close()

    keyboard = []

    for product in products:
        keyboard.append([
            button(
                f"{product['name']} — {product['price']} грн",
                f"product:{product['id']}"
            )
        ])

    keyboard.append([
        button("⬅️ Назад", "catalog")
    ])

    send(chat_id, "🛍 <b>Товары:</b>", keyboard)


def show_product(chat_id, product_id):
    conn = db()
    product = conn.execute(
        "SELECT * FROM products WHERE id=?",
        (product_id,)
    ).fetchone()
    conn.close()

    if not product:
        send(chat_id, "Товар не найден.")
        return

    keyboard = [
        [button("🛒 Купить", f"buy:{product_id}")],
        [button("⬅️ Назад", f"category:{product['category_id']}")]
    ]

    send(
        chat_id,
        f"🛍 <b>{product['name']}</b>\n"
        f"💰 Цена: {product['price']} грн",
        keyboard
    )


def orders_paused():
    conn = db()
    row = conn.execute(
        "SELECT value FROM settings WHERE name='orders_paused'"
    ).fetchone()
    conn.close()

    return bool(row and row["value"] == "1")


# ==================================================
# ЗАКАЗЫ
# ==================================================

def create_order(user_id, username, product, amount, price):
    conn = db()

    cur = conn.execute("""
        INSERT INTO orders
        (user_id,username,product,amount,price,status)
        VALUES(?,?,?,?,?,'Новая')
    """, (user_id, username, product, str(amount), price))

    order_id = cur.lastrowid

    conn.commit()
    conn.close()

    return order_id


def send_order_notification(order_id):
    conn = db()
    order = conn.execute(
        "SELECT * FROM orders WHERE id=?",
        (order_id,)
    ).fetchone()
    conn.close()

    if not order:
        return

    username = order["username"] or "не указан"

    text = (
        f"🆕 <b>НОВЫЙ ЗАКАЗ №{order_id}</b>\n\n"
        f"👤 Пользователь: @{username}\n"
        f"🆔 ID: <code>{order['user_id']}</code>\n"
        f"🛍 Товар: {order['product']}\n"
        f"📦 Количество: {order['amount']}\n"
        f"💰 Сумма: {order['price']} грн\n"
        f"📌 Статус: {order['status']}"
    )

    keyboard = [[
        button("📦 Открыть заказ", f"order:{order_id}")
    ]]

    result = send(
        ORDERS_CHAT_ID,
        text,
        keyboard,
        bot=ORDERS_API
    )

    if not result.get("ok"):
        logging.error("Order notification failed: %s", order_id)


def order_created(chat_id, user_id, username, product, amount, price):
    order_id = create_order(
        user_id,
        username,
        product,
        amount,
        price
    )

    send_order_notification(order_id)

    send(
        chat_id,
        f"✅ <b>Заказ №{order_id} создан!</b>\n\n"
        f"🛍 Товар: {product}\n"
        f"📦 Количество: {amount}\n"
        f"💰 Сумма: {price} грн\n"
        f"📌 Статус: Новая\n\n"
        f"Ожидайте дальнейшей информации."
    )


def show_orders(chat_id):
    conn = db()
    orders = conn.execute(
        "SELECT * FROM orders ORDER BY id DESC LIMIT 30"
    ).fetchall()
    conn.close()

    keyboard = []

    for order in orders:
        keyboard.append([
            button(
                f"№{order['id']} | {order['status']}",
                f"order:{order['id']}"
            )
        ])

    keyboard.append([
        button("⬅️ Назад", "admin:back")
    ])

    send(chat_id, "📦 <b>Последние заказы:</b>", keyboard)


def show_order(chat_id, order_id, bot=API):
    conn = db()
    order = conn.execute(
        "SELECT * FROM orders WHERE id=?",
        (order_id,)
    ).fetchone()
    conn.close()

    if not order:
        send(chat_id, "Заказ не найден.", bot=bot)
        return

    text = (
        f"📦 <b>Заказ №{order['id']}</b>\n\n"
        f"👤 Пользователь: @{order['username'] or 'не указан'}\n"
        f"🆔 ID: <code>{order['user_id']}</code>\n"
        f"🛍 Товар: {order['product']}\n"
        f"📦 Количество: {order['amount']}\n"
        f"💰 Сумма: {order['price']} грн\n"
        f"📌 Статус: {order['status']}"
    )

    keyboard = [
        [button("🆕 Новая", f"status:{order_id}:Новая")],
        [button("🔄 В обработке", f"status:{order_id}:В обработке")],
        [button("✅ Выполнена", f"status:{order_id}:Выполнена")],
        [button("❌ Отменена", f"status:{order_id}:Отменена")]
    ]

    send(chat_id, text, keyboard, bot=bot)


def update_order_status(order_id, status):
    allowed = [
        "Новая",
        "В обработке",
        "Выполнена",
        "Отменена"
    ]

    if status not in allowed:
        return False

    conn = db()
    order = conn.execute(
        "SELECT * FROM orders WHERE id=?",
        (order_id,)
    ).fetchone()

    if not order:
        conn.close()
        return False

    conn.execute(
        "UPDATE orders SET status=? WHERE id=?",
        (status, order_id)
    )

    conn.commit()
    conn.close()

    send(
        order["user_id"],
        f"📦 <b>Обновление заказа №{order_id}</b>\n\n"
        f"Новый статус: <b>{status}</b>"
    )

    return True


# ==================================================
# РАССЫЛКА
# ==================================================

def broadcast(chat_id, text):
    conn = db()
    users = conn.execute(
        "SELECT id FROM users"
    ).fetchall()
    conn.close()

    success = 0

    for user in users:
        result = send(user["id"], text)

        if result.get("ok"):
            success += 1

    send(
        chat_id,
        f"✅ Рассылка завершена.\nОтправлено: {success}"
    )


# ==================================================
# ПОЛЬЗОВАТЕЛИ
# ==================================================

def save_user(user_id):
    conn = db()
    conn.execute(
        "INSERT OR IGNORE INTO users(id) VALUES(?)",
        (user_id,)
    )
    conn.commit()
    conn.close()


# ==================================================
# ОБРАБОТКА СООБЩЕНИЙ ОСНОВНОГО БОТА
# ==================================================

def handle_message(message):
    chat_id = message["chat"]["id"]
    user = message.get("from", {})
    user_id = user.get("id")
    username = user.get("username", "")
    text = message.get("text", "").strip()

    if not user_id:
        return

    save_user(user_id)

    if text == "/start":
        states.pop(user_id, None)
        main_menu(chat_id)
        return

    if text == "/admin":
        if is_admin(user_id):
            admin_menu(user_id)
        else:
            send(chat_id, "⛔ У вас нет доступа.")
        return

    state = states.get(user_id)

    if not state:
        return

    action = state.get("action")

    if action == "add_admin":
        if user_id != ADMIN_ID:
            states.pop(user_id, None)
            return

        if not text.isdigit():
            send(chat_id, "Введите числовой Telegram ID.")
            return

        target = int(text)

        if target == ADMIN_ID:
            send(chat_id, "Это главный администратор.")
            states.pop(user_id, None)
            return

        conn = db()
        conn.execute(
            "INSERT OR IGNORE INTO admins(user_id) VALUES(?)",
            (target,)
        )

        for permission in PERMISSIONS:
            conn.execute("""
                INSERT OR IGNORE INTO permissions
                (user_id,permission,enabled) VALUES(?,?,0)
            """, (target, permission))

        conn.commit()
        conn.close()

        states.pop(user_id, None)
        send(chat_id, f"✅ Администратор {target} добавлен.")
        show_admins(chat_id)
        return

    if action == "broadcast":
        if not has_permission(user_id, "broadcast"):
            states.pop(user_id, None)
            return

        states.pop(user_id, None)
        broadcast(chat_id, text)
        return

    if action == "add_category":
        if not has_permission(user_id, "products"):
            states.pop(user_id, None)
            return

        if not text:
            send(chat_id, "Название не может быть пустым.")
            return

        conn = db()

        try:
            conn.execute(
                "INSERT INTO categories(name) VALUES(?)",
                (text,)
            )
            conn.commit()
            send(chat_id, "✅ Категория добавлена.")

        except sqlite3.IntegrityError:
            send(chat_id, "Такая категория уже существует.")

        finally:
            conn.close()

        states.pop(user_id, None)
        admin_menu(user_id)
        return

    if action == "add_product_name":
        if not has_permission(user_id, "products"):
            states.pop(user_id, None)
            return

        if not text:
            send(chat_id, "Введите название товара.")
            return

        states[user_id] = {
            "action": "add_product_price",
            "category_id": state["category_id"],
            "name": text
        }

        send(chat_id, "Введите цену товара:")
        return

    if action == "add_product_price":
        if not has_permission(user_id, "products"):
            states.pop(user_id, None)
            return

        try:
            price = float(text.replace(",", "."))
            if price <= 0:
                raise ValueError()
        except ValueError:
            send(chat_id, "Введите корректную цену.")
            return

        conn = db()
        conn.execute("""
            INSERT INTO products(category_id,name,price)
            VALUES(?,?,?)
        """, (state["category_id"], state["name"], price))
        conn.commit()
        conn.close()

        states.pop(user_id, None)
        send(chat_id, "✅ Товар добавлен.")
        admin_menu(user_id)
        return

    if action == "edit_price":
        if not has_permission(user_id, "products"):
            states.pop(user_id, None)
            return

        try:
            price = float(text.replace(",", "."))
            if price <= 0:
                raise ValueError()
        except ValueError:
            send(chat_id, "Введите корректную цену.")
            return

        conn = db()
        conn.execute(
            "UPDATE products SET price=? WHERE id=?",
            (price, state["product_id"])
        )
        conn.commit()
        conn.close()

        states.pop(user_id, None)
        send(chat_id, "✅ Цена изменена.")
        admin_menu(user_id)
        return

    if action == "currency_amount":
        if orders_paused():
            states.pop(user_id, None)
            send(chat_id, "⏸ Заказы временно остановлены.")
            return

        try:
            amount = int(text)
            if amount <= 0:
                raise ValueError()
        except ValueError:
            send(chat_id, "Введите количество числом.")
            return

        conn = db()
        product = conn.execute(
            "SELECT * FROM products WHERE id=?",
            (state["product_id"],)
        ).fetchone()
        conn.close()

        if not product:
            states.pop(user_id, None)
            send(chat_id, "Товар не найден.")
            return

        total = round(product["price"] * amount, 2)

        states.pop(user_id, None)

        order_created(
            chat_id,
            user_id,
            username,
            product["name"],
            amount,
            total
        )


# ==================================================
# КНОПКИ ОСНОВНОГО БОТА
# ==================================================

def handle_callback(callback):
    data = callback.get("data", "")
    user = callback["from"]
    user_id = user["id"]
    chat_id = callback["message"]["chat"]["id"]

    answer_callback(callback["id"])

    if data == "menu":
        main_menu(chat_id)
        return

    if data == "catalog":
        show_categories(chat_id)
        return

    if data == "info":
        send(
            chat_id,
            "ℹ️ По вопросам заказа ожидайте ответа администратора."
        )
        return

    if data.startswith("category:"):
        show_products(chat_id, int(data.split(":")[1]))
        return

    if data.startswith("product:"):
        show_product(chat_id, int(data.split(":")[1]))
        return

    if data.startswith("buy:"):
        if orders_paused():
            send(chat_id, "⏸ Заказы временно остановлены.")
            return

        product_id = int(data.split(":")[1])

        conn = db()
        product = conn.execute(
            "SELECT * FROM products WHERE id=?",
            (product_id,)
        ).fetchone()

        category = None

        if product:
            category = conn.execute(
                "SELECT name FROM categories WHERE id=?",
                (product["category_id"],)
            ).fetchone()

        conn.close()

        if not product:
            send(chat_id, "Товар не найден.")
            return

        if category and category["name"] == "Игровая валюта":
            states[user_id] = {
                "action": "currency_amount",
                "product_id": product_id
            }

            send(
                chat_id,
                f"Введите количество для товара:\n"
                f"<b>{product['name']}</b>\n\n"
                f"Цена за единицу: {product['price']} грн"
            )
            return

        order_created(
            chat_id,
            user_id,
            user.get("username", ""),
            product["name"],
            "1",
            product["price"]
        )
        return

    if data.startswith("admin:") and not is_admin(user_id):
        send(chat_id, "⛔ Нет доступа.")
        return

    if data == "admin:back":
        admin_menu(user_id)
        return

    if data == "admin:admins":
        if user_id == ADMIN_ID:
            show_admins(chat_id)
        return

    if data == "admin:addadmin":
        if user_id == ADMIN_ID:
            states[user_id] = {"action": "add_admin"}
            send(chat_id, "Введите Telegram ID нового администратора:")
        return

    if data.startswith("admin:remove:"):
        if user_id != ADMIN_ID:
            return

        target = int(data.split(":")[2])

        if target == ADMIN_ID:
            return

        conn = db()
        conn.execute(
            "DELETE FROM admins WHERE user_id=?",
            (target,)
        )
        conn.execute(
            "DELETE FROM permissions WHERE user_id=?",
            (target,)
        )
        conn.commit()
        conn.close()

        send(chat_id, f"✅ Администратор {target} удалён.")
        show_admins(chat_id)
        return

    if data.startswith("admin:permissions:"):
        if user_id != ADMIN_ID:
            return

        target = int(data.split(":")[2])
        show_permissions(chat_id, target)
        return

    if data.startswith("admin:perm:"):
        if user_id != ADMIN_ID:
            return

        parts = data.split(":")
        target = int(parts[2])
        permission = parts[3]

        if permission not in PERMISSIONS:
            return

        conn = db()
        row = conn.execute("""
            SELECT enabled FROM permissions
            WHERE user_id=? AND permission=?
        """, (target, permission)).fetchone()

        new_value = 0 if row and row["enabled"] else 1

        conn.execute("""
            INSERT INTO permissions(user_id,permission,enabled)
            VALUES(?,?,?)
            ON CONFLICT(user_id,permission)
            DO UPDATE SET enabled=excluded.enabled
        """, (target, permission, new_value))

        conn.commit()
        conn.close()

        show_permissions(chat_id, target)
        return

    if data == "admin:orders":
        if has_permission(user_id, "orders"):
            show_orders(chat_id)
        return

    if data.startswith("order:"):
        if has_permission(user_id, "orders"):
            show_order(chat_id, int(data.split(":")[1]))
        return

    if data.startswith("status:"):
        if not has_permission(user_id, "orders"):
            return

        parts = data.split(":", 2)
        order_id = int(parts[1])
        status = parts[2]

        if update_order_status(order_id, status):
            send(chat_id, f"✅ Статус заказа №{order_id} изменён.")
            show_order(chat_id, order_id)
        return

    if data == "admin:categories":
        if not has_permission(user_id, "products"):
            return

        conn = db()
        categories = conn.execute(
            "SELECT * FROM categories ORDER BY id"
        ).fetchall()
        conn.close()

        keyboard = [[
            button("➕ Добавить категорию", "admin:addcategory")
        ]]

        for category in categories:
            keyboard.append([
                button(
                    category["name"],
                    f"admin:catproducts:{category['id']}"
                ),
                button(
                    "❌",
                    f"admin:deletecategory:{category['id']}"
                )
            ])

        keyboard.append([
            button("⬅️ Назад", "admin:back")
        ])

        send(chat_id, "📁 <b>Категории</b>", keyboard)
        return

    if data == "admin:addcategory":
        if not has_permission(user_id, "products"):
            return

        states[user_id] = {"action": "add_category"}
        send(chat_id, "Введите название категории:")
        return

    if data.startswith("admin:deletecategory:"):
        if not has_permission(user_id, "products"):
            return

        category_id = int(data.split(":")[2])

        conn = db()
        conn.execute(
            "DELETE FROM products WHERE category_id=?",
            (category_id,)
        )
        conn.execute(
            "DELETE FROM categories WHERE id=?",
            (category_id,)
        )
        conn.commit()
        conn.close()

        send(chat_id, "✅ Категория и её товары удалены.")
        admin_menu(user_id)
        return

    if data == "admin:products":
        if not has_permission(user_id, "products"):
            return

        conn = db()
        categories = conn.execute(
            "SELECT * FROM categories ORDER BY id"
        ).fetchall()
        conn.close()

        keyboard = []

        for category in categories:
            keyboard.append([
                button(
                    category["name"],
                    f"admin:catproducts:{category['id']}"
                )
            ])

        keyboard.append([
            button("⬅️ Назад", "admin:back")
        ])

        send(chat_id, "Выберите категорию:", keyboard)
        return

    if data.startswith("admin:catproducts:"):
        if not has_permission(user_id, "products"):
            return

        category_id = int(data.split(":")[2])

        conn = db()
        products = conn.execute(
            "SELECT * FROM products WHERE category_id=? ORDER BY id",
            (category_id,)
        ).fetchall()
        conn.close()

        keyboard = [[
            button("➕ Добавить товар", f"admin:addproduct:{category_id}")
        ]]

        for product in products:
            keyboard.append([
                button(
                    f"{product['name']} — {product['price']} грн",
                    f"admin:editproduct:{product['id']}"
                ),
                button(
                    "❌",
                    f"admin:deleteproduct:{product['id']}"
                )
            ])

        keyboard.append([
            button("⬅️ Назад", "admin:products")
        ])

        send(chat_id, "🛍 <b>Товары категории</b>", keyboard)
        return

    if data.startswith("admin:addproduct:"):
        if not has_permission(user_id, "products"):
            return

        category_id = int(data.split(":")[2])

        states[user_id] = {
            "action": "add_product_name",
            "category_id": category_id
        }

        send(chat_id, "Введите название товара:")
        return

    if data.startswith("admin:editproduct:"):
        if not has_permission(user_id, "products"):
            return

        product_id = int(data.split(":")[2])

        conn = db()
        product = conn.execute(
            "SELECT * FROM products WHERE id=?",
            (product_id,)
        ).fetchone()
        conn.close()

        if not product:
            send(chat_id, "Товар не найден.")
            return

        keyboard = [
            [button("✏️ Изменить цену", f"admin:editprice:{product_id}")],
            [button("⬅️ Назад", f"admin:catproducts:{product['category_id']}")]
        ]

        send(
            chat_id,
            f"🛍 <b>{product['name']}</b>\n"
            f"Цена: {product['price']} грн",
            keyboard
        )
        return

    if data.startswith("admin:editprice:"):
        if not has_permission(user_id, "products"):
            return

        product_id = int(data.split(":")[2])

        states[user_id] = {
            "action": "edit_price",
            "product_id": product_id
        }

        send(chat_id, "Введите новую цену:")
        return

    if data.startswith("admin:deleteproduct:"):
        if not has_permission(user_id, "products"):
            return

        product_id = int(data.split(":")[2])

        conn = db()
        conn.execute(
            "DELETE FROM products WHERE id=?",
            (product_id,)
        )
        conn.commit()
        conn.close()

        send(chat_id, "✅ Товар удалён.")
        admin_menu(user_id)
        return

    if data == "admin:broadcast":
        if not has_permission(user_id, "broadcast"):
            return

        states[user_id] = {"action": "broadcast"}
        send(chat_id, "Введите текст рассылки:")
        return

    if data == "admin:pause":
        if not has_permission(user_id, "pause"):
            return

        conn = db()
        conn.execute(
            "UPDATE settings SET value='1' WHERE name='orders_paused'"
        )
        conn.commit()
        conn.close()

        send(chat_id, "⏸ Заказы остановлены.")
        admin_menu(user_id)
        return

    if data == "admin:resume":
        if not has_permission(user_id, "pause"):
            return

        conn = db()
        conn.execute(
            "UPDATE settings SET value='0' WHERE name='orders_paused'"
        )
        conn.commit()
        conn.close()

        send(chat_id, "▶️ Заказы снова включены.")
        admin_menu(user_id)
        return


# ==================================================
# ОБРАБОТКА КНОПОК ВТОРОГО БОТА
# ==================================================

def handle_orders_callback(callback):
    user_id = callback["from"]["id"]
    chat_id = callback["message"]["chat"]["id"]
    data = callback.get("data", "")

    answer_callback(callback["id"], bot=ORDERS_API)

    # Управлять заказами может только главный администратор
    if user_id != ADMIN_ID:
        send(chat_id, "⛔ Нет доступа.", bot=ORDERS_API)
        return

    if data.startswith("order:"):
        order_id = int(data.split(":")[1])
        show_order(chat_id, order_id, bot=ORDERS_API)
        return

    if data.startswith("status:"):
        parts = data.split(":", 2)

        if len(parts) != 3:
            return

        order_id = int(parts[1])
        status = parts[2]

        if update_order_status(order_id, status):
            send(
                chat_id,
                f"✅ Статус заказа №{order_id} изменён.",
                bot=ORDERS_API
            )
            show_order(chat_id, order_id, bot=ORDERS_API)


def handle_orders_message(message):
    chat_id = message["chat"]["id"]
    text = message.get("text", "")

    if text == "/start":
        send(
            chat_id,
            "📦 <b>Бот уведомлений о заказах работает.</b>\n\n"
            "Новые заказы будут приходить сюда.",
            bot=ORDERS_API
        )


# ==================================================
# WEBHOOK ОСНОВНОГО БОТА
# ==================================================

@app.route("/", methods=["GET"])
def index():
    return "Bot is running!", 200


@app.route("/webhook", methods=["POST"])
@app.route("/webhook/<secret_path>", methods=["POST"])
def webhook(secret_path=None):

    if SECRET and secret_path != SECRET:
        logging.warning("Main webhook: invalid URL secret")
        return jsonify({"ok": False}), 403

    if not SECRET and secret_path is not None:
        return jsonify({"ok": False}), 403

    update = request.get_json(silent=True) or {}

    try:
        if "message" in update:
            handle_message(update["message"])

        elif "callback_query" in update:
            handle_callback(update["callback_query"])

    except Exception:
        logging.exception("Main webhook error")

    return jsonify({"ok": True}), 200


# ==================================================
# WEBHOOK ВТОРОГО БОТА
# ==================================================

@app.route("/orders-webhook", methods=["POST"])
@app.route("/orders-webhook/<secret_path>", methods=["POST"])
def orders_webhook(secret_path=None):

    if SECRET and secret_path != SECRET:
        logging.warning("Orders webhook: invalid URL secret")
        return jsonify({"ok": False}), 403

    if not SECRET and secret_path is not None:
        return jsonify({"ok": False}), 403

    update = request.get_json(silent=True) or {}

    try:
        if "message" in update:
            handle_orders_message(update["message"])

        elif "callback_query" in update:
            handle_orders_callback(update["callback_query"])

    except Exception:
        logging.exception("Orders webhook error")

    return jsonify({"ok": True}), 200


# ==================================================
# РЕГИСТРАЦИЯ ОБОИХ WEBHOOK
# ==================================================

def setup_webhooks():
    if not URL:
        logging.error("RAILWAY_PUBLIC_DOMAIN не задан: создайте домен сервиса.")
        return

    if SECRET:
        main_url = URL + "/webhook/" + SECRET
        orders_url = URL + "/orders-webhook/" + SECRET
    else:
        main_url = URL + "/webhook"
        orders_url = URL + "/orders-webhook"

    main_result = tg("setWebhook", {
        "url": main_url,
        "allowed_updates": ["message", "callback_query"]
    }, API)

    logging.info("Main webhook setup: %s", main_result)

    orders_result = tg("setWebhook", {
        "url": orders_url,
        "allowed_updates": ["message", "callback_query"]
    }, ORDERS_API)

    logging.info("Orders webhook setup: %s", orders_result)


# Вызывается и при запуске через Gunicorn
setup_webhooks()


# ==================================================
# ЗАПУСК
# ==================================================

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))

    app.run(
        host="0.0.0.0",
        port=port
    )
