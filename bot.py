import os
import sys
import json
import time
import threading
import requests
import telebot
from telebot import types
from http.server import HTTPServer, BaseHTTPRequestHandler

# طباعة السجلات فوراً في Render
try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

# --- خادم ويب مصغر لإبقاء الخدمة المجانية في Render نشطة ---
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running!")

    def log_message(self, format, *args):
        pass

def start_web_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    print(f"Web server started on port {port}")
    server.serve_forever()

threading.Thread(target=start_web_server, daemon=True).start()
# -----------------------------------------------------------

# جلب البيانات السرية بأمان تام
BOT_TOKEN = os.environ.get('BOT_TOKEN', '').strip()
MEGA_USERNAME = os.environ.get('MEGA_USERNAME', '').strip()
MEGA_API_KEY = os.environ.get('MEGA_API_KEY', '').strip()
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', '').replace('@', '').strip()

try:
    ADMIN_ID = int(os.environ.get('ADMIN_ID', '0').strip())
except ValueError:
    ADMIN_ID = 0

if not BOT_TOKEN:
    print("ERROR: BOT_TOKEN is missing in Environment Variables!")
    time.sleep(60)
    sys.exit(1)

API_URL = "https://megatec-center.com"
DB_FILE = "users_db.json"

bot = telebot.TeleBot(BOT_TOKEN)

sections_data = []
services_lookup = {}

# معادلة الربح التلقائية (1.00$ شراء -> 1.06$ بيع = زيادة 6%)
PROFIT_MULTIPLIER = 1.06

def calc_sell_price(cost_price):
    return round(float(cost_price) * PROFIT_MULTIPLIER, 2)

# --- إدارة قاعدة بيانات العملاء وأرقام الحسابات ---
def load_db():
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"next_acc": 1001, "users": {}, "acc_to_tg": {}}

def save_db(db):
    try:
        with open(DB_FILE, "w", encoding="utf-8") as f:
            json.dump(db, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"خطأ في حفظ البيانات: {e}")

db = load_db()

def get_or_create_user(tg_id):
    tg_str = str(tg_id)
    if tg_str not in db["users"]:
        acc_num = str(db["next_acc"])
        db["next_acc"] += 1
        db["users"][tg_str] = {
            "acc_num": acc_num,
            "balance": 0.0
        }
        db["acc_to_tg"][acc_num] = tg_str
        save_db(db)
    return db["users"][tg_str]

def get_balance(tg_id):
    return get_or_create_user(tg_id)["balance"]

def update_balance(tg_id, amount_delta):
    user = get_or_create_user(tg_id)
    user["balance"] = round(user["balance"] + amount_delta, 2)
    save_db(db)
    return user["balance"]

# --- جلب جميع الخدمات والأقسام من ميجا سنتر ---
def fetch_mega_services():
    global sections_data, services_lookup
    try:
        payload = {"request": "servicesListWithSection"}
        response = requests.post(API_URL, auth=(MEGA_USERNAME, MEGA_API_KEY), data=payload, timeout=25)
        
        if response.status_code == 200:
            res_json = response.json()
            if res_json.get("status") is True:
                raw_sections = res_json.get("result", [])
                sections_data = []
                services_lookup = {}
                
                for sec in raw_sections:
                    avail_srvs = [s for s in sec.get("services", []) if s.get("available") is True]
                    if avail_srvs:
                        sections_data.append({
                            "section_id": sec.get("section_id"),
                            "section_name": sec.get("section_name", "قسم عام"),
                            "services": avail_srvs
                        })
                        for s in avail_srvs:
                            services_lookup[str(s.get("id"))] = s
                print(f"تم جلب {len(sections_data)} قسم بنجاح.")
                return True
            else:
                print(f"رد المنصة عند جلب الخدمات: {res_json}")
    except Exception as e:
        print(f"خطأ في جلب الخدمات: {e}")
    return False

threading.Thread(target=fetch_mega_services, daemon=True).start()

def build_sections_markup(page=0):
    markup = types.InlineKeyboardMarkup(row_width=1)
    if not sections_data:
        fetch_mega_services()

    items_per_page = 10
    start = page * items_per_page
    end = start + items_per_page
    current_secs = sections_data[start:end]

    for idx, sec in enumerate(current_secs, start=start):
        btn = types.InlineKeyboardButton(f"📂 {sec['section_name'][:40]}", callback_data=f"sec_{idx}_0")
        markup.add(btn)

    nav_buttons = []
    if page > 0:
        nav_buttons.append(types.InlineKeyboardButton("⬅️ السابق", callback_data=f"secs_page_{page - 1}"))
    if end < len(sections_data):
        nav_buttons.append(types.InlineKeyboardButton("التالي ➡️", callback_data=f"secs_page_{page + 1}"))
    if nav_buttons:
        markup.row(*nav_buttons)

    markup.add(types.InlineKeyboardButton("💳 تغذية الرصيد (التواصل مع الإدارة)", callback_data="topup_info"))
    return markup

