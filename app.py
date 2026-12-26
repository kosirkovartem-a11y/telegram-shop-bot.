
import os
import re
import sqlite3
import logging
import time
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

TOKEN = os.environ["BOT_TOKEN"]
ORDERS_TOKEN = os.environ["ORDERS_BOT_TOKEN"]

ADMIN_ID = 8901528133
ORDERS_CHAT_ID = 8901528133
ADMIN = "rylesi"

API = f"https://api.telegram.org/bot{TOKEN}"
ORDERS_API = f"https://api.telegram.org/bot{ORDERS_TOKEN}"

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

        con.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                chat_id INTEGER PRIMARY KEY,
                first_name TEXT DEFAULT '',
                username TEXT DEFAULT ''
            )
        """)

        columns = [
            row["name"]
            for row in con.execute(
                "PRAGMA table_info(products)"
            ).fetchall()
        ]

        if "kind" not in columns:
            con.execute("""
                ALTER TABLE products
                ADD COLUMN kind TEXT NOT NULL DEFAULT 'normal'
            """)

        # Старые названия категорий
        migrations = [
            ("Ігрова валюта", "Игровая валюта"),
            ("Telegram Stars", "Звёзды Telegram")
        ]

        for old_name, new_name in migrations:
            old_category = con.execute(
                "SELECT id FROM categories WHERE name = ?",
                (old_name,)
            ).fetchone()

            new_category = con.execute(
                "SELECT id FROM categories WHERE name = ?",
                (new_name,)
            ).fetchone()

            if old_category and not new_category:
                con.execute(
                    "UPDATE categories SET name = ? WHERE id = ?",
                    (new_name, old_category["id"])
                )

        # Заказы включены по умолчанию
        con.execute("""
            INSERT OR IGNORE INTO app_settings(key, value)
            VALUES ('orders_enabled', '1')
        """)

        initialized = con.execute(
            "SELECT value FROM app_settings WHERE key = 'defaults_created'"
        ).fetchone()

        if not initialized:
            defaults = ["Игровая валюта", "Звёзды Telegram"]

            for name in defaults:
                con.execute(
                    "INSERT OR IGNORE INTO categories(name) VALUES (?)",
                    (name,)
                )

            currency_cat = con.execute(
                "SELECT id FROM categories WHERE name = ?",
                ("Игровая валюта",)
            ).fetchone()["id"]

            stars_cat = con.execute(
                "SELECT id FROM categories WHERE name = ?",
                ("Звёзды Telegram",)
            ).fetchone()["id"]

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
                        "Цена указана за 1 миллион.",
                        price
                    ))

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

            con.execute("""
                INSERT INTO app_settings(key, value)
                VALUES ('defaults_created', '1')
            """)


init_db()


# =============== SETTINGS ===============

def get_setting(key, default=""):
    with db() as con:
        row = con.execute(
            "SELECT value FROM app_settings WHERE key = ?",
            (key,)
        ).fetchone()

    return row["value"] if row else default


def set_setting(key, value):
    with db() as con:
        con.execute("""
            INSERT INTO app_settings(key, value)
            VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, (key, str(value)))


def orders_enabled():
    return get_setting("orders_enabled", "1") == "1"


def save_user(chat, user):
    if not chat or chat.get("type") != "private":
        return

    with db() as con:
        con.execute("""
            INSERT INTO users(chat_id, first_name, username)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                first_name = excluded.first_name,
                username = excluded.username
        """, (
            chat["id"],
            user.get("first_name", ""),
            user.get("username", "")
        ))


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
    data = {
        "chat_id": chat,
        "text": text
    }

    if markup:
        data["reply_markup"] = markup

    return tg("sendMessage", data)


def send_order_message(text):
    response = requests.post(
        ORDERS_API + "/sendMessage",
        json={
            "chat_id": ORDERS_CHAT_ID,
            "text": text
        },
        timeout=20
    )

    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(result.get("description"))

    return result.get("result")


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
        else "не указан"
    )

    message_text = (
        "🛒 НОВЫЙ ЗАКАЗ\n\n"
        + order
        + f"\n\nПокупатель: {user.get('first_name', '')}"
        + f"\nUsername: {username}"
        + f"\nID: {user.get('id')}"
    )

    send_order_message(message_text)


# =============== ANNOUNCEMENTS ===============

