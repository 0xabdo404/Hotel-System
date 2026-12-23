"""قاعدة البيانات (SQLite): الجداول، الاتصال، المعاملات، إنشاء المستخدمين، واستيراد الفنادق أول تشغيل."""

import hashlib
import json
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import ADMIN_EMAIL, ADMIN_PASSWORD, CUSTOMER_FEE_PCT, DB_PATH, DEMO_DATA, DEMO_PASSWORD, HOTEL_FEE_PCT, PURGE_IMPORTED_AT, ROOT


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (          -- المستخدمون: عميل / صاحب فندق / أدمن
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, phone TEXT,
  role TEXT NOT NULL DEFAULT 'CUSTOMER',    -- CUSTOMER أو OWNER أو ADMIN
  salt TEXT NOT NULL, password_hash TEXT NOT NULL,
  balance INTEGER NOT NULL DEFAULT 0,       -- كل نقاط العميل
  held INTEGER NOT NULL DEFAULT 0           -- جزء منها محجوز لطلبات لسه ما اتأكدتش (المتاح = balance - held)
);
CREATE TABLE IF NOT EXISTS hotels (         -- الفنادق (من الداتا النظيفة + فنادق أصحاب الفنادق)
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner_id INTEGER REFERENCES users(id),    -- فاضي = فندق مستورد ما لوش صاحب على الموقع
  name TEXT NOT NULL, city TEXT NOT NULL, address TEXT, description TEXT,
  stars INTEGER, rating REAL, rating_count INTEGER DEFAULT 0, distance_km REAL,
  price_points INTEGER,                     -- سعر الليلة بالنقاط (فاضي = مش متاح للحجز)
  other_price_egp INTEGER,                  -- السعر على Booking بالجنيه (للمقارنة)
  room_type TEXT, amenities TEXT NOT NULL,  -- المرافق مخزّنة كنص JSON
  image TEXT, source TEXT
);
CREATE INDEX IF NOT EXISTS ix_hotels_city ON hotels(city);
CREATE TABLE IF NOT EXISTS bookings (       -- الحجوزات (كل الأرقام بالنقاط)
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id), hotel_id INTEGER NOT NULL REFERENCES hotels(id),
  guest_name TEXT NOT NULL, guest_phone TEXT NOT NULL, guests INTEGER NOT NULL,
  check_in TEXT NOT NULL, check_out TEXT NOT NULL, nights INTEGER NOT NULL,
  price_per_night INTEGER NOT NULL, subtotal INTEGER NOT NULL,
  customer_fee INTEGER NOT NULL,            -- 5% العميل بيدفعها زيادة
  hotel_fee INTEGER NOT NULL,               -- 5% بتتخصم من الفندق
  total_paid INTEGER NOT NULL,              -- اللي العميل بيدفعه = subtotal + customer_fee
  hotel_gets INTEGER NOT NULL,              -- اللي الفندق بيستلمه = subtotal - hotel_fee
  status TEXT NOT NULL DEFAULT 'PENDING',   -- PENDING / CONFIRMED / REJECTED / CANCELLED / EXPIRED
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS topups (         -- طلبات شحن المحفظة
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id), package TEXT NOT NULL, points INTEGER NOT NULL, usd INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'PENDING',   -- PENDING / CONFIRMED / REJECTED
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS favorites (      -- المفضلة: فنادق العميل اللي عملها لايك
  user_id INTEGER NOT NULL REFERENCES users(id), hotel_id INTEGER NOT NULL REFERENCES hotels(id), created_at TEXT NOT NULL,
  PRIMARY KEY (user_id, hotel_id)
);
CREATE TABLE IF NOT EXISTS reviews (        -- رأي العميل (1 إلى 5 نجوم) على فندق حجزه: تقييم واحد لكل حجز
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  booking_id INTEGER NOT NULL UNIQUE REFERENCES bookings(id), user_id INTEGER NOT NULL REFERENCES users(id),
  hotel_id INTEGER NOT NULL REFERENCES hotels(id), stars INTEGER NOT NULL, comment TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (       -- إعدادات بتتعدّل من لوحة الأدمن (أرقام الدفع وغيرها)
  key TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS wallet_log (     -- سجل حركات النقاط (للمراجعة)
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id),
  kind TEXT NOT NULL,                       -- TOPUP شحن | HOLD حجز | RELEASE إرجاع | CAPTURE خصم فعلي
  points INTEGER NOT NULL, balance_after INTEGER NOT NULL, held_after INTEGER NOT NULL,
  note TEXT, created_at TEXT NOT NULL
);
"""


def now():
    """الآن — الوقت الحالي بتوقيت UTC كنص."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def connect():
    """اتصال — يفتح اتصال SQLite والصف بيرجع كقاموس."""
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    return con


@contextmanager
def db():
    """قراءة من القاعدة — يفتح الاتصال للقراءة ويقفله لوحده."""
    con = connect()
    try:
        yield con
    finally:
        con.close()


@contextmanager
def write_tx():
    """معاملة كتابة — BEGIN IMMEDIATE يقفل الكتابة عشان حجزين ما يتخانقوش على نفس الرصيد، ولو خطأ يلغي كل حاجة."""
    con = connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def hash_password(password, salt):
    """تشفير كلمة السر — بصمة PBKDF2-SHA256 مع ملح عشوائي (كلمة السر نفسها ما بتتخزنش)."""
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()


def create_user(con, email, password, name, role="CUSTOMER", phone="", balance=0):
    """إنشاء مستخدم — يضيف حساب جديد بالدور والرصيد ويرجّع رقمه."""
    salt = secrets.token_hex(16)
    cur = con.execute("INSERT INTO users (email, name, phone, role, salt, password_hash, balance, created_at) VALUES (?,?,?,?,?,?,?,?)",
                      (email, name, phone, role, salt, hash_password(password, salt), balance, now()))
    return cur.lastrowid


def calc_fees(price_per_night, nights):
    """حساب العمولات — العميل +5% والفندق −5%، والمنصة تكسب الفرق."""
    subtotal = price_per_night * nights
    customer_fee = (subtotal * CUSTOMER_FEE_PCT + 50) // 100
    hotel_fee = (subtotal * HOTEL_FEE_PCT + 50) // 100
    return {"subtotal": subtotal, "customer_fee": customer_fee, "hotel_fee": hotel_fee,
            "total_paid": subtotal + customer_fee, "hotel_gets": subtotal - hotel_fee}


def column_exists(con, table, column):
    """هل العمود موجود؟ — يفحص جدول لو فيه عمود معيّن."""
    return any(r[1] == column for r in con.execute(f"PRAGMA table_info({table})"))


def migrate(con):
    """ترحيل القاعدة — يضيف الأعمدة الجديدة لقاعدة قديمة من غير ما يمسح بيانات."""
    for table, column, ddl in (("users", "perms", "TEXT NOT NULL DEFAULT '[]'"), ("users", "blocked", "INTEGER NOT NULL DEFAULT 0"), ("users", "created_at", "TEXT"),
                               ("topups", "method", "TEXT"), ("topups", "reference", "TEXT"),
                               ("hotels", "base_rating", "REAL"), ("hotels", "base_count", "INTEGER")):
        if not column_exists(con, table, column):
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def get_setting(con, key, default=""):
    """قراءة إعداد — يجيب قيمة إعداد محفوظ في القاعدة أو القيمة الافتراضية."""
    row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def set_setting(con, key, value):
    """حفظ إعداد — يخزّن أو يحدّث قيمة إعداد في القاعدة."""
    con.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def recalc_rating(con, hotel_id):
    """إعادة حساب التقييم — يدمج التقييم الأصلي مع تقييمات العملاء (النجمة = 2 من 10)."""
    h = con.execute("SELECT rating, rating_count, base_rating, base_count FROM hotels WHERE id=?", (hotel_id,)).fetchone()
    if h is None:
        return
    if h["base_count"] is None:                                   # أول تقييم عميل: نحفظ التقييم الأصلي كأساس
        con.execute("UPDATE hotels SET base_rating=?, base_count=? WHERE id=?", (h["rating"], h["rating_count"] or 0, hotel_id))
        h = con.execute("SELECT rating, rating_count, base_rating, base_count FROM hotels WHERE id=?", (hotel_id,)).fetchone()
    n, total = con.execute("SELECT COUNT(*), COALESCE(SUM(stars), 0) FROM reviews WHERE hotel_id=?", (hotel_id,)).fetchone()
    base_n, base_r = h["base_count"] or 0, (h["base_rating"] or 0)
    count = base_n + n
    rating = round((base_r * base_n + total * 2) / count, 1) if count else None
    con.execute("UPDATE hotels SET rating=?, rating_count=? WHERE id=?", (rating, count, hotel_id))


def maybe_purge(con):
    """مسح محتمل — لما فنادق الأونرز توصل الرقم المحدد يمسح الفنادق المستوردة مرة واحدة."""
    if not PURGE_IMPORTED_AT or get_setting(con, "purge_done"):
        return None
    owners = con.execute("SELECT COUNT(*) FROM hotels WHERE source='OWNER'").fetchone()[0]
    if owners < PURGE_IMPORTED_AT:
        return None
    where = "owner_id IS NULL AND source != 'OWNER' AND id NOT IN (SELECT hotel_id FROM bookings)"
    con.execute(f"DELETE FROM favorites WHERE hotel_id IN (SELECT id FROM hotels WHERE {where})")
    con.execute(f"DELETE FROM reviews WHERE hotel_id IN (SELECT id FROM hotels WHERE {where})")
    removed = con.execute(f"DELETE FROM hotels WHERE {where}").rowcount
    set_setting(con, "purge_done", now())
    print(f"[تنظيف] وصل عدد فنادق الأونرز {owners}: اتمسح {removed} فندق مستورد.")
    return removed


def init_db():
    """تجهيز القاعدة — يعمل الجداول ويستورد الفنادق أول مرة ويعمل حساب الأدمن."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = connect()
    con.executescript(SCHEMA)
    migrate(con)
    if con.execute("SELECT COUNT(*) FROM hotels").fetchone()[0] == 0:
        print("أول تشغيل: جاري استيراد الفنادق من data/hotels_egypt.json ...")
        hotels = json.loads((ROOT / "data" / "hotels_egypt.json").read_text(encoding="utf-8"))
        con.executemany(
            "INSERT INTO hotels (id, name, city, address, description, stars, rating, rating_count, distance_km, price_points, "
            "other_price_egp, room_type, amenities, image, source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(h["id"], h["name"], h["city"], h["address"], h["description"], h["stars"], h["rating"], h["rating_count"],
              h["distance_km"], h["price_points"], h["other_price_egp"], h["room_type"],
              json.dumps(h["amenities"], ensure_ascii=False), h["image"], h["source"]) for h in hotels])
        print(f"تم استيراد {len(hotels)} فندق.")
    if ADMIN_EMAIL and not con.execute("SELECT 1 FROM users WHERE email=?", (ADMIN_EMAIL,)).fetchone():
        password = ADMIN_PASSWORD
        if not password:                                       # مفيش كلمة سر في .env: نولّد واحدة عشوائية وتتطبع مرة واحدة
            password = secrets.token_urlsafe(10)
            print(f"\n[مهم] اتعمل حساب الأدمن {ADMIN_EMAIL} بكلمة سر عشوائية: {password}\n      احفظها دلوقتي، أو حط ADMIN_PASSWORD في .env قبل أول تشغيل.\n")
        create_user(con, ADMIN_EMAIL, password, "Site admin", "ADMIN")
        if DEMO_DATA:  # حسابات للتجربة: عميل معاه 1000 نقطة، وصاحب فندق عنده فندقين
            demo_password = DEMO_PASSWORD or secrets.token_urlsafe(8)
            if not DEMO_PASSWORD:
                print(f"[تنبيه] DEMO_PASSWORD مش موجود في .env: كلمة سر الحسابات التجريبية هي {demo_password}")
            create_user(con, "customer1@inbook.test", demo_password, "Demo Customer", "CUSTOMER", balance=1000)
            owner = create_user(con, "owner1@inbook.test", demo_password, "Demo Owner", "OWNER")
            con.execute("UPDATE hotels SET owner_id=? WHERE id IN (SELECT id FROM hotels WHERE city='Cairo' AND price_points "
                        "BETWEEN 80 AND 300 AND stars >= 4 ORDER BY id LIMIT 2)", (owner,))
    elif not ADMIN_EMAIL:
        print("[تنبيه] ADMIN_EMAIL مش موجود في .env: مفيش أدمن رئيسي.")
    con.commit()
    con.close()
