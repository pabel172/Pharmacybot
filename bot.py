import csv
import io
import logging
import os
import re
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from database import Database

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("pharmacy_bot")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS = {
    int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
}
CURRENCY = os.getenv("CURRENCY", "৳")
PAGE_SIZE = 6
DB_PATH = os.getenv("DB_PATH", "data/pharmacy.db")

db = Database(DB_PATH)

# Conversation states
NAME, PHONE, ADDRESS = range(3)
ADMIN_BROADCAST = 10


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def money(value) -> str:
    try:
        return f"{CURRENCY}{Decimal(str(value)):.2f}"
    except Exception:
        return f"{CURRENCY}0.00"


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def medicine_text(m: dict) -> str:
    lines = [
        f"💊 <b>{m['name']}</b>",
        f"🧪 Generic: {m.get('generic') or 'N/A'}",
        f"⚖️ Strength: {m.get('strength') or 'N/A'}",
        f"💠 Dosage: {m.get('dosage') or 'N/A'}",
        f"🏭 Company: {m.get('company') or 'N/A'}",
        f"💰 Price: <b>{money(m['price'])}</b> / {m.get('unit') or 'unit'}",
    ]
    return "\n".join(lines)


def search_keyboard(rows, page=0):
    buttons = []
    for m in rows:
        buttons.append([
            InlineKeyboardButton(
                f"💊 {m['name']} — {money(m['price'])}",
                callback_data=f"med:{m['id']}"
            )
        ])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ Previous", callback_data=f"page:{page-1}"))
    if len(rows) == PAGE_SIZE:
        nav.append(InlineKeyboardButton("Next ➡️", callback_data=f"page:{page+1}"))
    if nav:
        buttons.append(nav)
    buttons.append([InlineKeyboardButton("🛒 Cart", callback_data="cart")])
    return InlineKeyboardMarkup(buttons)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db.upsert_user(user.id, user.full_name, user.username)

    text = (
        "💊 <b>Pharmacy Bot</b>\n\n"
        "Search medicines, add them to your cart and send an order to the pharmacy.\n\n"
        "Use /search followed by a medicine name, generic, company or strength.\n"
        "Example: <code>/search Napa</code>"
    )
    keyboard = [
        [InlineKeyboardButton("🔎 Search Medicine", callback_data="help_search")],
        [InlineKeyboardButton("🛒 My Cart", callback_data="cart")],
        [InlineKeyboardButton("📦 My Orders", callback_data="myorders")],
    ]
    if is_admin(user.id):
        keyboard.append([InlineKeyboardButton("👨‍💼 Admin Panel", callback_data="admin")])
    await update.message.reply_text(
        text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def search_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = " ".join(context.args).strip()
    if not query:
        await update.message.reply_text(
            "🔎 Usage: /search medicine_name\n\nExample: /search Napa"
        )
        return
    await show_search(update, context, query, 0)


async def show_search(update, context, query, page=0):
    context.user_data["last_query"] = query
    offset = page * PAGE_SIZE
    rows = db.search_medicines(query, PAGE_SIZE, offset)
    if not rows:
        text = f"❌ No medicines found for <b>{query}</b>."
        markup = InlineKeyboardMarkup([[InlineKeyboardButton("🛒 Cart", callback_data="cart")]])
    else:
        text = f"🔎 Results for <b>{query}</b>\n\nSelect a medicine:"
        markup = search_keyboard(rows, page)

    if update.callback_query:
        await update.callback_query.edit_message_text(
            text, parse_mode=ParseMode.HTML, reply_markup=markup
        )
    else:
        await update.message.reply_text(
            text, parse_mode=ParseMode.HTML, reply_markup=markup
        )


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    user_id = q.from_user.id

    if data == "help_search":
        await q.message.reply_text(
            "🔎 Search with:\n<code>/search medicine name</code>\n\n"
            "Examples:\n"
            "<code>/search Napa</code>\n"
            "<code>/search Paracetamol</code>\n"
            "<code>/search Beximco</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    if data.startswith("page:"):
        page = int(data.split(":")[1])
        # Recover last query from the user's state.
        query = context.user_data.get("last_query", "")
        if query:
            await show_search(update, context, query, page)
        else:
            await q.message.edit_text("Please search again with /search <medicine>.")
        return

    if data.startswith("med:"):
        med_id = int(data.split(":")[1])
        m = db.get_medicine(med_id)
        if not m:
            await q.message.reply_text("❌ Medicine is no longer available.")
            return
        context.user_data["selected_medicine"] = med_id
        kb = [
            [
                InlineKeyboardButton("➖", callback_data=f"qty:{med_id}:-1"),
                InlineKeyboardButton("1", callback_data=f"qty:{med_id}:0"),
                InlineKeyboardButton("➕", callback_data=f"qty:{med_id}:1"),
            ],
            [InlineKeyboardButton("🛒 Add to Cart", callback_data=f"add:{med_id}:1")],
            [InlineKeyboardButton("🛒 View Cart", callback_data="cart")],
        ]
        await q.message.edit_text(
            medicine_text(m) + "\n\nChoose quantity or add 1 to your cart.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb),
        )
        return

    if data.startswith("qty:"):
        _, med_id_s, delta_s = data.split(":")
        med_id = int(med_id_s)
        m = db.get_medicine(med_id)
        if not m:
            await q.message.edit_text("❌ Medicine is no longer available.")
            return
        current = int(context.user_data.get(f"qty_{med_id}", 1))
        delta = int(delta_s)
        if delta == 0:
            current = 1
        else:
            current = max(1, current + delta)
        context.user_data[f"qty_{med_id}"] = current
        total = Decimal(str(m["price"])) * current
        kb = [
            [
                InlineKeyboardButton("➖", callback_data=f"qty:{med_id}:-1"),
                InlineKeyboardButton(str(current), callback_data=f"qty:{med_id}:0"),
                InlineKeyboardButton("➕", callback_data=f"qty:{med_id}:1"),
            ],
            [InlineKeyboardButton("🛒 Add to Cart", callback_data=f"add:{med_id}:{current}")],
            [InlineKeyboardButton("🛒 View Cart", callback_data="cart")],
        ]
        await q.message.edit_text(
            medicine_text(m) + f"\n\n<b>Quantity:</b> {current}\n<b>Total:</b> {money(total)}",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb),
        )
        return

    if data.startswith("add:"):
        _, med_id_s, qty_s = data.split(":")
        med_id, qty = int(med_id_s), max(1, int(qty_s))
        m = db.get_medicine(med_id)
        if not m:
            await q.message.reply_text("❌ Medicine is no longer available.")
            return
        db.add_to_cart(user_id, med_id, qty)
        await q.answer("Added to cart.", show_alert=False)
        await q.message.edit_reply_markup(
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🛒 View Cart", callback_data="cart")],
                [InlineKeyboardButton("🔎 Search More", callback_data="help_search")],
            ])
        )
        return

    if data == "cart":
        await show_cart(update, context)
        return

    if data.startswith("cartqty:"):
        _, med_id_s, delta_s = data.split(":")
        med_id, delta = int(med_id_s), int(delta_s)
        item = db.get_cart_item(user_id, med_id)
        if item:
            new_qty = max(0, item["quantity"] + delta)
            if new_qty == 0:
                db.remove_cart_item(user_id, med_id)
            else:
                db.update_cart_quantity(user_id, med_id, new_qty)
        await show_cart(update, context)
        return

    if data == "checkout":
        if not db.get_cart(user_id):
            await q.answer("Your cart is empty.", show_alert=True)
            return
        context.user_data["checkout"] = True
        await q.message.reply_text(
            "🧾 <b>Checkout</b>\n\nPlease send your full name:",
            parse_mode=ParseMode.HTML,
        )
        # The conversation handler is not entered from callback, so use a flag.
        return

    if data == "myorders":
        await show_my_orders(update, context)
        return

    if data == "admin":
        if not is_admin(user_id):
            return
        await show_admin(update, context)
        return

    if data.startswith("orderstatus:"):
        if not is_admin(user_id):
            return
        _, order_id_s, status = data.split(":", 2)
        db.update_order_status(int(order_id_s), status)
        order = db.get_order(int(order_id_s))
        await q.message.edit_text(
            admin_order_text(order),
            parse_mode=ParseMode.HTML,
            reply_markup=admin_order_keyboard(order["id"], status),
        )
        await notify_order_status(context, order, status)
        return


