import os, sys, json, time, threading, requests, telebot
from telebot import types
from http.server import HTTPServer, BaseHTTPRequestHandler

class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")
    def log_message(self, format, *args):
        pass

def run_web():
    port = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", port), HealthHandler).serve_forever()

threading.Thread(target=run_web, daemon=True).start()

BOT_TOKEN = os.environ.get('BOT_TOKEN', '').strip()
MEGA_USERNAME = os.environ.get('MEGA_USERNAME', '').strip()
MEGA_API_KEY = os.environ.get('MEGA_API_KEY', '').strip()
ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', '').replace('@', '').strip()
try:
    ADMIN_ID = int(os.environ.get('ADMIN_ID', '0').strip())
except Exception:
    ADMIN_ID = 0

API_URL = "https://megatec-center.com"
DB_FILE = "users_db.json"
PROFIT = 1.06

bot = telebot.TeleBot(BOT_TOKEN)
sections_data = []
services_lookup = {}

def calc_price(cost):
    return round(float(cost) * PROFIT, 2)

def load_db():
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"next_acc": 1001, "users": {}, "acc_to_tg": {}}

def save_db(data):
    try:
        with open(DB_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass

db = load_db()

def get_user(tg_id):
    s_id = str(tg_id)
    if s_id not in db["users"]:
        acc = str(db["next_acc"])
        db["next_acc"] += 1
        db["users"][s_id] = {"acc_num": acc, "balance": 0.0}
        db["acc_to_tg"][acc] = s_id
        save_db(db)
    return db["users"][s_id]

def add_bal(tg_id, delta):
    u = get_user(tg_id)
    u["balance"] = round(u["balance"] + delta, 2)
    save_db(db)
    return u["balance"]

def fetch_services():
    global sections_data, services_lookup
    try:
        res = requests.post(API_URL, auth=(MEGA_USERNAME, MEGA_API_KEY), data={"request": "servicesListWithSection"}, timeout=25)
        if res.status_code == 200:
            js = res.json()
            if js.get("status") is True:
                secs, lookup = [], {}
                for sec in js.get("result", []):
                    avail = [s for s in sec.get("services", []) if s.get("available") is True]
                    if avail:
                        secs.append({"name": sec.get("section_name", "قسم"), "services": avail})
                        for s in avail:
                            lookup[str(s.get("id"))] = s
                sections_data, services_lookup = secs, lookup
                print(f"Loaded {len(sections_data)} sections")
                return True
    except Exception as e:
        print(f"Fetch error: {e}")
    return False

threading.Thread(target=fetch_services, daemon=True).start()

def main_markup(page=0):
    m = types.InlineKeyboardMarkup(row_width=1)
    if not sections_data:
        fetch_services()
    start, end = page * 10, (page + 1) * 10
    for idx, sec in enumerate(sections_data[start:end], start=start):
        m.add(types.InlineKeyboardButton(f"📂 {sec['name'][:38]}", callback_data=f"sec_{idx}_0"))
    nav = []
    if page > 0:
        nav.append(types.InlineKeyboardButton("⬅️ السابق", callback_data=f"spage_{page-1}"))
    if end < len(sections_data):
        nav.append(types.InlineKeyboardButton("التالي ➡️", callback_data=f"spage_{page+1}"))
    if nav:
        m.row(*nav)
    m.add(types.InlineKeyboardButton("💳 تغذية الرصيد (التواصل مع الإدارة)", callback_data="topup"))
    return m

@bot.message_handler(commands=['start'])
def cmd_start(msg):
    u = get_user(msg.from_user.id)
    txt = f"أهلاً بك في بوت **♕شحن العاب♛** 🎮✨\n\n🏦 رقم حسابك الخاص: `{u['acc_num']}`\n💰 رصيدك الحالي: **{u['balance']}$**\n\nاختر اللعبة أو التطبيق:"
    bot.send_message(msg.chat.id, txt, parse_mode="Markdown", reply_markup=main_markup(0))

@bot.callback_query_handler(func=lambda c: c.data.startswith("spage_"))
def cb_spage(c):
    p = int(c.data.split("_"))
    bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=main_markup(p))

@bot.message_handler(commands=['update'])
def cmd_update(msg):
    if msg.from_user.id != ADMIN_ID:
        return
    m = bot.reply_to(msg, "⏳ جاري التحديث...")
    if fetch_services():
        bot.edit_message_text(f"✅ تم التحديث! الأقسام: {len(sections_data)} | الخدمات: {len(services_lookup)}", msg.chat.id, m.message_id)
    else:
        bot.edit_message_text("❌ فشل التحديث (تأكد من إضافة IP السيرفر في ميجا سنتر).", msg.chat.id, m.message_id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("sec_"))
def cb_sec(c):
    _, s_idx, p = c.data.split("_")
    s_idx, p = int(s_idx), int(p)
    if s_idx >= len(sections_data):
        return
    sec = sections_data[s_idx]
    srvs = sec["services"]
    start, end = p * 10, (p + 1) * 10
    m = types.InlineKeyboardMarkup(row_width=1)
    for s in srvs[start:end]:
        price = calc_price(s.get("price", 0))
        m.add(types.InlineKeyboardButton(f"{str(s.get('name',''))[:34]} — {price}$", callback_data=f"srv_{s.get('id')}"))
    nav = []
    if p > 0:
        nav.append(types.InlineKeyboardButton("⬅️ السابق", callback_data=f"sec_{s_idx}_{p-1}"))
    if end < len(srvs):
        nav.append(types.InlineKeyboardButton("التالي ➡️", callback_data=f"sec_{s_idx}_{p+1}"))
    if nav:
        m.row(*nav)
    m.add(types.InlineKeyboardButton("🔙 رجوع للأقسام", callback_data="back"))
    bot.edit_message_text(f"📂 قسم: **{sec['name']}**", c.message.chat.id, c.message.message_id, parse_mode="Markdown", reply_markup=m)

