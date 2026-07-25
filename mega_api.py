# ==================================================
# 🌐 ربط ميجا سنتر
# ==================================================
from config import MEGA_USERNAME, MEGA_TOKEN, MEGA_PASSWORD
import requests

# 💰 جلب الرصيد
def get_balance(account):
    # هنا بنربط API الحقيقي لاحقاً
    return "الرصيد: 0 ريال\nسيتم الربط مع ميجا سنتر"

# 📱 تنفيذ الشحن
def recharge(phone, amount):
    return f"تم استلام طلب شحن {amount} ريال للرقم {phone}"

# 🌐 جلب الباقات
def get_packages():
    return [
        "باقة 10 جيجا - 1500 ريال",
        "باقة 30 جيجا - 3000 ريال",
        "باقة 100 جيجا - 8000 ريال"
    ]
