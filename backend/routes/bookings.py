"""حجوزات العميل: إنشاء، عرض، وإلغاء."""

from datetime import date

from flask import jsonify

from ..database import calc_fees, now, write_tx
from ..wallet import Fail, expire_old, hold, release
from ..web import BOOKING_SELECT, app, body, booking_json, current_user, whole


# ---------------------- الحجز ----------------------

@app.post("/api/bookings")
def create_booking():
    """إنشاء حجز — يتحقق من البيانات ويحجز النقاط ويسجّل الطلب PENDING."""
    d = body()
    with write_tx() as con:
        user = current_user(con, "CUSTOMER")
        expire_old(con)
        try:
            check_in, check_out = date.fromisoformat(d.get("check_in", "")), date.fromisoformat(d.get("check_out", ""))
        except (ValueError, TypeError):
            raise Fail("تواريخ الحجز غير صحيحة", "Booking dates are missing or invalid") from None
        if check_in < date.today() or check_out <= check_in or (check_out - check_in).days > 60:
            raise Fail("التواريخ غير صحيحة: الوصول من اليوم، والمغادرة بعده، وبحد أقصى 60 ليلة",
                       "Invalid dates: check-in from today, check-out after it, maximum 60 nights")
        guests = whole(d.get("guests", 1), 1, 10, "عدد الضيوف من 1 إلى 10", "Guests must be between 1 and 10")
        guest_name, guest_phone = (d.get("guest_name") or "").strip(), (d.get("guest_phone") or "").strip()
        if len(guest_name) < 2 or len(guest_phone) < 5:
            raise Fail("اكتب اسم الضيف ورقم تليفونه", "Enter the guest name and phone number")
        hotel = con.execute("SELECT id, price_points FROM hotels WHERE id=?", (d.get("hotel_id"),)).fetchone()
        if hotel is None or not hotel["price_points"]:
            raise Fail("هذا الفندق غير متاح للحجز المباشر حالياً", "This hotel is not available for direct booking yet")
        nights = (check_out - check_in).days
        fees = calc_fees(hotel["price_points"], nights)
        hold(con, user, fees["total_paid"], f"hold for hotel #{hotel['id']}")
        cur = con.execute(
            "INSERT INTO bookings (user_id, hotel_id, guest_name, guest_phone, guests, check_in, check_out, nights, price_per_night, "
            "subtotal, customer_fee, hotel_fee, total_paid, hotel_gets, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (user["id"], hotel["id"], guest_name[:120], guest_phone[:40], guests, check_in.isoformat(), check_out.isoformat(), nights,
             hotel["price_points"], fees["subtotal"], fees["customer_fee"], fees["hotel_fee"], fees["total_paid"], fees["hotel_gets"], now()))
        b = con.execute(BOOKING_SELECT + "WHERE b.id=?", (cur.lastrowid,)).fetchone()
    return jsonify({"id": cur.lastrowid, "nights": nights, **fees, "status": "PENDING"}), 201


@app.get("/api/my-bookings")
def my_bookings():
    """حجوزاتي — حجوزات العميل الأحدث أولاً."""
    with write_tx() as con:
        user = current_user(con, "CUSTOMER")
        expire_old(con)
        rows = con.execute(BOOKING_SELECT + "WHERE b.user_id=? ORDER BY b.id DESC", (user["id"],)).fetchall()
    return jsonify([booking_json(r, "customer") for r in rows])


@app.post("/api/bookings/<int:booking_id>/cancel")
def cancel_booking(booking_id):
    """إلغاء حجز — العميل يلغي طلبه طالما PENDING والنقاط ترجع."""
    with write_tx() as con:
        user = current_user(con, "CUSTOMER")
        b = con.execute("SELECT * FROM bookings WHERE id=? AND user_id=? AND status='PENDING'", (booking_id, user["id"])).fetchone()
        if b is None:
            raise Fail("لا يمكن إلغاء هذا الحجز", "This booking cannot be cancelled", 409)
        con.execute("UPDATE bookings SET status='CANCELLED' WHERE id=?", (booking_id,))
        release(con, user["id"], b["total_paid"], f"booking #{booking_id} cancelled")
    return jsonify({"ok": True})
