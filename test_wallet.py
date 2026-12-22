"""اختبارات pytest لمنطق النقاط والعمولات في المشروع.

بتغطي حاجتين بس، اللي هما أهم حاجة مالية في المشروع:
  1) backend/database.py :: calc_fees()  — عمولة العميل (5%) وعمولة الفندق (5%).
  2) backend/wallet.py — hold / capture / release / credit / adjust_points /
     decide_booking / expire_old.

كل اختبار بيشتغل على قاعدة SQLite مؤقتة خاصة بيه، بنفس SCHEMA الحقيقي من
backend/database.py، فمفيش أي لمس لقاعدة المشروع data/inbook.db.

التشغيل من جذر المشروع:
    python -m pytest tests -v
"""

import os
import tempfile
from datetime import datetime, timedelta, timezone

# لازم قبل أي import لـ backend: نوجّه قاعدة البيانات لملف مؤقت.
_TMP_DIR = tempfile.mkdtemp(prefix="inbook-tests-")
os.environ["DB_PATH"] = os.path.join(_TMP_DIR, "test.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key")

import pytest  # noqa: E402

from backend.config import CUSTOMER_FEE_PCT, DB_PATH, HOLD_HOURS, HOTEL_FEE_PCT  # noqa: E402
from backend.database import SCHEMA, calc_fees, connect, migrate, now  # noqa: E402
from backend.wallet import (  # noqa: E402
    Fail,
    adjust_points,
    capture,
    credit,
    decide_booking,
    expire_old,
    hold,
    release,
)

# كلمة سر وهمية: الاختبارات دي عن الفلوس مش عن التشفير، فبنكتب صفوف المستخدمين
# على طول بدل ما نحسب PBKDF2 (200 ألف دورة) في كل اختبار.
FAKE_SALT = "00" * 16
FAKE_HASH = "x" * 64


# ---------------------- أدوات مساعدة ----------------------

def stamp(hours_ago=0):
    """وقت UTC كنص بنفس شكل الدالة now() في المشروع."""
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime("%Y-%m-%d %H:%M:%S")


def add_user(con, email, role="CUSTOMER", balance=0, held=0):
    """يضيف مستخدم ويرجّع صفّه."""
    con.execute(
        "INSERT INTO users (email, name, phone, role, salt, password_hash, balance, held, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (email, "Test User", "", role, FAKE_SALT, FAKE_HASH, balance, held, now()),
    )
    return con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()


def get_user(con, email):
    """يقرا صف المستخدم من جديد (بعد أي حركة فلوس)."""
    return con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()


def add_hotel(con, name, owner_id=None, price_points=63):
    """يضيف فندق ويرجّع رقمه."""
    cur = con.execute(
        "INSERT INTO hotels (owner_id, name, city, address, description, stars, rating, rating_count, "
        "distance_km, price_points, other_price_egp, room_type, amenities, image, source) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (owner_id, name, "Alexandria", "", "", 4, 8.5, 100, 1.2, price_points, 700, "Standard Room", "[]", "h1.jpg", "OWNER"),
    )
    return cur.lastrowid


def add_booking(con, user_id, hotel_id, total_paid=132, status="PENDING", created_at=None):
    """يضيف حجز بنفس أعمدة create_booking (بـ 63 نقطة × ليلتين)."""
    cur = con.execute(
        "INSERT INTO bookings (user_id, hotel_id, guest_name, guest_phone, guests, check_in, check_out, nights, "
        "price_per_night, subtotal, customer_fee, hotel_fee, total_paid, hotel_gets, status, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (user_id, hotel_id, "Karim", "01000000000", 2, "2026-12-25", "2026-12-27", 2,
         63, 126, 6, 6, total_paid, 120, status, created_at or now()),
    )
    return cur.lastrowid


def last_log(con):
    """آخر حركة في سجل المحفظة."""
    return con.execute("SELECT * FROM wallet_log ORDER BY id DESC LIMIT 1").fetchone()


# ---------------------- التجهيز لكل اختبار ----------------------

