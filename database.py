# ==================================================
# 🗄️ قاعدة بيانات العملاء
# ==================================================
import sqlite3

def create_database():
    con = sqlite3.connect("users.db")
    cur = con.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY,
    telegram_id TEXT,
    phone TEXT,
    account TEXT
    )
    """)
    con.commit()
    con.close()

def add_user(telegram_id, phone, account):
    con = sqlite3.connect("users.db")
    cur = con.cursor()
    cur.execute(
        "INSERT INTO users VALUES(NULL,?,?,?)",
        (telegram_id, phone, account)
    )
    con.commit()
    con.close()

# انشاء قاعدة البيانات اول مرة
create_database()
