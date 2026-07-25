# ==================================================
# 🔴🔴 الحميدي تيليكوم 🔴🔴
# ملف تشغيل البوت
# ==================================================

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes
)
from config import (
    BOT_TOKEN,
    SUPPORT_PHONE,
    ADMIN_USERNAME,
    PAYMENT_METHODS
)
import mega_api

# 🏠 أمر البداية
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [
            InlineKeyboardButton("💰 الرصيد", callback_data="balance"),
            InlineKeyboardButton("📱 شحن الرصيد", callback_data="charge")
        ],
        [
            InlineKeyboardButton("🌐 باقات الإنترنت", callback_data="packages"),
            InlineKeyboardButton("💸 تحويل رصيد", callback_data="transfer")
        ],
        [
            InlineKeyboardButton("🧾 العمليات", callback_data="history"),
            InlineKeyboardButton("👤 الحساب", callback_data="account")
        ],
        [
            InlineKeyboardButton("🏦 التغذية", callback_data="payment")
        ],
        [
            InlineKeyboardButton("☎️ الدعم", callback_data="support")
        ]
    ]
    await update.message.reply_text(
        "🔴🔴 الحميدي تيليكوم 🔴🔴\n\n"
        "أهلاً بك في خدماتنا\n"
        "اختر الخدمة:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# 🔘 التعامل مع الأزرار
async def button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "balance":
        bal = mega_api.get_balance("account")
        await query.edit_message_text(f"💰 الرصيد\n\n{bal}")

    elif query.data == "charge":
        await query.edit_message_text("📱 شحن الرصيد\n\nأدخل الرقم والمبلغ بهذا الشكل:\n`777xxxxxx 1000`", parse_mode="Markdown")

    elif query.data == "packages":
        packs = mega_api.get_packages()
        text = "🌐 باقات الإنترنت\n" + "\n".join(packs)
        await query.edit_message_text(text)

    elif query.data == "transfer":
        await query.edit_message_text("💸 تحويل الرصيد\n\nأدخل رقم المستلم والمبلغ")

    elif query.data == "history":
        await query.edit_message_text("🧾 سجل العمليات\nلا توجد عمليات بعد")

    elif query.data == "account":
        await query.edit_message_text(
            "👤 الحساب\n\n"
            f"الإدارة: {ADMIN_USERNAME}\n"
            "🆔 رقم الحساب: سيتم الربط\n"
            "💰 الرصيد: من النظام"
        )

    elif query.data == "payment":
        text = "🏦 طرق التغذية:\n\n"
        for name, number in PAYMENT_METHODS.items():
            text += f"🏦 {name}: `{number}`\n"
        text += "\nبعد التحويل ارسل صورة الاشعار للدعم"
        await query.edit_message_text(text, parse_mode="Markdown")

    elif query.data == "support":
        await query.edit_message_text(f"☎️ الدعم الفني\n{SUPPORT_PHONE}")

# تشغيل البوت
app = Application.builder().token(BOT_TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CallbackQueryHandler(button))

print("✅ بوت الحميدي تيليكوم يعمل")
app.run_polling()