@pytest.fixture()
def con():
    """قاعدة فاضية بنفس SCHEMA المشروع + مستخدمين وفندقين، لكل اختبار لوحده."""
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    connection = connect()
    connection.executescript(SCHEMA)
    migrate(connection)
    add_user(connection, "customer@test", "CUSTOMER", balance=1000)
    add_user(connection, "owner@test", "OWNER")
    add_user(connection, "other-owner@test", "OWNER")
    add_user(connection, "admin@test", "ADMIN")
    connection.commit()
    yield connection
    connection.close()


# ====================== 1) العمولات (calc_fees) ======================

def test_calc_fees_one_night():
    """ليلة واحدة بـ 100 نقطة: 5% على العميل، 5% على الفندق."""
    assert calc_fees(100, 1) == {
        "subtotal": 100,
        "customer_fee": 5,
        "hotel_fee": 5,
        "total_paid": 105,
        "hotel_gets": 95,
    }


def test_calc_fees_two_nights_real_case():
    """نفس أرقام حجز حقيقي اتجرّب على السيرفر: 63 نقطة × ليلتين."""
    fees = calc_fees(63, 2)
    assert fees["subtotal"] == 126
    assert fees["customer_fee"] == 6
    assert fees["hotel_fee"] == 6
    assert fees["total_paid"] == 132
    assert fees["hotel_gets"] == 120


def test_calc_fees_rounds_half_up():
    """الصيغة (subtotal * النسبة + 50) // 100 = تقريب لأقرب عدد صحيح، والنص بيطلع لفوق."""
    assert calc_fees(10, 1)["customer_fee"] == 1     # 50 + 50 = 100 → 1
    assert calc_fees(9, 1)["customer_fee"] == 0      # 45 + 50 = 95 → 0


def test_calc_fees_keeps_the_two_commissions_apart():
    """العمولتين منفصلتين: واحدة بتتزاد على العميل وواحدة بتتخصم من الفندق."""
    fees = calc_fees(400, 3)          # subtotal = 1200
    assert fees["total_paid"] - fees["subtotal"] == fees["customer_fee"]
    assert fees["subtotal"] - fees["hotel_gets"] == fees["hotel_fee"]
    assert fees["customer_fee"] == 1200 * CUSTOMER_FEE_PCT // 100
    assert fees["hotel_fee"] == 1200 * HOTEL_FEE_PCT // 100
    assert fees["customer_fee"] + fees["hotel_fee"] == 120      # ده اللي بتاخده المنصة


def test_calc_fees_never_returns_negative_for_one_night():
    """أقل سعر ممكن في الداتا (نقطة واحدة) ما يطلعش عمولة سالبة."""
    fees = calc_fees(1, 1)
    assert fees["customer_fee"] >= 0 and fees["hotel_fee"] >= 0
    assert fees["total_paid"] >= fees["subtotal"] >= fees["hotel_gets"]


# ====================== 2) حجز النقاط وتحريرها ======================

def test_hold_moves_points_to_held_only(con):
    """hold() بتحجز النقاط من غير ما تخصمها من الرصيد."""
    user = get_user(con, "customer@test")
    hold(con, user, 132, "hold for hotel #1")
    con.commit()

    after = get_user(con, "customer@test")
    assert after["balance"] == 1000          # الرصيد زي ما هو
    assert after["held"] == 132              # المحجوز زاد
    assert after["balance"] - after["held"] == 868


def test_hold_writes_a_wallet_log_row(con):
    """كل حركة بتتسجل في wallet_log بالرصيد اللي بعدها."""
    hold(con, get_user(con, "customer@test"), 132, "hold for hotel #1")
    con.commit()

    row = last_log(con)
    assert row["kind"] == "HOLD"
    assert row["points"] == 132
    assert row["balance_after"] == 1000
    assert row["held_after"] == 132
    assert row["note"] == "hold for hotel #1"


def test_hold_rejects_more_than_available(con):
    """لو المتاح أقل من المطلوب: خطأ 402 برسالة فيها المطلوب والناقص، ومن غير أي تغيير."""
    user = get_user(con, "customer@test")
    with pytest.raises(Fail) as caught:
        hold(con, user, 1200, "too much")
    con.commit()

    error = caught.value
    assert error.code == 402
    assert "1200" in error.en and "200" in error.en       # الناقص = 1200 - 1000
    assert get_user(con, "customer@test")["held"] == 0


