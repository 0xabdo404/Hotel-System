"""المفضلة: العميل يعمل لايك لفندق ويرجعله بعدين."""

from flask import jsonify

from ..database import db, now, write_tx
from ..wallet import Fail
from ..web import app, current_user, hotel_card


@app.get("/api/favorites")
def favorites_list():
    """قايمة المفضلة — فنادق العميل اللي عملها لايك."""
    with db() as con:
        user = current_user(con)
        rows = con.execute("SELECT h.* FROM favorites f JOIN hotels h ON h.id = f.hotel_id WHERE f.user_id=? ORDER BY f.created_at DESC", (user["id"],)).fetchall()
    return jsonify([hotel_card(h) for h in rows])


@app.get("/api/favorites/ids")
def favorites_ids():
    """أرقام المفضلة — أرقام الفنادق المفضلة بس (لتلوين القلب)."""
    with db() as con:
        user = current_user(con)
        return jsonify([r[0] for r in con.execute("SELECT hotel_id FROM favorites WHERE user_id=?", (user["id"],))])


@app.post("/api/favorites/<int:hotel_id>")
def favorite_toggle(hotel_id):
    """تبديل المفضلة — يضيف الفندق للمفضلة أو يشيله منها."""
    with write_tx() as con:
        user = current_user(con)
        if con.execute("SELECT 1 FROM hotels WHERE id=?", (hotel_id,)).fetchone() is None:
            raise Fail("الفندق غير موجود", "Hotel not found", 404)
        if con.execute("DELETE FROM favorites WHERE user_id=? AND hotel_id=?", (user["id"], hotel_id)).rowcount:
            return jsonify({"liked": False})
        con.execute("INSERT INTO favorites (user_id, hotel_id, created_at) VALUES (?,?,?)", (user["id"], hotel_id, now()))
    return jsonify({"liked": True})