@bot.callback_query_handler(func=lambda c: c.data.startswith("srv_"))
def cb_srv(c):
    sid = c.data.split("_")
    srv = services_lookup.get(sid)
    if not srv:
        return
    price = calc_price(srv.get("price", 0))
    has_q = srv.get("has_quantity", False)
    if not has_q and get_user(c.from_user.id)["balance"] < price:
        bot.answer_callback_query(c.id, "❌ رصيدك غير كافٍ!", show_alert=True)
        return
    params = srv.get("params", ["player_id"])
    pkey = params if params else "player_id"
    labels = {"player_id": "رقم المعرّف (Player ID)", "link": "الرابط (Link)", "username": "اسم المستخدم", "phone": "رقم الهاتف"}
    lbl = labels.get(pkey, pkey)
    msg = bot.send_message(c.message.chat.id, f"📝 **{srv.get('name')}**\n💵 السعر: `{price}$`\n\nأرسل الآن **{lbl}**:", parse_mode="Markdown")
    if has_q:
        bot.register_next_step_handler(msg, step_qty, srv, pkey)
    else:
        bot.register_next_step_handler(msg, run_order, srv, pkey, 1)

def step_qty(msg, srv, pkey):
    target = msg.text.strip()
    m = bot.send_message(msg.chat.id, f"🔢 أرسل الكمية ({srv.get('min_quantity',1)} - {srv.get('max_quantity',10000)}):")
    bot.register_next_step_handler(m, check_qty, srv, pkey, target)

def check_qty(msg, srv, pkey, target):
    try:
        q = int(msg.text.strip())
        msg.text = target
        run_order(msg, srv, pkey, q)
    except Exception:
        bot.send_message(msg.chat.id, "❌ أدخل رقماً صحيحاً.")

def run_order(msg, srv, pkey, qty):
    uid = msg.from_user.id
    u = get_user(uid)
    target = msg.text.strip()
    cost = round(float(srv.get("price", 0)) * qty, 3) if srv.get("has_quantity") else round(float(srv.get("price", 0)), 3)
    sell = calc_price(cost)
    if u["balance"] < sell:
        bot.send_message(msg.chat.id, "❌ رصيدك غير كافٍ!")
        return
    add_bal(uid, -sell)
    w = bot.send_message(msg.chat.id, "⏳ جاري تنفيذ الطلب...")
    ref = f"ACC{u['acc_num']}_{int(time.time())}"
    payload = {"request": "neworder", "service": str(srv.get("id")), "reference": ref, "sender_price": str(cost), pkey: target}
    if srv.get("has_quantity"):
        payload["quantity"] = str(qty)
    try:
        res = requests.post(API_URL, auth=(MEGA_USERNAME, MEGA_API_KEY), data=payload, timeout=20).json()
        if res.get("status") is True:
            oid = res.get("result", {}).get("order_id")
            bot.edit_message_text(f"✅ **تم إرسال الطلب (#{oid})**\n🎯 البيانات: `{target}`\n💵 المخصوم: `{sell}$`", msg.chat.id, w.message_id, parse_mode="Markdown")
            if ADMIN_ID:
                bot.send_message(ADMIN_ID, f"🔔 طلب جديد (#{oid}) من حساب `{u['acc_num']}` | الربح: `+{round(sell-cost,2)}$`", parse_mode="Markdown")
        else:
            add_bal(uid, sell)
            bot.edit_message_text(f"❌ فشل: {res.get('msg','خطأ')}\nتم إرجاع الرصيد.", msg.chat.id, w.message_id)
    except Exception:
        bot.edit_message_text("⚠️ خطأ اتصال، راجع الإدارة.", msg.chat.id, w.message_id)

@bot.callback_query_handler(func=lambda c: c.data == "topup")
def cb_topup(c):
    u = get_user(c.from_user.id)
    m = types.InlineKeyboardMarkup()
    if ADMIN_USERNAME:
        m.add(types.InlineKeyboardButton("💬 تواصل مع الإدارة", url=f"https://t.me{ADMIN_USERNAME}"))
    m.add(types.InlineKeyboardButton("🔙 رجوع", callback_data="back"))
    bot.edit_message_text(f"💳 **تغذية الرصيد**\nأرسل رقم حسابك للإدارة:\n🏦 رقم الحساب: `{u['acc_num']}`", c.message.chat.id, c.message.message_id, parse_mode="Markdown", reply_markup=m)

@bot.callback_query_handler(func=lambda c: c.data == "back")
def cb_back(c):
    u = get_user(c.from_user.id)
    txt = f"أهلاً بك في بوت **♕شحن العاب♛** 🎮✨\n\n🏦 رقم حسابك الخاص: `{u['acc_num']}`\n💰 رصيدك الحالي: **{u['balance']}$**\n\nاختر اللعبة أو التطبيق:"
    bot.edit_message_text(txt, c.message.chat.id, c.message.message_id, parse_mode="Markdown", reply_markup=main_markup(0))

@bot.message_handler(commands=['add'])
def cmd_add(msg):
    if msg.from_user.id != ADMIN_ID:
        return
    try:
        _, acc, amt = msg.text.split()
        amt = float(amt)
        if acc not in db["acc_to_tg"]:
