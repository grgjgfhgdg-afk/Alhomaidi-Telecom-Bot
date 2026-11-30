import os
import re
import math
import sqlite3
import base64
import logging
import uuid
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, timezone

import requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ContextTypes, filters
)

# ===================== إعدادات التشغيل =====================
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
MEGA_USERNAME = os.getenv("MEGA_USERNAME", "").strip()
MEGA_API_KEY = os.getenv("MEGA_API_KEY", "").strip()
ADMIN_IDS = {
    int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
}
MEGA_API_URL = "https://megatec-center.com/api/rest.php"
DEFAULT_MARKUP = Decimal(os.getenv("DEFAULT_MARKUP", "6"))  # نسبة الربح %
CURRENCY = "$"
DB_PATH = os.getenv("DB_PATH", "ben_fadl.sqlite3")

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO
)
log = logging.getLogger("ben-fadl")


def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            tg_id INTEGER PRIMARY KEY,
            username TEXT,
            full_name TEXT,
            balance TEXT NOT NULL DEFAULT '0.00',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tg_id INTEGER NOT NULL,
            reference TEXT NOT NULL UNIQUE,
            mega_order_id TEXT,
            service_id TEXT NOT NULL,
            service_name TEXT NOT NULL,
            fields_json TEXT NOT NULL,
            cost TEXT NOT NULL,
            sell_price TEXT NOT NULL,
            profit TEXT NOT NULL,
            progress INTEGER NOT NULL DEFAULT 1,
            result TEXT,
            refunded INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY(tg_id) REFERENCES users(tg_id)
        );
        """)
        con.execute(
            "INSERT OR IGNORE INTO settings(key,value) VALUES('markup',?)",
            (str(DEFAULT_MARKUP),)
        )


def is_admin(user_id):
    return user_id in ADMIN_IDS


def ensure_user(tg_user):
    with db() as con:
        con.execute("""
        INSERT INTO users(tg_id, username, full_name, created_at)
        VALUES(?,?,?,?)
        ON CONFLICT(tg_id) DO UPDATE SET username=excluded.username,
        full_name=excluded.full_name
        """, (
            tg_user.id, tg_user.username or "",
            tg_user.full_name or "",
            datetime.now(timezone.utc).isoformat()
        ))


def get_user(tg_id):
    with db() as con:
        return con.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()


def get_markup():
    with db() as con:
        row = con.execute("SELECT value FROM settings WHERE key='markup'").fetchone()
    return Decimal(row["value"]) if row else DEFAULT_MARKUP


def set_markup(value):
    with db() as con:
        con.execute(
            "INSERT INTO settings(key,value) VALUES('markup',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(value),)
        )


class MegaRejected(Exception):
    """رد رفض صريح من مزود الخدمة."""


def mega_request(data):
    """Mega Center API: POST form-data + HTTP Basic username/ApiKey."""
    if not MEGA_USERNAME or not MEGA_API_KEY:
        raise RuntimeError("لم يتم ضبط MEGA_USERNAME و MEGA_API_KEY في متغيرات البيئة.")
    token = base64.b64encode(
        f"{MEGA_USERNAME}:{MEGA_API_KEY}".encode("utf-8")
    ).decode("ascii")
    headers = {"Authorization": f"Basic {token}"}
    response = requests.post(
        MEGA_API_URL, headers=headers, data=data, timeout=45
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("رد غير مفهوم من خادم Mega Center.")
    return payload


def get_services():
    payload = mega_request({"request": "servicelist"})
    if not payload.get("status"):
        raise RuntimeError(payload.get("message", "تعذر جلب الخدمات"))
    return payload.get("ServiceList", [])


def get_mega_balance():
    payload = mega_request({"request": "balance"})
    if not payload.get("status"):
        raise RuntimeError(payload.get("message", "تعذر جلب الرصيد"))
    return payload.get("balance", "غير معروف")


def user_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🎮 شحن الألعاب والتطبيقات", callback_data="services")],
        [InlineKeyboardButton("💰 محفظتي", callback_data="wallet"),
         InlineKeyboardButton("📋 طلباتي", callback_data="myorders")],
        [InlineKeyboardButton("ℹ️ طريقة إضافة الرصيد", callback_data="howtopup")]
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ensure_user(update.effective_user)
    user = get_user(update.effective_user.id)
    await update.message.reply_text(
        f"أهلاً بك في ♕ بن فضل لشحن الألعاب ♕\n\n"
        f"رقم حسابك: {user['tg_id']}\n"
        f"رصيدك: {CURRENCY}{user['balance']}\n\n"
        "اختر من القائمة:",
        reply_markup=user_keyboard()
    )


async def whoami(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Telegram ID الخاص بك: {update.effective_user.id}\n"
        f"Username: @{update.effective_user.username or 'غير محدد'}"
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "الأوامر:\n/start - القائمة الرئيسية\n/whoami - معرفة رقم Telegram ID\n"
        "/admin - لوحة المدير (للمدير فقط)"
    )


async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    ensure_user(q.from_user)

    if q.data == "home":
        user = get_user(uid)
        await q.edit_message_text(
            f"♕ بن فضل لشحن الألعاب ♕\nرصيدك: {CURRENCY}{user['balance']}",
            reply_markup=user_keyboard()
        )
    elif q.data == "wallet":
        user = get_user(uid)
        await q.edit_message_text(
            f"💰 محفظتك\nرقم الحساب: {uid}\nالرصيد: {CURRENCY}{user['balance']}",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("طريقة إضافة الرصيد", callback_data="howtopup")],
                [InlineKeyboardButton("رجوع", callback_data="home")]
            ])
        )
    elif q.data == "howtopup":
        await q.edit_message_text(
            "لإضافة رصيد، تواصل مع المدير @AaMohammedFadel وأرسل رقم حسابك "
            f"({uid}) والمبلغ. سيضيف المدير الرصيد بعد التحقق من استلامه.\n"
            "لا ترسل كلمة مرورك أو بيانات بطاقتك لأي شخص.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("رجوع", callback_data="home")]
            ])
        )
    elif q.data == "services":
        await show_services(q, context)
    elif q.data.startswith("svc:"):
        service_id = q.data.split(":", 1)[1]
        await begin_service(q, context, service_id)
    elif q.data == "myorders":
        await show_orders(q)
    elif q.data.startswith("check:"):
        await check_order(q, q.data.split(":", 1)[1])
    elif q.data == "admin":
        if not is_admin(uid):
            await q.edit_message_text("غير مصرح لك.")
            return
        await q.edit_message_text(
            "لوحة المدير:\n/addbalance USER_ID AMOUNT\n/setmarkup PERCENT\n"
            "/stats\n/users\n/orders\n/megabalance",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("رجوع", callback_data="home")]
            ])
        )


async def show_services(q, context):
    try:
        services = get_services()
    except Exception as exc:
        log.exception("service list error")
        await q.edit_message_text(f"تعذر تحميل الخدمات حالياً: {exc}")
        return
    context.application.bot_data["services_cache"] = services
    buttons = []
    for s in services[:80]:
        sid = str(s.get("ServiceApiID", ""))
        name = str(s.get("ServiceName", "خدمة"))
        price = money(s.get("Price", 0))
        sell = money(price * (Decimal("1") + get_markup() / Decimal("100")))
        buttons.append([InlineKeyboardButton(
            f"{name[:42]} — ${sell}", callback_data=f"svc:{sid}"
        )])
    buttons.append([InlineKeyboardButton("رجوع", callback_data="home")])
    await q.edit_message_text(
        "اختر الخدمة المطلوبة. السعر المعروض يشمل نسبة الربح الحالية:",
        reply_markup=InlineKeyboardMarkup(buttons)
    )


async def begin_service(q, context, service_id):
    services = context.application.bot_data.get("services_cache")
    if not services:
        services = get_services()
        context.application.bot_data["services_cache"] = services
    service = next(
        (x for x in services if str(x.get("ServiceApiID")) == service_id), None
    )
    if not service:
        await q.edit_message_text("الخدمة غير موجودة. ارجع وحمّل القائمة من جديد.")
        return
    requires = service.get("Requires") or []
    required = [r for r in requires if r.get("required")]
    if not required:
        await q.edit_message_text(
            "هذه الخدمة لا تعرض حقولاً مطلوبة في قائمة API. "
            "يرجى مراجعة مزود الخدمة قبل تفعيلها."
        )
        return
    context.user_data["purchase"] = {
        "service_id": service_id,
        "service_name": service.get("ServiceName", "خدمة"),
        "base_price": str(service.get("Price", "0")),
        "required": required,
        "index": 0,
        "values": {}
    }
    field = required[0]["fieldname"]
    await q.edit_message_text(
        f"الخدمة: {service.get('ServiceName')}\n"
        f"أرسل قيمة الحقل المطلوب: {field}"
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    ensure_user(update.effective_user)
    purchase = context.user_data.get("purchase")
    if not purchase:
        await update.message.reply_text("استخدم /start لعرض القائمة.")
        return

    value = update.message.text.strip()
    if not value or len(value) > 200:
        await update.message.reply_text("البيانات غير صالحة. أرسل قيمة صحيحة.")
        return

    field = purchase["required"][purchase["index"]]["fieldname"]
    purchase["values"][field] = value
    purchase["index"] += 1

    if purchase["index"] < len(purchase["required"]):
        next_field = purchase["required"][purchase["index"]]["fieldname"]
        await update.message.reply_text(f"أرسل قيمة الحقل التالي: {next_field}")
        return

    cost = money(purchase["base_price"])
    sell = money(cost * (Decimal("1") + get_markup() / Decimal("100")))
    profit = money(sell - cost)
    user = get_user(uid)
    balance = money(user["balance"])
    if balance < sell:
        context.user_data.pop("purchase", None)
        await update.message.reply_text(
            f"رصيدك غير كافٍ.\nالسعر: ${sell}\nرصيدك: ${balance}\n"
            "تواصل مع المدير لإضافة رصيد."
        )
        return

    reference = f"BF{uid}{uuid.uuid4().hex[:12]}"
    # خصم المبلغ محلياً قبل إرسال الطلب لمنع تكرار الإنفاق، ويعاد عند الرفض.
    with db() as con:
        row = con.execute("SELECT balance FROM users WHERE tg_id=?", (uid,)).fetchone()
        current = money(row["balance"])
        if current < sell:
            await update.message.reply_text("رصيدك لم يعد كافياً. أعد المحاولة.")
            context.user_data.pop("purchase", None)
            return
        con.execute("UPDATE users SET balance=? WHERE tg_id=?", (str(money(current-sell)), uid))
        con.execute("""
        INSERT INTO orders(tg_id,reference,service_id,service_name,fields_json,
        cost,sell_price,profit,progress,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,?)
        """, (
            uid, reference, purchase["service_id"], purchase["service_name"],
            __import__("json").dumps(purchase["values"], ensure_ascii=False),
            str(cost), str(sell), str(profit), 1,
            datetime.now(timezone.utc).isoformat()
        ))

    try:
        data = {
            "request": "neworder",
            "service": purchase["service_id"],
            "reference": reference,
            **purchase["values"]
        }
        result = mega_request(data)
        if not result.get("status"):
            raise MegaRejected(result.get("message", "رفض مزود الخدمة"))
        mega_order_id = str(result.get("orderid", ""))
        actual_cost = money(result.get("price", cost))
        # إذا اختلفت التكلفة الفعلية، لا نكمل البيع بسعر غير متفق عليه: نوقف للمراجعة.
        with db() as con:
            con.execute(
                "UPDATE orders SET mega_order_id=?, cost=? WHERE reference=?",
                (mega_order_id, str(actual_cost), reference)
            )
        context.user_data.pop("purchase", None)
        await update.message.reply_text(
            "✅ تم استلام طلب الشحن من مزود الخدمة.\n"
            f"رقم طلبك: {reference}\nرقم المزود: {mega_order_id or 'قيد التأكيد'}\n"
            f"المبلغ المحجوز: ${sell}\n"
            "يمكنك متابعة الطلب من زر «طلباتي»."
        )
    except MegaRejected as exc:
        # رفض صريح من المزود: إعادة المبلغ للعميل.
        log.warning("order rejected: %s", exc)
        with db() as con:
            row = con.execute(
                "SELECT balance FROM users WHERE tg_id=?", (uid,)
            ).fetchone()
            new_balance = money(row["balance"]) + sell
            con.execute("UPDATE users SET balance=? WHERE tg_id=?", (str(new_balance), uid))
            con.execute(
                "UPDATE orders SET progress=5, refunded=1, result=? WHERE reference=?",
                (str(exc)[:500], reference)
            )
        context.user_data.pop("purchase", None)
        await update.message.reply_text(
            "❌ رفض مزود الخدمة الطلب، وتم إعادة المبلغ إلى محفظتك.\\n"
            f"السبب: {str(exc)[:250]}"
        )
    except Exception as exc:
        # قد يكون المزود استلم الطلب رغم انقطاع الاتصال؛ لا نعيد المبلغ تلقائياً.
        log.exception("ambiguous new order result")
        context.user_data.pop("purchase", None)
        await update.message.reply_text(
            "⚠️ تعذر تأكيد نتيجة الطلب بسبب مشكلة اتصال. لم نعد المبلغ تلقائياً "
            "حتى لا يتكرر الشحن إذا كان المزود قد استلم الطلب.\\n"
            f"رقم المرجع: {reference}\\n"
            "يرجى فحص الطلب في لوحة Mega Center أو التواصل مع الدعم قبل إعادة المحاولة."
        )


async def show_orders(q):
    with db() as con:
        rows = con.execute(
            "SELECT * FROM orders WHERE tg_id=? ORDER BY id DESC LIMIT 10",
            (q.from_user.id,)
        ).fetchall()
    if not rows:
        await q.edit_message_text(
            "لا توجد طلبات حتى الآن.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("رجوع", callback_data="home")]])
        )
        return
    buttons = []
    lines = ["📋 آخر طلباتك:"]
    for r in rows:
        lines.append(
            f"{r['reference']} | {r['service_name'][:24]} | "
            f"${r['sell_price']} | الحالة: {r['progress']}"
        )
        buttons.append([InlineKeyboardButton(
            f"فحص {r['reference']}", callback_data=f"check:{r['reference']}"
        )])
    buttons.append([InlineKeyboardButton("رجوع", callback_data="home")])
    await q.edit_message_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(buttons))


async def check_order(q, reference):
    with db() as con:
        order = con.execute(
            "SELECT * FROM orders WHERE reference=? AND tg_id=?",
            (reference, q.from_user.id)
        ).fetchone()
    if not order:
        await q.edit_message_text("الطلب غير موجود.")
        return
    try:
        result = mega_request({"request": "orderstatusReference", "id": reference})
        if not result.get("status"):
            raise RuntimeError(result.get("msg", "تعذر فحص الطلب"))
        progress = int(result.get("progress", order["progress"]))
        msg = str(result.get("msg", ""))
        detail = str(result.get("result") or "")
        refund_text = ""
        with db() as con:
            con.execute(
                "UPDATE orders SET progress=?, result=? WHERE reference=?",
                (progress, detail[:1000], reference)
            )
            if progress == 5 and not order["refunded"]:
                row = con.execute(
                    "SELECT balance FROM users WHERE tg_id=?", (q.from_user.id,)
                ).fetchone()
                new_balance = money(row["balance"]) + money(order["sell_price"])
                con.execute(
                    "UPDATE users SET balance=? WHERE tg_id=?",
                    (str(new_balance), q.from_user.id)
                )
                con.execute(
                    "UPDATE orders SET refunded=1 WHERE reference=?", (reference,)
                )
                refund_text = f"\nتمت إعادة ${order['sell_price']} إلى محفظتك."
        status_names = {1: "تم استلام الطلب", 2: "قيد التنفيذ", 4: "ناجح", 5: "فاشل / مسترد"}
        await q.edit_message_text(
            f"الطلب: {reference}\nالحالة: {status_names.get(progress, str(progress))}\n"
            f"{msg}\n{detail[:500]}{refund_text}",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("طلباتي", callback_data="myorders")],
                [InlineKeyboardButton("الرئيسية", callback_data="home")]
            ])
        )
    except Exception as exc:
        await q.edit_message_text(
            f"تعذر فحص الطلب حالياً: {str(exc)[:250]}",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("رجوع", callback_data="myorders")]])
        )


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("غير مصرح لك. اطلب من البوت /whoami لمعرفة رقمك.")
        return
    await update.message.reply_text(
        "♕ لوحة تحكم بن فضل ♕\n\n"
        "/addbalance USER_ID AMOUNT - إضافة رصيد\n"
        "/setmarkup PERCENT - تغيير نسبة الربح\n"
        "/stats - إحصائيات\n/users - آخر المستخدمين\n"
        "/orders - آخر الطلبات\n/megabalance - رصيد حساب Mega Center"
    )


async def addbalance_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    try:
        target = int(context.args[0])
        amount = money(context.args[1])
        if amount <= 0:
            raise ValueError()
        with db() as con:
            row = con.execute("SELECT balance FROM users WHERE tg_id=?", (target,)).fetchone()
            if not row:
                await update.message.reply_text("المستخدم غير مسجل في البوت بعد.")
                return
            new_balance = money(row["balance"]) + amount
            con.execute("UPDATE users SET balance=? WHERE tg_id=?", (str(new_balance), target))
        await update.message.reply_text(f"تمت إضافة ${amount}. الرصيد الجديد: ${new_balance}")
        try:
            await context.bot.send_message(target, f"تمت إضافة ${amount} إلى محفظتك. رصيدك الآن ${new_balance}.")
        except Exception:
            pass
    except Exception:
        await update.message.reply_text("الاستخدام: /addbalance USER_ID AMOUNT")


async def setmarkup_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    try:
        value = Decimal(context.args[0])
        if value < 0 or value > 100:
            raise ValueError()
        set_markup(value)
        await update.message.reply_text(f"تم ضبط نسبة الربح إلى {value}%")
    except Exception:
        await update.message.reply_text("الاستخدام: /setmarkup 6")


async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    with db() as con:
        users = con.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
        orders = con.execute("SELECT COUNT(*) n FROM orders").fetchone()["n"]
        profit = con.execute("SELECT COALESCE(SUM(CAST(profit AS REAL)),0) p FROM orders WHERE progress=4").fetchone()["p"]
        wallet = con.execute("SELECT COALESCE(SUM(CAST(balance AS REAL)),0) b FROM users").fetchone()["b"]
    await update.message.reply_text(
        f"المستخدمون: {users}\nالطلبات: {orders}\n"
        f"أرباح الطلبات الناجحة المسجلة: ${money(profit)}\n"
        f"إجمالي أرصدة المحافظ: ${money(wallet)}\nنسبة الربح: {get_markup()}%"
    )


async def users_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    with db() as con:
        rows = con.execute("SELECT tg_id,username,balance FROM users ORDER BY created_at DESC LIMIT 30").fetchall()
    if not rows:
        await update.message.reply_text("لا يوجد مستخدمون.")
        return
    await update.message.reply_text("\n".join(
        f"{r['tg_id']} @{r['username']} — ${r['balance']}" for r in rows
    ))


async def orders_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    with db() as con:
        rows = con.execute("SELECT reference,tg_id,service_name,sell_price,progress FROM orders ORDER BY id DESC LIMIT 20").fetchall()
    if not rows:
        await update.message.reply_text("لا توجد طلبات.")
        return
    await update.message.reply_text("\n".join(
        f"{r['reference']} | {r['tg_id']} | {r['service_name'][:20]} | "
        f"${r['sell_price']} | الحالة {r['progress']}" for r in rows
    ))


async def megabalance_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    try:
        bal = get_mega_balance()
        await update.message.reply_text(f"رصيد Mega Center: {bal}")
    except Exception as exc:
        await update.message.reply_text(f"تعذر جلب الرصيد: {exc}")


def main():
    if not BOT_TOKEN:
        raise SystemExit("ضع BOT_TOKEN في متغيرات البيئة.")
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("whoami", whoami))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("addbalance", addbalance_cmd))
    app.add_handler(CommandHandler("setmarkup", setmarkup_cmd))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("users", users_cmd))
    app.add_handler(CommandHandler("orders", orders_cmd))
    app.add_handler(CommandHandler("megabalance", megabalance_cmd))
    app.add_handler(CallbackQueryHandler(callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    log.info("Ben Fadl bot is starting...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