async def show_cart(update, context):
    user_id = update.effective_user.id
    items = db.get_cart(user_id)
    if not items:
        text = "🛒 <b>Your cart is empty.</b>"
        markup = InlineKeyboardMarkup([[InlineKeyboardButton("🔎 Search", callback_data="help_search")]])
    else:
        total = Decimal("0")
        lines = ["🛒 <b>Your Cart</b>\n"]
        buttons = []
        for item in items:
            line_total = Decimal(str(item["price"])) * item["quantity"]
            total += line_total
            lines.append(
                f"💊 <b>{item['name']}</b>\n"
                f"   {item['quantity']} × {money(item['price'])} = <b>{money(line_total)}</b>"
            )
            buttons.append([
                InlineKeyboardButton("➖", callback_data=f"cartqty:{item['medicine_id']}:-1"),
                InlineKeyboardButton(f"{item['quantity']} × {item['name'][:18]}", callback_data=f"med:{item['medicine_id']}"),
                InlineKeyboardButton("➕", callback_data=f"cartqty:{item['medicine_id']}:1"),
            ])
        lines.append(f"\n<b>Total: {money(total)}</b>")
        buttons.append([InlineKeyboardButton("✅ Checkout", callback_data="checkout")])
        markup = InlineKeyboardMarkup(buttons)
        text = "\n".join(lines)

    if update.callback_query:
        await update.callback_query.message.edit_text(
            text, parse_mode=ParseMode.HTML, reply_markup=markup
        )
    else:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def checkout_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("checkout"):
        return False
    state = context.user_data.get("checkout_state", "name")
    text = update.message.text.strip()
    if not text:
        return True

    if state == "name":
        context.user_data["order_name"] = text[:100]
        context.user_data["checkout_state"] = "phone"
        await update.message.reply_text("📱 Send your phone number:")
        return True

    if state == "phone":
        context.user_data["order_phone"] = text[:50]
        context.user_data["checkout_state"] = "address"
        await update.message.reply_text("📍 Send your delivery address:")
        return True

    if state == "address":
        context.user_data["order_address"] = text[:500]
        await create_order(update, context)
        context.user_data.pop("checkout", None)
        context.user_data.pop("checkout_state", None)
        return True
    return False


