"""المحفظة والحجز (المنطق): حجز النقاط، الخصم، الإرجاع، وقرار الفندق. كل الفلوس بتتحرك جوه write_tx."""

from datetime import datetime, timedelta, timezone

from .config import HOLD_HOURS
from .database import now


class Fail(Exception):
    """خطأ للمستخدم: رسالة بالعربي والإنجليزي وكود الحالة."""

    def __init__(self, ar, en, code=400):
        """المُنشئ — يخزّن رسالة الخطأ بالعربي والإنجليزي وكود الحالة."""
        super().__init__(en)
        self.ar, self.en, self.code = ar, en, code


def log_wallet(con, user_id, kind, points, note):
    """تسجيل حركة المحفظة — يكتب في السجل النقاط والرصيد بعد كل حركة."""
    u = con.execute("SELECT balance, held FROM users WHERE id=?", (user_id,)).fetchone()
    con.execute("INSERT INTO wallet_log (user_id, kind, points, balance_after, held_after, note, created_at) VALUES (?,?,?,?,?,?,?)",
                (user_id, kind, points, u["balance"], u["held"], note, now()))


def credit(con, user_id, points, note):
    """شحن — يضيف نقاط لرصيد العميل."""
    con.execute("UPDATE users SET balance = balance + ? WHERE id=?", (points, user_id))
    log_wallet(con, user_id, "TOPUP", points, note)


def hold(con, user, points, note):
    """حجز نقاط — يحجز نقاط لطلب (المتاح لازم يكفي) من غير ما يخصمها."""
    if user["balance"] - user["held"] < points:
        missing = points - (user["balance"] - user["held"])
        raise Fail(f"رصيدك المتاح غير كافٍ. تحتاج {points} نقطة وينقصك {missing}. اشحن محفظتك أولاً.",
                   f"Not enough available points. You need {points} and are missing {missing}. Please top up your wallet.", 402)
    con.execute("UPDATE users SET held = held + ? WHERE id=?", (points, user["id"]))
    log_wallet(con, user["id"], "HOLD", points, note)


def release(con, user_id, points, note):
    """تحرير — يرجّع النقاط المحجوزة (رفض أو إلغاء أو انتهاء مهلة)."""
    con.execute("UPDATE users SET held = held - ? WHERE id=?", (points, user_id))
    log_wallet(con, user_id, "RELEASE", points, note)


def capture(con, user_id, points, note):
    """تحصيل — يخصم النقاط فعلياً بعد تأكيد الفندق."""
    con.execute("UPDATE users SET held = held - ?, balance = balance - ? WHERE id=?", (points, points, user_id))
    log_wallet(con, user_id, "CAPTURE", points, note)


def adjust_points(con, user_id, points, kind, note):
    """تعديل النقاط — الأدمن يزوّد (هدية) أو يخصم من رصيد مستخدم."""
    u = con.execute("SELECT balance, held FROM users WHERE id=?", (user_id,)).fetchone()
    if u is None:
        raise Fail("المستخدم غير موجود", "User not found", 404)
    if u["balance"] + points < u["held"]:
        raise Fail(f"مينفعش: الرصيد هيبقى أقل من النقاط المحجوزة ({u['held']})", f"Not allowed: the balance would drop below the held points ({u['held']})")
    con.execute("UPDATE users SET balance = balance + ? WHERE id=?", (points, user_id))
    log_wallet(con, user_id, kind, points, note)


def expire_old(con):
    """إنهاء القديم — الحجوزات اللي ما اتردّش عليها 24 ساعة بتنتهي ونقاطها ترجع."""
    limit = (datetime.now(timezone.utc) - timedelta(hours=HOLD_HOURS)).strftime("%Y-%m-%d %H:%M:%S")
    for b in con.execute("SELECT id, user_id, total_paid FROM bookings WHERE status='PENDING' AND created_at < ?", (limit,)).fetchall():
        con.execute("UPDATE bookings SET status='EXPIRED' WHERE id=?", (b["id"],))
        release(con, b["user_id"], b["total_paid"], f"booking #{b['id']} expired")


def decide_booking(con, user, booking_id, action):
    """قرار الحجز — يأكد أو يرفض (الأدمن في أي حجز، وصاحب الفندق في حجوزاته)."""
    b = con.execute("SELECT b.*, h.owner_id FROM bookings b JOIN hotels h ON h.id = b.hotel_id WHERE b.id=?", (booking_id,)).fetchone()
    if b is None or (user["role"] != "ADMIN" and b["owner_id"] != user["id"]):
        raise Fail("الحجز غير موجود", "Booking not found", 404)
    if b["status"] != "PENDING":
        raise Fail("تمت معالجة هذا الحجز بالفعل", "This booking was already processed", 409)
    if action == "confirm":
        capture(con, b["user_id"], b["total_paid"], f"booking #{b['id']} confirmed")
        con.execute("UPDATE bookings SET status='CONFIRMED' WHERE id=?", (b["id"],))
    else:
        release(con, b["user_id"], b["total_paid"], f"booking #{b['id']} rejected")
        con.execute("UPDATE bookings SET status='REJECTED' WHERE id=?", (b["id"],))
