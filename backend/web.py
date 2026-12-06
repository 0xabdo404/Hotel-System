"""تطبيق Flask وأدوات مشتركة بين الصفحات: اللغة، الأخطاء، المستخدم الحالي، كارت الفندق، والبحث بالفلاتر."""

import json
from datetime import date

from flask import Flask, jsonify, request
from itsdangerous import BadSignature, URLSafeTimedSerializer

from .config import ADMIN_EMAIL, ADMIN_PERMS, LOGIN_HOURS, PAGE_SIZE, REVIEW_AFTER_CHECKOUT, ROOT, SECRET_KEY
from .wallet import Fail


app = Flask(__name__, static_folder=str(ROOT / "frontend"), static_url_path="")
signer = URLSafeTimedSerializer(SECRET_KEY, salt="inbook-login")  # بيوقّع توكن الدخول


def lang():
    """اللغة — يقرا لغة المستخدم من ترويسة الطلب."""
    return "ar" if request.headers.get("X-Lang", "ar") == "ar" else "en"


def say(ar, en):
    """قول — يرجّع الرسالة بالعربي أو الإنجليزي حسب لغة المستخدم."""
    return ar if lang() == "ar" else en


@app.errorhandler(Fail)
def handle_fail(e):
    """معالجة الخطأ — يحوّل أي Fail لرد JSON فيه رسالة الخطأ وكود الحالة."""
    return jsonify({"error": say(e.ar, e.en)}), e.code


def body():
    """جسم الطلب — يرجّع JSON الطلب أو قاموس فاضي."""
    return request.get_json(silent=True) or {}


def whole(value, low, high, ar, en):
    """رقم صحيح — يتأكد إن القيمة رقم صحيح بين حدّين أو يرمي خطأ واضح."""
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise Fail(ar, en) from None
    if not low <= value <= high:
        raise Fail(ar, en)
    return value


def current_user(con, *roles):
    """المستخدم الحالي — يقرا التوكن ويتأكد من الصلاحية والدور وإن الحساب مش موقوف."""
    token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    try:
        user_id = signer.loads(token, max_age=LOGIN_HOURS * 3600)
    except BadSignature:
        raise Fail("سجّل الدخول أولاً", "Please sign in first", 401) from None
    user = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if user is None:
        raise Fail("سجّل الدخول أولاً", "Please sign in first", 401)
    if user["blocked"]:
        raise Fail("الحساب ده موقوف. تواصل مع الدعم.", "This account is blocked. Contact support.", 403)
    if roles and user["role"] not in roles:
        raise Fail("ليست لديك صلاحية لهذه العملية", "You do not have permission", 403)
    return user


def is_super(u):
    """هل أدمن رئيسي؟ — الأدمن اللي إيميله في الإعدادات بياخد كل الصلاحيات."""
    return u["role"] == "ADMIN" and u["email"] == ADMIN_EMAIL


def perms_of(u):
    """صلاحيات المستخدم — قايمة صلاحيات الأدمن (كلها للرئيسي)."""
    if u["role"] != "ADMIN":
        return []
    if is_super(u):
        return list(ADMIN_PERMS)
    try:
        return [p for p in json.loads(u["perms"] or "[]") if p in ADMIN_PERMS]
    except ValueError:
        return []


def need_perm(con, *perms):
    """يلزم صلاحية — يتأكد إن المستخدم أدمن وعنده واحدة من الصلاحيات المطلوبة."""
    user = current_user(con, "ADMIN")
    if not any(p in perms_of(user) for p in perms):
        raise Fail(f"ليست لديك صلاحية ({ADMIN_PERMS[perms[0]]})", f"You do not have the permission: {perms[0]}", 403)
    return user


def user_json(u):
    """المستخدم كـ JSON — شكل بيانات المستخدم اللي بتروح للواجهة."""
    out = {"name": u["name"], "email": u["email"], "role": u["role"], "balance": u["balance"], "held": u["held"],
           "available": u["balance"] - u["held"]}
    if u["role"] == "ADMIN":
        out["perms"], out["is_super"] = perms_of(u), is_super(u)
    return out