def test_hold_rolls_back_inside_write_tx(con):
    """نفس مسار الـ routes: write_tx بيلغي كل حاجة لو حصل Fail."""
    from backend.database import write_tx

    with pytest.raises(Fail):
        with write_tx() as tx:
            user = tx.execute("SELECT * FROM users WHERE email=?", ("customer@test",)).fetchone()
            hold(tx, user, 5000, "too much")

    fresh = connect()
    try:
        assert fresh.execute("SELECT COUNT(*) FROM wallet_log").fetchone()[0] == 0
        assert fresh.execute("SELECT held FROM users WHERE email=?", ("customer@test",)).fetchone()[0] == 0
    finally:
        fresh.close()


def test_capture_removes_from_balance_and_held(con):
    """capture() هي الخصم الحقيقي: بتشيل من المحجوز ومن الرصيد مع بعض."""
    hold(con, get_user(con, "customer@test"), 132, "hold")
    con.commit()
    capture(con, get_user(con, "customer@test")["id"], 132, "capture")
    con.commit()

    after = get_user(con, "customer@test")
    assert after["balance"] == 868
    assert after["held"] == 0
    assert last_log(con)["kind"] == "CAPTURE"


def test_release_returns_only_held(con):
    """release() بترجّع المحجوز بس، والرصيد ما بيتغيرش."""
    hold(con, get_user(con, "customer@test"), 132, "hold")
    con.commit()
    release(con, get_user(con, "customer@test")["id"], 132, "released")
    con.commit()

    after = get_user(con, "customer@test")
    assert after["balance"] == 1000
    assert after["held"] == 0
    assert last_log(con)["kind"] == "RELEASE"


def test_credit_adds_points_and_logs_topup(con):
    """الشحن بيزوّد الرصيد ويسجّل TOPUP."""
    credit(con, get_user(con, "customer@test")["id"], 1000, "top-up SILVER")
    con.commit()

    assert get_user(con, "customer@test")["balance"] == 2000
    row = last_log(con)
    assert row["kind"] == "TOPUP" and row["points"] == 1000


def test_adjust_points_cannot_drop_below_held(con):
    """الأدمن ما ينفعش يخصم لدرجة إن الرصيد يبقى أقل من المحجوز."""
    hold(con, get_user(con, "customer@test"), 132, "hold")
    con.commit()

    with pytest.raises(Fail) as caught:
        adjust_points(con, get_user(con, "customer@test")["id"], -900, "ADJUST", "deduct")
    assert "132" in caught.value.en        # الرسالة بتقول المحجوز قد إيه

    adjust_points(con, get_user(con, "customer@test")["id"], -100, "GIFT", "ok")
    con.commit()
    assert get_user(con, "customer@test")["balance"] == 900


# ====================== 3) قرار الحجز ======================

def test_decide_booking_confirm_captures_points(con):
    """التأكيد بيخصم النقاط فعليًا ويحوّل الحالة لـ CONFIRMED."""
    customer = get_user(con, "customer@test")
    owner = get_user(con, "owner@test")
    hotel_id = add_hotel(con, "Sea View", owner["id"])
    hold(con, customer, 132, "hold")
    booking_id = add_booking(con, customer["id"], hotel_id)
    con.commit()

    decide_booking(con, owner, booking_id, "confirm")
    con.commit()

    assert con.execute("SELECT status FROM bookings WHERE id=?", (booking_id,)).fetchone()[0] == "CONFIRMED"
    after = get_user(con, "customer@test")
    assert after["balance"] == 868 and after["held"] == 0


