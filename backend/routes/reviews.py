"""رأي العميل على الفندق اللي حجزه: من 1 إلى 5 نجوم وتعليق."""

from datetime import date

from flask import jsonify

from ..config import REVIEW_AFTER_CHECKOUT
from ..database import db, now, recalc_rating, write_tx
from ..wallet import Fail
from ..web import app, body, current_user, whole


@app.post("/api/reviews")
def post_review():
    """إرسال تقييم — تقييم واحد (1 إلى 5) لكل حجز مؤكد، ويتحدّث تقييم الفندق."""
    d = body()
    stars = whole(d.get("stars"), 1, 5, "التقييم من 1 إلى 5 نجوم فقط", "The rating must be from 1 to 5 stars")
    comment = (d.get("comment") or "").strip()[:1000]
    with write_tx() as con:
        user = current_user(con, "CUSTOMER")
        b = con.execute("SELECT * FROM bookings WHERE id=? AND user_id=? AND status='CONFIRMED'", (d.get("booking_id"), user["id"])).fetchone()
        if b is None:
            raise Fail("تقدر تقيّم الحجوزات المؤكدة بس", "You can only review confirmed bookings", 404)
        if REVIEW_AFTER_CHECKOUT and b["check_out"] > date.today().isoformat():
            raise Fail("تقدر تقيّم بعد تاريخ المغادرة", "You can review after the check-out date", 409)
        if con.execute("SELECT 1 FROM reviews WHERE booking_id=?", (b["id"],)).fetchone():
            con.execute("UPDATE reviews SET stars=?, comment=?, updated_at=? WHERE booking_id=?", (stars, comment, now(), b["id"]))
        else:
            con.execute("INSERT INTO reviews (booking_id, user_id, hotel_id, stars, comment, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                        (b["id"], user["id"], b["hotel_id"], stars, comment, now(), now()))
        recalc_rating(con, b["hotel_id"])
        rating = con.execute("SELECT rating FROM hotels WHERE id=?", (b["hotel_id"],)).fetchone()[0]
    return jsonify({"ok": True, "rating": rating}), 201


@app.get("/api/hotels/<int:hotel_id>/reviews")
def hotel_reviews(hotel_id):
    """آراء الفندق — آخر آراء العملاء ومتوسطها."""
    with db() as con:
        rows = con.execute("SELECT r.stars, r.comment, r.updated_at, u.name FROM reviews r JOIN users u ON u.id = r.user_id "
                           "WHERE r.hotel_id=? ORDER BY r.id DESC LIMIT 30", (hotel_id,)).fetchall()
        n, avg = con.execute("SELECT COUNT(*), AVG(stars) FROM reviews WHERE hotel_id=?", (hotel_id,)).fetchone()
    def short(name):
        """اختصار الاسم — يعرض الاسم الأول وحرف من الثاني بس."""
        parts = name.split()
        return parts[0] + (f" {parts[1][0]}." if len(parts) > 1 else "")
    return jsonify({"count": n, "avg": round(avg, 1) if avg else None,
                    "items": [{"name": short(r["name"]), "stars": r["stars"], "comment": r["comment"], "date": r["updated_at"][:10]} for r in rows]})