# 1. أمر البداية
@bot.message_handler(commands=['start'])
def send_welcome(message):
    user_info = get_or_create_user(message.from_user.id)
    
    welcome_text = (
        f"أهلاً بك في بوت **♕شحن العاب♛** 🎮✨\n\n"
        f"🏦 رقم حسابك الخاص: `{user_info['acc_num']}`\n"
        f"💰 رصيدك الحالي: **{user_info['balance']}$**\n\n"
        f"اختر اللعبة أو التطبيق من القائمة أدناه:"
    )
    bot.send_message(message.chat.id, welcome_text, parse_mode="Markdown", reply_markup=build_sections_markup(0))

@bot.callback_query_handler(func=lambda call: call.data.startswith("secs_page_"))
def handle_secs_pagination(call):
    page = int(call.data.replace("secs_page_", ""))
    bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=build_sections_markup(page))

# 2. أمر للمدير لتحديث القائمة والأسعار
@bot.message_handler(commands=['update'])
def update_services_cmd(message):
    if message.from_user.id != ADMIN_ID:
        return
    msg = bot.reply_to(message, "⏳ جاري تحديث الأقسام والأسعار من ميجا سنتر...")
    if fetch_mega_services():
        bot.edit_message_text(
            f"✅ **تم التحديث بنجاح!**\n"
            f"📂 عدد الأقسام: **{len(sections_data)}**\n"
            f"📦 إجمالي الخدمات المتاحة: **{len(services_lookup)}**",
            message.chat.id, msg.message_id, parse_mode="Markdown"
        )
    else:
        bot.edit_message_text("❌ فشل التحديث (تأكد من إضافة IP السيرفر في ميجا سنتر أو انتظر 10 دقائق).", message.chat.id, msg.message_id)

# 3. عرض الباقات داخل القسم المختار
@bot.callback_query_handler(func=lambda call: call.data.startswith("sec_"))
def handle_section(call):
    parts = call.data.split("_")
    sec_idx = int(parts[1])
    srv_page = int(parts[2])
    
    if sec_idx >= len(sections_data):
        bot.answer_callback_query(call.id, "⚠️ يرجى تحديث القائمة عبر /start", show_alert=True)
        return

    sec = sections_data[sec_idx]
    srvs = sec["services"]

    items_per_page = 10
    start = srv_page * items_per_page
    end = start + items_per_page
    current_srvs = srvs[start:end]

    markup = types.InlineKeyboardMarkup(row_width=1)
    for srv in current_srvs:
        cost = float(srv.get("price", 0))
        sell_price = calc_sell_price(cost)
        srv_id = srv.get("id")
        srv_name = str(srv.get("name", ""))[:35]
        btn = types.InlineKeyboardButton(f"{srv_name} — {sell_price}$", callback_data=f"srv_{srv_id}")
        markup.add(btn)

    nav_buttons = []
    if srv_page > 0:
        nav_buttons.append(types.InlineKeyboardButton("⬅️ السابق", callback_data=f"sec_{sec_idx}_{srv_page - 1}"))
    if end < len(srvs):
        nav_buttons.append(types.InlineKeyboardButton("التالي ➡️", callback_data=f"sec_{sec_idx}_{srv_page + 1}"))
    if nav_buttons:
        markup.row(*nav_buttons)

    markup.add(types.InlineKeyboardButton("🔙 رجوع للأقسام", callback_data="back_main"))
    bot.edit_message_text(f"📂 قسم: **{sec['section_name']}**\nاختر الباقة المطلوبة:", call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=markup)

# 4. اختيار الخدمة
@bot.callback_query_handler(func=lambda call: call.data.startswith("srv_"))
def handle_service_selection(call):
    user_id = call.from_user.id
    srv_id = call.data.replace("srv_", "")
    srv = services_lookup.get(srv_id)
    
    if not srv:
        bot.answer_callback_query(call.id, "❌ الخدمة غير متوفرة حالياً.", show_alert=True)
        return

    cost = float(srv.get("price", 0))
    sell_price = calc_sell_price(cost)
    has_qty = srv.get("has_quantity", False)

    if not has_qty and get_balance(user_id) < sell_price:
        bot.answer_callback_query(call.id, "❌ رصيدك غير كافٍ! اضغط على (تغذية الرصيد) لشحن محفظتك.", show_alert=True)
        return

    params_list = srv.get("params", ["player_id"])
    param_key = params_list[0] if params_list else "player_id"
    
    param_labels = {
        "player_id": "رقم المعرّف (Player ID)",
        "link": "الرابط المطلوب (Link)",
        "username": "اسم المستخدم (Username)",
        "phone": "رقم الهاتف",
        "email": "البريد الإلكتروني"
    }
    friendly_label = param_labels.get(param_key, f"البيانات المطلوبة ({param_key})")

    price_info = f"{sell_price}$ (لكل وحدة)" if has_qty else f"{sell_price}$"
    info_text = (
        f"📝 **الخدمة:** {srv.get('name')}\n"
        f"💵 **السعر:** {price_info}\n\n"
        f"أرسل الآن **{friendly_label}**:"
    )
    msg = bot.send_message(call.message.chat.id, info_text, parse_mode="Markdown")
    
    if has_qty:
        bot.register_next_step_handler(msg, ask_quantity, srv, param_key)