def test_decide_booking_reject_releases_points(con):
    """الرفض بيرجّع النقاط المحجوزة ويحوّل الحالة لـ REJECTED."""
    customer = get_user(con, "customer@test")
    owner = get_user(con, "owner@test")
    hotel_id = add_hotel(con, "Sea View", owner["id"])
    hold(con, customer, 132, "hold")
    booking_id = add_booking(con, customer["id"], hotel_id)
    con.commit()

    decide_booking(con, owner, booking_id, "reject")
    con.commit()

    assert con.execute("SELECT status FROM bookings WHERE id=?", (booking_id,)).fetchone()[0] == "REJECTED"
    after = get_user(con, "customer@test")
    assert after["balance"] == 1000 and after["held"] == 0


def test_decide_booking_twice_is_rejected(con):
    """الحجز اللي اتعالج ما ينفعش يتعالج تاني (409) — عشان النقاط ما تتخصمش مرتين."""
    customer = get_user(con, "customer@test")
    owner = get_user(con, "owner@test")
    hotel_id = add_hotel(con, "Sea View", owner["id"])
    hold(con, customer, 132, "hold")
    booking_id = add_booking(con, customer["id"], hotel_id)
    con.commit()

    decide_booking(con, owner, booking_id, "confirm")
    con.commit()
    with pytest.raises(Fail) as caught:
        decide_booking(con, owner, booking_id, "confirm")
    assert caught.value.code == 409
    assert get_user(con, "customer@test")["balance"] == 868      # ما اتخصمش تاني


def test_decide_booking_by_another_owner_gets_404(con):
    """صاحب فندق تاني ما يقدرش ياخد قرار في حجز مش بتاعه."""
    customer = get_user(con, "customer@test")
    owner = get_user(con, "owner@test")
    other = get_user(con, "other-owner@test")
    hotel_id = add_hotel(con, "Sea View", owner["id"])
    hold(con, customer, 132, "hold")
    booking_id = add_booking(con, customer["id"], hotel_id)
    con.commit()

    with pytest.raises(Fail) as caught:
        decide_booking(con, other, booking_id, "confirm")
    assert caught.value.code == 404
    assert con.execute("SELECT status FROM bookings WHERE id=?", (booking_id,)).fetchone()[0] == "PENDING"


def test_admin_can_decide_any_booking(con):
    """الأدمن بياخد قرار في أي حجز (من غير ما يكون صاحب الفندق)."""
    customer = get_user(con, "customer@test")
    owner = get_user(con, "owner@test")
    admin = get_user(con, "admin@test")
    hotel_id = add_hotel(con, "Sea View", owner["id"])
    hold(con, customer, 132, "hold")
    booking_id = add_booking(con, customer["id"], hotel_id)
    con.commit()

    decide_booking(con, admin, booking_id, "confirm")
    con.commit()
    assert con.execute("SELECT status FROM bookings WHERE id=?", (booking_id,)).fetchone()[0] == "CONFIRMED"


# ====================== 4) انتهاء مدة الانتظار ======================

def test_expire_old_expires_pending_after_hold_hours(con):
    """الحجز اللي عدّى عليه HOLD_HOURS (24 ساعة) بينتهي ويرجّع النقاط."""
    customer = get_user(con, "customer@test")
    hotel_id = add_hotel(con, "Sea View")
    hold(con, customer, 132, "hold")
    booking_id = add_booking(con, customer["id"], hotel_id, created_at=stamp(HOLD_HOURS + 1))
    con.commit()

    expire_old(con)
    con.commit()

    assert con.execute("SELECT status FROM bookings WHERE id=?", (booking_id,)).fetchone()[0] == "EXPIRED"
    after = get_user(con, "customer@test")
    assert after["balance"] == 1000 and after["held"] == 0
    assert last_log(con)["kind"] == "RELEASE"


def test_expire_old_keeps_fresh_pending(con):
    """الحجز الجديد (أقل من 24 ساعة) ما بيتلمسش."""
    customer = get_user(con, "customer@test")
    hotel_id = add_hotel(con, "Sea View")
    hold(con, customer, 132, "hold")
    booking_id = add_booking(con, customer["id"], hotel_id, created_at=stamp(1))
    con.commit()

    expire_old(con)
    con.commit()

    assert con.execute("SELECT status FROM bookings WHERE id=?", (booking_id,)).fetchone()[0] == "PENDING"
    assert get_user(con, "customer@test")["held"] == 132