async def create_order(update, context):
    user_id = update.effective_user.id
    items = db.get_cart(user_id)
    if not items:
        await update.message.reply_text("Your cart is empty.")
        return

    total = sum(Decimal(str(i["price"])) * i["quantity"] for i in items)
    order_id = db.create_order(
        user_id=user_id,
        customer_name=context.user_data.get("order_name", ""),
        phone=context.user_data.get("order_phone", ""),
        address=context.user_data.get("order_address", ""),
        items=items,
        total=total,
    )
    db.clear_cart(user_id)

    await update.message.reply_text(
        f"✅ <b>Order #{order_id} received!</b>\n\n"
        f"Total: <b>{money(total)}</b>\n"
        "The pharmacy will review your order and contact you.",
        parse_mode=ParseMode.HTML,
    )

    order = db.get_order(order_id)
    for admin_id in ADMIN_IDS:
        try:
            await context.bot.send_message(
                admin_id,
                admin_order_text(order),
                parse_mode=ParseMode.HTML,
                reply_markup=admin_order_keyboard(order_id, "pending"),
            )
        except Exception:
            logger.exception("Could not notify admin %s", admin_id)


async def show_my_orders(update, context):
    orders = db.get_user_orders(update.effective_user.id, 10)
    if not orders:
        text = "📦 You have no orders yet."
    else:
        lines = ["📦 <b>Your Recent Orders</b>\n"]
        for o in orders:
            lines.append(
                f"#{o['id']} — {o['status'].upper()} — {money(o['total'])}\n"
                f"🕐 {o['created_at']}"
            )
        text = "\n\n".join(lines)
    if update.callback_query:
        await update.callback_query.message.reply_text(text, parse_mode=ParseMode.HTML)
    else:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML)