def broadcast_message(text):
    with db() as con:
        users = con.execute(
            "SELECT chat_id FROM users"
        ).fetchall()

    sent = 0
    failed = 0

    for row in users:
        try:
            send(row["chat_id"], text)
            sent += 1
        except Exception:
            failed += 1
            logging.exception(
                "Ошибка рассылки пользователю %s",
                row["chat_id"]
            )

        # Небольшая пауза между сообщениями
        time.sleep(0.05)

    return sent, failed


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
        "text": "🛟 Поддержка",
        "callback_data": "support"
    }])

    send(
        chat,
        "Добро пожаловать в магазин!\n\nВыберите категорию:",
        inline(rows)
    )


def admin_menu(chat):
    if orders_enabled():
        order_button = {
            "text": "⏸ Приостановить заказы",
            "callback_data": "a:toggle_orders"
        }
        status = "🟢 Заказы включены"
    else:
        order_button = {
            "text": "▶️ Возобновить заказы",
            "callback_data": "a:toggle_orders"
        }
        status = "🔴 Заказы приостановлены"

    send(
        chat,
        "⚙️ АДМИН-ПАНЕЛЬ\n\n"
        + status
        + "\n\nВыберите действие:",
        inline([
            [order_button],
            [{"text": "📢 Создать объявление", "callback_data": "a:announce"}],
            [{"text": "➕ Создать категорию", "callback_data": "a:addcat"}],
            [{"text": "🗑 Удалить категорию", "callback_data": "a:deletecat"}],
            [{"text": "➕ Добавить товар", "callback_data": "a:addproduct"}],
            [{"text": "📦 Все товары", "callback_data": "a:list"}],
            [{"text": "✏️ Изменить цену товара", "callback_data": "a:edit"}],
            [{"text": "🗑 Удалить товар", "callback_data": "a:delete"}],
            [{"text": "🏠 Главное меню", "callback_data": "home"}]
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
        send(chat, "Категория не найдена.")
        return

    if not products:
        send(chat, "В этой категории пока нет товаров.")
        return

    rows = []

    for p in products:
        rows.append([{
            "text": f"{p['name']} — {p['price']:g} грн",
            "callback_data": f"p:{p['id']}"
        }])

    rows.append([{
        "text": "⬅️ Назад к категориям",
        "callback_data": "home"
    }])

    send(
        chat,
        f"Категория: {category['name']}",
        inline(rows)
    )


def admin_products(chat, action):
    with db() as con:
        products = con.execute("""
            SELECT p.*, c.name AS category
            FROM products p
            LEFT JOIN categories c ON c.id = p.category_id
            ORDER BY c.id, p.id
        """).fetchall()

    if not products:
        send(chat, "Товаров пока нет.")
        return

    rows = []

    for p in products:
        name = f"{p['name']} — {p['price']:g} грн"

        rows.append([{
            "text": name[:60],
            "callback_data": f"{action}:{p['id']}"
        }])

    rows.append([{
        "text": "⬅️ Назад",
        "callback_data": "a:menu"
    }])

    send(chat, "Выберите товар:", inline(rows))


def admin_categories(chat):
    with db() as con:
        categories = con.execute(
            "SELECT * FROM categories ORDER BY id"
        ).fetchall()

    if not categories:
        send(chat, "Категорий пока нет.")
        return

    rows = []

    for category in categories:
        rows.append([{
            "text": "🗑 " + category["name"],
            "callback_data": f"catdel:{category['id']}"
        }])

    rows.append([{
        "text": "⬅️ Назад",
        "callback_data": "a:menu"
    }])

    send(
        chat,
        "Выберите категорию, которую хотите удалить:",
        inline(rows)
    )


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

    save_user(m.get("chat", {}), user)

    if text in ("/start", "🏠 Главное меню"):
        states.pop(chat, None)
        main_menu(chat)
        return

    if text == "/admin":
        if not is_admin(user):
            send(chat, "⛔ Доступ запрещён.")
            return

        states.pop(chat, None)
        admin_menu(chat)
        return

    state = states.get(chat)

    # Создание объявления
    if state and state.get("step") == "announcement_text":
        if not is_admin(user):
            states.pop(chat, None)
            send(chat, "⛔ Доступ запрещён.")
            return

        if not text or len(text) > 4000:
            send(chat, "Объявление должно содержать от 1 до 4000 символов.")
            return

        state["announcement"] = text
        state["step"] = "announcement_confirm"

        send(
            chat,
            "📢 ПРЕДПРОСМОТР ОБЪЯВЛЕНИЯ\n\n"
            + text
            + "\n\nОтправить это сообщение всем пользователям?",
            inline([
                [{
                    "text": "✅ Отправить всем",
                    "callback_data": "announce:confirm"
                }],
                [{
                    "text": "❌ Отмена",
                    "callback_data": "announce:cancel"
                }]
            ])
        )
        return

    # Создание категории
    if state and state.get("step") == "category_name":
        if not is_admin(user):
            states.pop(chat, None)
            send(chat, "⛔ Доступ запрещён.")
            return

        if len(text) < 2 or len(text) > 40:
            send(chat, "Название должно содержать от 2 до 40 символов.")
            return

        try:
            with db() as con:
                con.execute(
                    "INSERT INTO categories(name) VALUES (?)",
                    (text,)
                )

            states.pop(chat, None)
            send(chat, "✅ Категория создана!")
            admin_menu(chat)

        except sqlite3.IntegrityError:
            send(chat, "Такая категория уже существует.")

        return

    # Добавление названия товара
    if state and state.get("step") == "product_name":
        if not is_admin(user):
            states.pop(chat, None)
            send(chat, "⛔ Доступ запрещён.")
            return

        if len(text) < 2 or len(text) > 60:
            send(chat, "Название должно содержать от 2 до 60 символов.")
            return

        state["name"] = text
        state["description"] = ""
        state["step"] = "product_price"

        send(chat, "Введите цену товара в гривнах:")
        return

    # Добавление цены
    if state and state.get("step") == "product_price":
        if not is_admin(user):
            states.pop(chat, None)
            send(chat, "⛔ Доступ запрещён.")
            return

        try:
            price = float(text.replace(",", "."))

            if not 0 < price <= 1000000:
                raise ValueError

        except ValueError:
            send(chat, "Введите правильную цену, например 100 или 49.50.")
            return

        state["price"] = price

        with db() as con:
            categories = con.execute(
                "SELECT * FROM categories ORDER BY id"
            ).fetchall()

        if not categories:
            states.pop(chat, None)
            send(chat, "Сначала создайте категорию.")
            return

        state["step"] = "product_category"

        rows = []

        for cat in categories:
            rows.append([{
                "text": cat["name"],
                "callback_data": f"savecat:{cat['id']}"
            }])

        send(
            chat,
            "В какую категорию добавить товар?",
            inline(rows)
        )
        return

    # Изменение цены
    if state and state.get("step") == "edit_price":
        if not is_admin(user):
            states.pop(chat, None)
            send(chat, "⛔ Доступ запрещён.")
            return

        try:
            price = float(text.replace(",", "."))

            if not 0 < price <= 1000000:
                raise ValueError

        except ValueError:
            send(chat, "Введите правильную цену.")
            return

        with db() as con:
            con.execute(
                "UPDATE products SET price = ? WHERE id = ?",
                (price, state["product_id"])
            )

        states.pop(chat, None)
        send(chat, "✅ Цена успешно изменена!")
        admin_menu(chat)
        return

    # Изменение названия
    if state and state.get("step") == "edit_name":
        if not is_admin(user):
            states.pop(chat, None)
            send(chat, "⛔ Доступ запрещён.")
            return

        if len(text) < 2 or len(text) > 60:
            send(chat, "Название должно содержать от 2 до 60 символов.")
            return

        with db() as con:
            con.execute(
                "UPDATE products SET name = ? WHERE id = ?",
                (text, state["product_id"])
            )

        states.pop(chat, None)
        send(chat, "✅ Название изменено!")
        admin_menu(chat)
        return

    # Количество игровой валюты
    if state and state.get("step") == "currency_amount":
        if not orders_enabled():
            states.pop(chat, None)
            send(
                chat,
                "⏸ Заказы временно приостановлены.\n"
                "Попробуйте оформить заказ позже."
            )
            return

        value = text.replace(",", ".")

        if not re.fullmatch(r"\d{1,6}(\.\d{1,3})?", value):
            send(
                chat,
                "Введите количество миллионов, например 2 или 2.5."
            )
            return

        amount = float(value)

        if not 0 < amount <= 100000:
            send(chat, "Некорректное количество.")
            return

        total = round(amount * state["price"], 2)

        try:
            notify_admin(
                f"🎮 Игровая валюта\n"
                f"Товар: {state['name']}\n"
                f"Количество: {amount:g} млн\n"
                f"Цена за 1 млн: {state['price']:g} грн\n"
                f"Сумма: {total:g} грн",
                user
            )

        except Exception:
            logging.exception("Не удалось отправить заказ")
            send(chat, "Не удалось отправить заявку. Попробуйте позже.")
            return

        states.pop(chat, None)
        send(chat, "✅ Заявка отправлена администратору!")
        return

    send(chat, "Используйте меню или введите /start.")


# =============== CALLBACKS ===============

def callback(c):
    data = c.get("data", "")
    chat = c["message"]["chat"]["id"]
    user = c.get("from", {})

    save_user(c["message"].get("chat", {}), user)
    answer_callback(c["id"])

    # Проверка административных действий
    admin_prefixes = (
        "a:",
        "announce:",
        "savecat:",
        "del:",
        "confirmdel:",
        "edit:",
        "catdel:",
        "confirmcatdel:"
    )

    if data.startswith(admin_prefixes):
        if not is_admin(user):
            send(chat, "⛔ Доступ запрещён.")
            return

    if data == "home":
        states.pop(chat, None)
        main_menu(chat)
        return

    if data == "support":
        send(
            chat,
            f"🛟 Поддержка\n\nСвяжитесь с администратором: https://t.me/{ADMIN}"
        )
        return

    if data == "a:menu":
        admin_menu(chat)
        return

    # Приостановка и возобновление заказов
    if data == "a:toggle_orders":
        if orders_enabled():
            set_setting("orders_enabled", "0")
            send(chat, "⏸ Заказы приостановлены.")
        else:
            set_setting("orders_enabled", "1")
            send(chat, "▶️ Заказы снова включены!")

        admin_menu(chat)
        return

    # Создание объявления
    if data == "a:announce":
        states[chat] = {"step": "announcement_text"}
        send(
            chat,
            "📢 СОЗДАНИЕ ОБЪЯВЛЕНИЯ\n\n"
            "Напишите текст объявления, которое нужно отправить всем пользователям:"
        )
        return

    # Подтверждение рассылки
    if data == "announce:confirm":
        state = states.get(chat)

        if not state or state.get("step") != "announcement_confirm":
            send(chat, "Объявление не найдено. Создайте его заново.")
            return

        announcement = state.get("announcement", "")
        states.pop(chat, None)

        if not announcement:
            send(chat, "Текст объявления пуст.")
            admin_menu(chat)
            return

        send(chat, "📤 Начинаю рассылку. Это может занять некоторое время.")

        try:
            sent, failed = broadcast_message(
                "📢 ОБЪЯВЛЕНИЕ\n\n" + announcement
            )

            send(
                chat,
                "✅ РАССЫЛКА ЗАВЕРШЕНА\n\n"
                f"Успешно отправлено: {sent}\n"
                f"Не удалось отправить: {failed}"
            )

        except Exception:
            logging.exception("Ошибка рассылки")
            send(chat, "❌ Ошибка при выполнении рассылки.")

        admin_menu(chat)
        return

    # Отмена объявления
    if data == "announce:cancel":
        states.pop(chat, None)
        send(chat, "❌ Создание объявления отменено.")
        admin_menu(chat)
        return

    # Создание категории
    if data == "a:addcat":
        states[chat] = {"step": "category_name"}
        send(chat, "Введите название новой категории:")
        return

    # Удаление категории: список
    if data == "a:deletecat":
        admin_categories(chat)
        return

    # Удаление категории: подтверждение
    if data.startswith("catdel:"):
        category_id = int(data.split(":")[1])

        with db() as con:
            category = con.execute(
                "SELECT * FROM categories WHERE id = ?",
                (category_id,)
            ).fetchone()

        if not category:
            send(chat, "Категория не найдена.")
            return

        send(
            chat,
            f"Вы действительно хотите удалить категорию «{category['name']}» вместе со всеми её товарами?",
            inline([
                [{
                    "text": "✅ Да, удалить",
                    "callback_data": f"confirmcatdel:{category_id}"
                }],
                [{
                    "text": "❌ Отмена",
                    "callback_data": "a:deletecat"
                }]
            ])
        )
        return

    # Удаление категории: выполнение
    if data.startswith("confirmcatdel:"):
        category_id = int(data.split(":")[1])

        with db() as con:
            category = con.execute(
                "SELECT * FROM categories WHERE id = ?",
                (category_id,)
            ).fetchone()

            if not category:
                send(chat, "Категория уже удалена.")
                return

            con.execute(
                "DELETE FROM products WHERE category_id = ?",
                (category_id,)
            )

            con.execute(
                "DELETE FROM categories WHERE id = ?",
                (category_id,)
            )

        states.pop(chat, None)
        send(chat, "✅ Категория и все её товары удалены.")
        admin_menu(chat)
        return

    # Добавление товара
    if data == "a:addproduct":
        states[chat] = {"step": "product_name"}
        send(chat, "Введите название товара:")
        return

    # Список товаров
    if data == "a:list":
        with db() as con:
            products = con.execute("""
                SELECT p.*, c.name AS category
                FROM products p
                LEFT JOIN categories c ON c.id = p.category_id
                ORDER BY c.id, p.id
            """).fetchall()

        if not products:
            send(chat, "Список товаров пуст.")
            return

        result = "📦 ВСЕ ТОВАРЫ\n\n"

        for p in products:
            result += (
                f"ID: {p['id']}\n"
                f"Категория: {p['category'] or 'Без категории'}\n"
                f"Название: {p['name']}\n"
                f"Цена: {p['price']:g} грн\n"
                f"Тип: {p['kind']}\n\n"
            )

        send(chat, result[:4000])
        return

    # Изменение цены товара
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
            send(chat, "Товар не найден.")
            return

        states[chat] = {
            "step": "edit_price",
            "product_id": product_id
        }

        send(
            chat,
            f"Товар: {p['name']}\n"
            f"Текущая цена: {p['price']:g} грн\n\n"
            "Введите новую цену:"
        )
        return

    # Удаление товара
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
            send(chat, "Товар уже не существует.")
            return

        send(
            chat,
            f"Вы действительно хотите удалить товар «{p['name']}»?",
            inline([
                [{
                    "text": "✅ Да, удалить",
                    "callback_data": f"confirmdel:{product_id}"
                }],
                [{
                    "text": "❌ Отмена",
                    "callback_data": "a:menu"
                }]
            ])
        )
        return

    # Подтверждение удаления товара
    if data.startswith("confirmdel:"):
        product_id = int(data.split(":")[1])

        with db() as con:
            result = con.execute(
                "DELETE FROM products WHERE id = ?",
                (product_id,)
            )

        if result.rowcount:
            send(chat, "✅ Товар удалён.")
        else:
            send(chat, "Товар не найден.")

        admin_menu(chat)
        return

    # Сохранение товара в категорию
    if data.startswith("savecat:"):
        state = states.get(chat)

        if not state or state.get("step") != "product_category":
            send(chat, "Добавление товара устарело. Начните заново.")
            return

        category_id = int(data.split(":")[1])

        with db() as con:
            category = con.execute(
                "SELECT id FROM categories WHERE id = ?",
                (category_id,)
            ).fetchone()

            if not category:
                send(chat, "Категория не найдена.")
                return

            con.execute("""
                INSERT INTO products
                (category_id, name, description, price, kind)
                VALUES (?, ?, '', ?, 'normal')
            """, (
                category_id,
                state["name"],
                state["price"]
            ))

        states.pop(chat, None)
        send(chat, "✅ Товар добавлен в категорию!")
        admin_menu(chat)
        return

    # Открытие категории
    if data.startswith("cat:"):
        category_id = int(data.split(":")[1])
        product_list(chat, category_id)
        return

    # Открытие товара
    if data.startswith("p:"):
        product_id = int(data.split(":")[1])

        with db() as con:
            p = con.execute(
                "SELECT * FROM products WHERE id = ?",
                (product_id,)
            ).fetchone()

        if not p:
            send(chat, "Товар не найден.")
            return

        description = (p["description"] or "").strip()

        product_text = f"🛍 {p['name']}\n\n"

        if description:
            product_text += description + "\n\n"

        product_text += f"💰 Цена: {p['price']:g} грн"

        send(
            chat,
            product_text,
            inline([[
                {
                    "text": "🛒 Заказать",
                    "callback_data": f"order:{product_id}"
                }
            ]])
        )
        return

    # Оформление заказа
    if data.startswith("order:"):
        if not orders_enabled():
            states.pop(chat, None)
            send(
                chat,
                "⏸ Заказы временно приостановлены.\n"
                "Попробуйте оформить заказ позже."
            )
            return

        product_id = int(data.split(":")[1])

        with db() as con:
            p = con.execute(
                "SELECT * FROM products WHERE id = ?",
                (product_id,)
            ).fetchone()

        if not p:
            send(chat, "Товар не найден.")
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
                f"Цена за 1 млн: {p['price']:g} грн.\n\n"
                "Введите количество миллионов:"
            )
            return

        try:
            notify_admin(
                f"Товар: {p['name']}\n"
                f"Цена: {p['price']:g} грн",
                user
            )

        except Exception:
            logging.exception("Не удалось отправить заказ")
            send(chat, "Не удалось отправить заявку. Попробуйте позже.")
            return

        send(chat, "✅ Заявка отправлена администратору!")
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