def like(text):
    """نص LIKE — يجهّز نص البحث ويعطّل الرموز الخاصة % و _."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def hotel_card(r):
    """كارت الفندق — يحوّل صف الفندق لشكل مختصر للقوائم."""
    amenities = json.loads(r["amenities"])
    return {"id": r["id"], "name": r["name"], "city": r["city"], "stars": r["stars"], "rating": r["rating"],
            "rating_count": r["rating_count"], "distance_km": r["distance_km"], "price_points": r["price_points"],
            "other_price_egp": r["other_price_egp"], "image": r["image"], "amenities": amenities[:4],
            "owner_managed": r["owner_id"] is not None}


def search_hotels(con, f, sort="price", page=1, per_page=PAGE_SIZE, best_first=None):
    """بحث الفنادق — يطبّق الفلاتر والترتيب والصفحات ويرجّع (الصفوف، العدد الكلي)."""
    where, args = ["1=1"], []
    if f.get("city"):
        where.append("city = ?"); args.append(f["city"])
    if f.get("q"):
        where.append("name LIKE ? ESCAPE '\\'"); args.append(like(f["q"]))
    if f.get("min_stars"):
        where.append("stars >= ?"); args.append(int(f["min_stars"]))
    if f.get("min_rating"):
        where.append("rating >= ?"); args.append(float(f["min_rating"]))
    if f.get("min_points"):
        where.append("price_points >= ?"); args.append(int(f["min_points"]))
    if f.get("max_points"):
        where.append("price_points <= ?"); args.append(int(f["max_points"]))   # الفندق بدون سعر مش بيظهر هنا
    for key in f.get("amenities", []):
        where.append("(amenities LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\')"); args += [like(key), like(key)]  # المرافق + الوصف (فيه "Breakfast included")
    condition = " AND ".join(where)
    # best = الأحسن أولاً (للشات): تقييم مظبوط بعدد التقييمات (فندق 10/10 بتقييمين مش أحسن من 9 بـ 500 تقييم)، وبعدين الأقرب لميزانية العميل
    smooth = "(COALESCE(rating, 0) * COALESCE(rating_count, 0) + 7.5 * 20) / (COALESCE(rating_count, 0) + 20)"
    order = {"best": f"price_points IS NULL, rating IS NULL, {smooth} DESC, price_points DESC",     # اللي ملوش سعر (مش متاح للحجز) في الآخر
             "price": "price_points IS NULL, price_points, rating DESC", "rating": "rating IS NULL, rating DESC, rating_count DESC",
             "distance": "distance_km IS NULL, distance_km", "reviews": "rating_count DESC"}.get(sort, "price_points IS NULL, price_points")
    start = (page - 1) * per_page
    if not best_first:
        total = con.execute(f"SELECT COUNT(*) FROM hotels WHERE {condition}", args).fetchone()[0]
        rows = con.execute(f"SELECT * FROM hotels WHERE {condition} ORDER BY {order}, id LIMIT ? OFFSET ?", args + [per_page, start]).fetchall()
        return rows, total
    # الشات: نجيب أرقام الفنادق المطابقة، نرتّبها بقرب وصف المستخدم (الموديل)، ثم نجيب الصفحة المطلوبة
    ids = [r[0] for r in con.execute(f"SELECT id FROM hotels WHERE {condition} ORDER BY {order}, id", args)]
    rank = {hotel_id: i for i, hotel_id in enumerate(best_first)}
    ids.sort(key=lambda i: rank.get(i, len(rank)))
    page_ids = ids[start:start + per_page]
    found = {r["id"]: r for r in con.execute(f"SELECT * FROM hotels WHERE id IN ({','.join('?' * len(page_ids))})", page_ids)} if page_ids else {}
    return [found[i] for i in page_ids], len(ids)


BOOKING_SELECT = ("SELECT b.*, h.name AS hotel_name, h.city, h.owner_id, h.address AS hotel_address, h.price_points AS hotel_price, "
                  "u.name AS customer_name, u.email AS customer_email, u.phone AS customer_phone, "
                  "ou.name AS owner_name, ou.email AS owner_email, ou.phone AS owner_phone, "
                  "rv.stars AS review_stars, rv.comment AS review_comment "
                  "FROM bookings b JOIN hotels h ON h.id = b.hotel_id JOIN users u ON u.id = b.user_id "
                  "LEFT JOIN users ou ON ou.id = h.owner_id LEFT JOIN reviews rv ON rv.booking_id = b.id ")


def booking_json(b, who):
    """الحجز كـ JSON — يجهّز الحجز للعرض ويخفي بيانات الاتصال عن غير الأدمن."""
    d = dict(b)
    if who != "admin":
        for k in ("owner_email", "owner_phone", "owner_name", "customer_email", "customer_phone", "hotel_price"):
            d.pop(k, None)
    if who == "customer":
        d["can_review"] = d["status"] == "CONFIRMED" and (not REVIEW_AFTER_CHECKOUT or d["check_out"] <= date.today().isoformat())
    return d