def admin_order_text(order):
    item_lines = []
    for item in order["items"]:
        item_lines.append(
            f"• {item['name']} — {item['quantity']} × {money(item['price'])} = "
            f"<b>{money(Decimal(str(item['price'])) * item['quantity'])}</b>"
        )
    return (
        f"📦 <b>Order #{order['id']}</b>\n"
        f"Status: <b>{order['status'].upper()}</b>\n\n"
        f"👤 {order['customer_name']}\n"
        f"📱 {order['phone']}\n"
        f"📍 {order['address']}\n"
        f"🕐 {order['created_at']}\n\n"
        + "\n".join(item_lines)
        + f"\n\n💰 <b>Total: {money(order['total'])}</b>\n"
        f"👤 Telegram ID: <code>{order['user_id']}</code>"
    )


def admin_order_keyboard(order_id, status):
    statuses = ["confirmed", "processing", "delivered", "cancelled"]
    buttons = [
        [InlineKeyboardButton(s.title(), callback_data=f"orderstatus:{order_id}:{s}")]
        for s in statuses if s != status
    ]
    return InlineKeyboardMarkup(buttons)


async def show_admin(update, context):
    text = (
        "👨‍💼 <b>Admin Panel</b>\n\n"
        "Use these commands:\n"
        "/uploadcsv — upload medicine CSV\n"
        "/orders — recent orders\n"
        "/stats — statistics\n"
        "/broadcast — broadcast a message\n\n"
        "CSV upload is validated before the catalog is replaced."
    )
    if update.callback_query:
        await update.callback_query.message.reply_text(text, parse_mode=ParseMode.HTML)
    else:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML)


async def admin_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Admin only.")
        return
    await show_admin(update, context)


