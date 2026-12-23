"""صفحات الفنادق: الرئيسية، المدن والفلاتر (meta)، قائمة الفنادق، وتفاصيل فندق."""

import json
import urllib.parse

from flask import jsonify, request, send_from_directory

from ..ai_hooks import similar_hotels
from ..chat_rules.dictionaries import AMENITIES, CITY_AR
from ..config import CONTACT_PHONE, CUSTOMER_FEE_PCT, EGP_PER_POINT, HOLD_HOURS, HOTEL_FEE_PCT, PACKAGES, PAGE_SIZE, PAYMENT_MODE
from ..database import db
from ..wallet import Fail
from ..web import app, hotel_card, search_hotels


@app.get("/")
def home():
    """الرئيسية — يرجّع صفحة الواجهة."""
    return send_from_directory(app.static_folder, "index.html")


# ---------------------- الفنادق ----------------------
@app.get("/api/meta")
def meta():
    """بيانات عامة — المدن والمرافق والباقات والعمولات في طلب واحد."""
    with db() as con:
        cities = [{"name": r[0], "ar": CITY_AR.get(r[0], r[0]), "count": r[1]} for r in
                  con.execute("SELECT city, COUNT(*) FROM hotels GROUP BY city ORDER BY COUNT(*) DESC, city")]
    return jsonify({"cities": cities, "amenities": [{"key": k, "en": en, "ar": ar} for k, en, ar, _ in AMENITIES],
                    "packages": [{"id": k, **v, "egp": v["points"] * EGP_PER_POINT} for k, v in PACKAGES.items()],
                    "fees": {"customer": CUSTOMER_FEE_PCT, "hotel": HOTEL_FEE_PCT}, "egp_per_point": EGP_PER_POINT,
                    "payment_mode": PAYMENT_MODE, "hold_hours": HOLD_HOURS,
                    "contact": {"phone": CONTACT_PHONE}})


@app.get("/api/hotels")
def hotels_list():
    """قايمة الفنادق — بحث وفلترة وترتيب وصفحات."""
    q = request.args
    f = {"city": q.get("city"), "q": (q.get("q") or "").strip()[:100], "min_stars": q.get("min_stars"),
         "min_rating": q.get("min_rating"), "min_points": q.get("min_points"), "max_points": q.get("max_points"), "amenities": q.getlist("amenity")[:6]}
    try:
        page = max(1, int(q.get("page", 1)))
        with db() as con:
            rows, total = search_hotels(con, f, q.get("sort", "price"), page)
    except ValueError:
        raise Fail("قيمة فلتر غير صحيحة", "Invalid filter value") from None
    return jsonify({"total": total, "page": page, "pages": max(1, -(-total // PAGE_SIZE)), "hotels": [hotel_card(r) for r in rows]})


@app.get("/api/hotels/<int:hotel_id>")
def hotel_detail(hotel_id):
    """تفاصيل فندق — بياناته وأقرب 6 فنادق مشابهة وروابط الخرائط."""
    with db() as con:
        r = con.execute("SELECT * FROM hotels WHERE id=?", (hotel_id,)).fetchone()
        if r is None:
            raise Fail("الفندق غير موجود", "Hotel not found", 404)
        sims = similar_hotels(con, hotel_id)
        found = {x["id"]: x for x in con.execute(f"SELECT * FROM hotels WHERE id IN ({','.join('?' * len(sims))})", [s[0] for s in sims])} if sims else {}
    query = urllib.parse.quote_plus(", ".join(x for x in (r["name"], r["address"], r["city"], "Egypt") if x))
    return jsonify({**hotel_card(r), "address": r["address"], "description": r["description"], "room_type": r["room_type"],
                    "amenities": json.loads(r["amenities"]),
                    "similar": [{**hotel_card(found[i]), "also_booked": together} for i, _, together in sims if i in found],
                    "maps": {"embed": f"https://maps.google.com/maps?q={query}&output=embed",
                             "open": f"https://www.google.com/maps/search/?api=1&query={query}",
                             "directions": f"https://www.google.com/maps/dir/?api=1&destination={query}"}})
