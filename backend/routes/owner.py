"""لوحة صاحب الفندق: فنادقه وطلبات الحجز."""

import json

from flask import jsonify

from ..ai_hooks import build_model, semantic
from ..config import EGP_PER_POINT
from ..database import maybe_purge, write_tx
from ..wallet import Fail, decide_booking, expire_old
from ..web import BOOKING_SELECT, app, body, booking_json, current_user, hotel_card, whole


def refresh_semantic():
    """تحديث بحث المعنى — يحدّثه في الخلفية بعد تغيير فندق."""
    try:
        semantic.refresh()
    except Exception:                                             # noqa: BLE001
        pass


# ---------------------- صاحب الفندق ----------------------
def hotel_fields(d):
    """حقول الفندق — يتحقق من البيانات اللي كتبها صاحب الفندق."""
    name, city = (d.get("name") or "").strip(), (d.get("city") or "").strip()
    if len(name) < 2 or len(city) < 2:
        raise Fail("اكتب اسم الفندق والمدينة", "Enter the hotel name and city")
    price = whole(d.get("price_points"), 1, 100000, "سعر الليلة بالنقاط من 1 إلى 100000", "Price must be between 1 and 100000 points")
    stars = whole(d["stars"], 1, 5, "النجوم من 1 إلى 5", "Stars must be 1 to 5") if d.get("stars") not in (None, "") else None
    amenities = [a.strip()[:60] for a in (d.get("amenities") or "").split(",") if a.strip()][:40]
    image = f"h{whole(d.get('image', 1), 1, 13, 'صورة غير صحيحة', 'Invalid image')}.jpg"
    return (name[:200], city[:80], (d.get("address") or "").strip()[:250], (d.get("description") or "").strip()[:3000], stars, price,
            (d.get("room_type") or "Standard Room").strip()[:100], json.dumps(amenities, ensure_ascii=False), image)


@app.get("/api/owner/overview")
def owner_overview():
    """نظرة صاحب الفندق — فنادقه وحجوزاتها وأرباحه."""
    with write_tx() as con:
        user = current_user(con, "OWNER")
        expire_old(con)
        hotels = con.execute("SELECT * FROM hotels WHERE owner_id=? ORDER BY id DESC", (user["id"],)).fetchall()
        bookings = con.execute(BOOKING_SELECT + "WHERE h.owner_id=? ORDER BY b.id DESC LIMIT 100", (user["id"],)).fetchall()
        earned = con.execute("SELECT COALESCE(SUM(b.hotel_gets),0) FROM bookings b JOIN hotels h ON h.id=b.hotel_id "
                             "WHERE h.owner_id=? AND b.status='CONFIRMED'", (user["id"],)).fetchone()[0]
    return jsonify({"hotels": [{**hotel_card(h), "description": h["description"], "address": h["address"], "room_type": h["room_type"],
                                "amenities": json.loads(h["amenities"]), "stars": h["stars"]} for h in hotels],
                    "bookings": [booking_json(b, "owner") for b in bookings], "earned_points": earned, "earned_egp": earned * EGP_PER_POINT})


@app.post("/api/owner/hotels")
def owner_add_hotel():
    """إضافة فندق — صاحب الفندق يضيف فندق جديد."""
    fields = hotel_fields(body())
    with write_tx() as con:
        user = current_user(con, "OWNER")
        cur = con.execute("INSERT INTO hotels (owner_id, name, city, address, description, stars, price_points, room_type, amenities, image, source) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?,'OWNER')", (user["id"], *fields))
        maybe_purge(con)                                          # لو فنادق الأونرز وصلت الرقم المحدد: نمسح الفنادق المستوردة القديمة (مرة واحدة)
    build_model()
    refresh_semantic()                                                 # الفندق الجديد يدخل التوصيات والشات
    return jsonify({"id": cur.lastrowid}), 201


@app.put("/api/owner/hotels/<int:hotel_id>")
def owner_edit_hotel(hotel_id):
    """تعديل فندق — صاحب الفندق يعدّل فندقه فقط."""
    fields = hotel_fields(body())
    with write_tx() as con:
        user = current_user(con, "OWNER")
        cur = con.execute("UPDATE hotels SET name=?, city=?, address=?, description=?, stars=?, price_points=?, room_type=?, "
                          "amenities=?, image=? WHERE id=? AND owner_id=?", (*fields, hotel_id, user["id"]))
        if not cur.rowcount:
            raise Fail("الفندق غير موجود", "Hotel not found", 404)
    build_model()
    refresh_semantic()
    return jsonify({"ok": True})


@app.post("/api/owner/bookings/<int:booking_id>/<action>")
def owner_decide(booking_id, action):
    """قرار صاحب الفندق — يأكد أو يرفض حجوزات فنادقه."""
    if action not in ("confirm", "reject"):
        raise Fail("إجراء غير معروف", "Unknown action", 404)
    with write_tx() as con:
        decide_booking(con, current_user(con, "OWNER"), booking_id, action)
    return jsonify({"ok": True})