async def uploadcsv_command(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Admin only.")
        return
    context.user_data["awaiting_csv"] = True
    await update.message.reply_text(
        "📄 Send the CSV file now.\n\n"
        "Required columns:\n"
        "<code>name,generic,strength,dosage,company,price,unit</code>\n\n"
        "The current catalog will only be replaced if the new CSV passes validation.",
        parse_mode=ParseMode.HTML,
    )


async def csv_document_handler(update, context):
    if not is_admin(update.effective_user.id) or not context.user_data.get("awaiting_csv"):
        return
    document = update.message.document
    if not document.file_name.lower().endswith(".csv"):
        await update.message.reply_text("❌ Please send a .csv file.")
        return

    file = await document.get_file()
    data = await file.download_as_bytearray()
    try:
        text = bytes(data).decode("utf-8-sig")
    except UnicodeDecodeError:
        await update.message.reply_text("❌ CSV must be UTF-8 encoded.")
        return

    try:
        reader = csv.DictReader(io.StringIO(text))
        required = {"name", "generic", "strength", "dosage", "company", "price", "unit"}
        headers = {h.strip().lower() for h in (reader.fieldnames or [])}
        missing = required - headers
        if missing:
            raise ValueError("Missing columns: " + ", ".join(sorted(missing)))

        rows = []
        for line_no, raw in enumerate(reader, start=2):
            row = {str(k).strip().lower(): (v or "").strip() for k, v in raw.items()}
            if not row.get("name"):
                raise ValueError(f"Line {line_no}: name is required.")
            try:
                price = Decimal(row["price"])
                if price < 0:
                    raise ValueError
            except Exception:
                raise ValueError(f"Line {line_no}: invalid price.")
            rows.append({
                "name": row["name"][:200],
                "generic": row["generic"][:200],
                "strength": row["strength"][:100],
                "dosage": row["dosage"][:100],
                "company": row["company"][:200],
                "price": str(price),
                "unit": row["unit"][:50] or "unit",
            })

        if not rows:
            raise ValueError("CSV contains no medicine rows.")
        if len(rows) > 100000:
            raise ValueError("CSV is too large. Maximum 100,000 rows.")

        count = db.replace_medicines(rows)
        context.user_data["awaiting_csv"] = False
        await update.message.reply_text(
            f"✅ Catalog updated successfully.\nLoaded <b>{count}</b> medicines.",
            parse_mode=ParseMode.HTML,
        )
    except Exception as exc:
        logger.exception("CSV import failed")
        await update.message.reply_text(f"❌ CSV rejected: {exc}")


async def orders_command(update, context):
    if not is_admin(update.effective_user.id):
        return
    orders = db.get_recent_orders(20)
    if not orders:
        await update.message.reply_text("No orders yet.")
        return
    for order in orders:
        await update.message.reply_text(
            admin_order_text(order),
            parse_mode=ParseMode.HTML,
            reply_markup=admin_order_keyboard(order["id"], order["status"]),
        )


async def stats_command(update, context):
    if not is_admin(update.effective_user.id):
        return
    s = db.stats()
    await update.message.reply_text(
        "📊 <b>Pharmacy Statistics</b>\n\n"
        f"💊 Medicines: {s['medicines']}\n"
        f"👥 Users: {s['users']}\n"
        f"📦 Orders: {s['orders']}\n"
        f"🆕 Pending: {s['pending']}\n"
        f"💰 Order value: {money(s['order_value'])}",
        parse_mode=ParseMode.HTML,
    )


async def broadcast_command(update, context):
    if not is_admin(update.effective_user.id):
        return
    context.user_data["broadcast_mode"] = True
    await update.message.reply_text(
        "📢 Send the message you want to broadcast.\n"
        "Send /cancel to abort."
    )


async def broadcast_handler(update, context):
    if not is_admin(update.effective_user.id) or not context.user_data.get("broadcast_mode"):
        return
    if update.message.text == "/cancel":
        context.user_data["broadcast_mode"] = False
        await update.message.reply_text("Cancelled.")
        return

    context.user_data["broadcast_mode"] = False
    users = db.get_all_user_ids()
    sent = failed = 0
    for uid in users:
        try:
            await context.bot.copy_message(
                chat_id=uid,
                from_chat_id=update.effective_chat.id,
                message_id=update.message.message_id,
            )
            sent += 1
        except Exception:
            failed += 1
    await update.message.reply_text(f"📢 Broadcast complete.\nSent: {sent}\nFailed: {failed}")


async def notify_order_status(context, order, status):
    try:
        await context.bot.send_message(
            order["user_id"],
            f"📦 <b>Order #{order['id']}</b>\n\n"
            f"Your order status is now: <b>{status.upper()}</b>",
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        logger.exception("Could not notify customer")


async def text_router(update, context):
    # Checkout input takes priority.
    if context.user_data.get("checkout"):
        handled = await checkout_message(update, context)
        if handled:
            return
    if context.user_data.get("broadcast_mode") and is_admin(update.effective_user.id):
        await broadcast_handler(update, context)
        return
    await update.message.reply_text(
        "Use /search <medicine> to search the catalog.\n"
        "Example: /search Napa"
    )


def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not set.")
    if not ADMIN_IDS:
        raise RuntimeError("ADMIN_IDS is not set.")

    db.init()

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("search", search_command))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("uploadcsv", uploadcsv_command))
    app.add_handler(CommandHandler("orders", orders_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("broadcast", broadcast_command))

    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.Document.ALL, csv_document_handler))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, text_router))

    logger.info("Bot starting...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
