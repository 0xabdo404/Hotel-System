"""لوحة الأدمن: الأرباح والمستخدمين والنقاط والأدمنز والصلاحيات وإعدادات الدفع."""

import json
import math
import re
import secrets

from flask import jsonify, request

from ..ai_hooks import build_model
from ..config import ADMIN_PERMS, EGP_PER_POINT, PAY_INTL_DETAILS, PAY_INTL_NAME, PAY_ORANGE_NUMBER, PAY_VODAFONE_NUMBER, PURGE_IMPORTED_AT
from ..database import create_user, db, get_setting, hash_password, set_setting, write_tx
from ..wallet import Fail, adjust_points, credit, decide_booking, expire_old
from ..web import BOOKING_SELECT, app, body, booking_json, current_user, is_super, like, need_perm, perms_of


def pub_user(r):
    """بيانات المستخدم للأدمن — الشكل اللي بيظهر في قايمة المستخدمين."""
    return {"id": r["id"], "name": r["name"], "email": r["email"], "phone": r["phone"], "role": r["role"], "balance": r["balance"], "held": r["held"],
            "available": r["balance"] - r["held"], "blocked": bool(r["blocked"]), "created_at": r["created_at"], "is_super": is_super(r)}


def clean_perms(raw):
    """تنظيف الصلاحيات — يبقي الصلاحيات المعروفة بس."""
    return [p for p in (raw or []) if p in ADMIN_PERMS]


# ---------------------- نظرة عامة ----------------------
@app.get("/api/admin/overview")
def admin_overview():
    """نظرة الأدمن العامة — الأرباح والأعداد وطلبات الشحن والحجوزات."""
    with write_tx() as con:
        me = current_user(con, "ADMIN")
        expire_old(con)
        revenue = con.execute("SELECT COALESCE(SUM(customer_fee + hotel_fee),0) FROM bookings WHERE status='CONFIRMED'").fetchone()[0]
        topups = con.execute("SELECT t.*, u.name, u.email FROM topups t JOIN users u ON u.id=t.user_id ORDER BY (t.status='PENDING') DESC, t.id DESC LIMIT 50").fetchall()
        bookings = con.execute(BOOKING_SELECT + "ORDER BY (b.status='PENDING') DESC, b.id DESC LIMIT 100").fetchall()
        counts = {"hotels": con.execute("SELECT COUNT(*) FROM hotels").fetchone()[0], "users": con.execute("SELECT COUNT(*) FROM users").fetchone()[0],
                  "owners": con.execute("SELECT COUNT(*) FROM users WHERE role='OWNER'").fetchone()[0],
                  "owner_hotels": con.execute("SELECT COUNT(*) FROM hotels WHERE source='OWNER'").fetchone()[0]}
    return jsonify({"revenue_points": revenue, "revenue_egp": revenue * EGP_PER_POINT, "counts": counts,
                    "perms": perms_of(me), "is_super": is_super(me), "all_perms": ADMIN_PERMS, "purge_at": PURGE_IMPORTED_AT,
                    "topups": [dict(r) for r in topups], "bookings": [booking_json(r, "admin") for r in bookings]})


@app.post("/api/admin/topups/<int:topup_id>/<action>")
def admin_topup(topup_id, action):
    """قرار الشحن — الأدمن يأكد أو يرفض طلب شحن."""
    if action not in ("confirm", "reject"):
        raise Fail("إجراء غير معروف", "Unknown action", 404)
    with write_tx() as con:
        need_perm(con, "topups")
        t = con.execute("SELECT * FROM topups WHERE id=? AND status='PENDING'", (topup_id,)).fetchone()
        if t is None:
            raise Fail("تمت معالجة هذا الطلب بالفعل", "This request was already processed", 409)
        con.execute("UPDATE topups SET status=? WHERE id=?", ("CONFIRMED" if action == "confirm" else "REJECTED", topup_id))
        if action == "confirm":
            credit(con, t["user_id"], t["points"], f"top-up {t['package']}")
    return jsonify({"ok": True})


@app.post("/api/admin/bookings/<int:booking_id>/<action>")
def admin_decide(booking_id, action):
    """قرار الحجز — الأدمن يأكد أو يرفض حجز."""
    if action not in ("confirm", "reject"):
        raise Fail("إجراء غير معروف", "Unknown action", 404)
    with write_tx() as con:
        decide_booking(con, need_perm(con, "bookings"), booking_id, action)
    return jsonify({"ok": True})


# ---------------------- المستخدمين ----------------------
@app.get("/api/admin/users")
def admin_users():
    """المستخدمين — قايمة كل الناس مع بحث وفلتر بالدور."""
    q, role = (request.args.get("q") or "").strip(), (request.args.get("role") or "").strip().upper()
    page = max(1, int(request.args.get("page", 1) or 1))
    where, args = [], []
    if q:
        where.append("(u.name LIKE ? ESCAPE '\\' OR u.email LIKE ? ESCAPE '\\' OR u.phone LIKE ? ESCAPE '\\')")
        args += [like(q)] * 3
    if role in ("CUSTOMER", "OWNER", "ADMIN"):
        where.append("u.role=?"); args.append(role)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    with db() as con:
        need_perm(con, "users", "points")
        total = con.execute(f"SELECT COUNT(*) FROM users u {clause}", args).fetchone()[0]
        rows = con.execute(f"SELECT u.*, (SELECT COUNT(*) FROM bookings b WHERE b.user_id=u.id) AS bookings_count, "
                           f"(SELECT COUNT(*) FROM hotels h WHERE h.owner_id=u.id) AS hotels_count FROM users u {clause} "
                           f"ORDER BY u.id DESC LIMIT 30 OFFSET ?", args + [(page - 1) * 30]).fetchall()
    return jsonify({"total": total, "page": page, "pages": max(1, math.ceil(total / 30)),
                    "users": [{**pub_user(r), "bookings_count": r["bookings_count"], "hotels_count": r["hotels_count"]} for r in rows]})


@app.get("/api/admin/users/<int:user_id>")
def admin_user_detail(user_id):
    """تفاصيل مستخدم — رصيده وسجله وحجوزاته وطلبات شحنه وفنادقه."""
    with db() as con:
        need_perm(con, "users", "points")
        u = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if u is None:
            raise Fail("المستخدم غير موجود", "User not found", 404)
        log = con.execute("SELECT * FROM wallet_log WHERE user_id=? ORDER BY id DESC LIMIT 30", (user_id,)).fetchall()
        bookings = con.execute(BOOKING_SELECT + "WHERE b.user_id=? ORDER BY b.id DESC LIMIT 20", (user_id,)).fetchall()
        topups = con.execute("SELECT * FROM topups WHERE user_id=? ORDER BY id DESC LIMIT 20", (user_id,)).fetchall()
        hotels = con.execute("SELECT id, name, city, price_points FROM hotels WHERE owner_id=?", (user_id,)).fetchall()
    return jsonify({"user": pub_user(u), "log": [dict(r) for r in log], "bookings": [booking_json(r, "admin") for r in bookings],
                    "topups": [dict(r) for r in topups], "hotels": [dict(r) for r in hotels]})


@app.post("/api/admin/points")
def admin_points():
    """تعديل النقاط — هدية أو زيادة أو خصم من رصيد أي مستخدم."""
    d = body()
    kind = "GIFT" if d.get("kind") == "GIFT" else "ADJUST"
    try:
        points = int(d.get("points"))
    except (TypeError, ValueError):
        raise Fail("اكتب عدد النقاط", "Enter the number of points") from None
    if points == 0 or abs(points) > 1_000_000:
        raise Fail("عدد النقاط غير صحيح", "Invalid number of points")
    if kind == "GIFT" and points < 0:
        raise Fail("الهدية لازم تكون موجبة. للخصم استخدم تعديل", "A gift must be positive. Use an adjustment to deduct")
    note = (d.get("note") or "").strip()[:150]
    with write_tx() as con:
        admin = need_perm(con, "points")
        target = (con.execute("SELECT * FROM users WHERE id=?", (d.get("user_id"),)).fetchone() if d.get("user_id")
                  else con.execute("SELECT * FROM users WHERE email=?", ((d.get("email") or "").strip().lower(),)).fetchone())
        if target is None:
            raise Fail("المستخدم غير موجود", "User not found", 404)
        adjust_points(con, target["id"], points, kind, f"{note} (by {admin['email']})".strip())
        new = con.execute("SELECT balance, held FROM users WHERE id=?", (target["id"],)).fetchone()
    return jsonify({"ok": True, "balance": new["balance"], "available": new["balance"] - new["held"]})


@app.post("/api/admin/users/<int:user_id>/block")
def admin_block(user_id):
    """إيقاف حساب — يوقف المستخدم أو يرجّعه."""
    blocked = 1 if body().get("blocked") else 0
    with write_tx() as con:
        me = need_perm(con, "users")
        target = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if target is None:
            raise Fail("المستخدم غير موجود", "User not found", 404)
        if is_super(target) or target["id"] == me["id"]:
            raise Fail("مينفعش توقف الأدمن الرئيسي أو نفسك", "You cannot block the main admin or yourself")
        if target["role"] == "ADMIN" and not is_super(me):
            raise Fail("بس الأدمن الرئيسي يوقف أدمن", "Only the main admin can block an admin")
        con.execute("UPDATE users SET blocked=? WHERE id=?", (blocked, user_id))
    return jsonify({"ok": True, "blocked": bool(blocked)})


@app.post("/api/admin/users/<int:user_id>/role")
def admin_role(user_id):
    """تغيير الدور — يحوّل المستخدم بين عميل وصاحب فندق."""
    role = (body().get("role") or "").upper()
    if role not in ("CUSTOMER", "OWNER"):
        raise Fail("الدور لازم يكون عميل أو صاحب فندق (الأدمن بيتضاف من إدارة الأدمنز)", "Role must be CUSTOMER or OWNER (admins are managed separately)")
    with write_tx() as con:
        need_perm(con, "users")
        target = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if target is None or target["role"] == "ADMIN":
            raise Fail("المستخدم غير موجود أو أدمن", "User not found or is an admin", 404)
        con.execute("UPDATE users SET role=? WHERE id=?", (role, user_id))
    return jsonify({"ok": True})


@app.post("/api/admin/users/<int:user_id>/password")
def admin_password(user_id):
    """تغيير كلمة السر — الأدمن يحط كلمة سر جديدة لمستخدم."""
    password = body().get("password") or ""
    if len(password) < 8:
        raise Fail("كلمة السر 8 أحرف على الأقل", "Password must be at least 8 characters")
    with write_tx() as con:
        me = need_perm(con, "users")
        target = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if target is None:
            raise Fail("المستخدم غير موجود", "User not found", 404)
        if target["role"] == "ADMIN" and target["id"] != me["id"] and not is_super(me):
            raise Fail("بس الأدمن الرئيسي يغيّر كلمة سر أدمن", "Only the main admin can change an admin's password")
        salt = secrets.token_hex(16)
        con.execute("UPDATE users SET salt=?, password_hash=? WHERE id=?", (salt, hash_password(password, salt), user_id))
    return jsonify({"ok": True})


# ---------------------- الأدمنز والصلاحيات ----------------------
@app.get("/api/admin/admins")
def admin_list():
    """قايمة الأدمنز — كل الأدمنز مع صلاحياتهم."""
    with db() as con:
        need_perm(con, "admins")
        rows = con.execute("SELECT * FROM users WHERE role='ADMIN' ORDER BY id").fetchall()
    return jsonify({"all_perms": ADMIN_PERMS, "admins": [{**pub_user(r), "perms": perms_of(r)} for r in rows]})


@app.post("/api/admin/admins")
def admin_add():
    """إضافة أدمن — يحوّل حساب موجود لأدمن أو ينشئ واحد جديد بصلاحيات محددة."""
    d = body()
    email, perms = (d.get("email") or "").strip().lower(), clean_perms(d.get("perms"))
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise Fail("اكتب إيميل صحيح", "Enter a valid email")
    with write_tx() as con:
        need_perm(con, "admins")
        u = con.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if u is None:
            name, password = (d.get("name") or "").strip(), d.get("password") or ""
            if len(name) < 2 or len(password) < 8:
                raise Fail("الحساب مش موجود: اكتب اسم وكلمة سر (8 أحرف) لإنشائه", "No such account: enter a name and a password (8+ chars) to create it")
            user_id = create_user(con, email, password, name[:100], "ADMIN")
        else:
            user_id = u["id"]
            con.execute("UPDATE users SET role='ADMIN' WHERE id=?", (user_id,))
        con.execute("UPDATE users SET perms=? WHERE id=?", (json.dumps(perms), user_id))
    return jsonify({"ok": True, "id": user_id}), 201


@app.put("/api/admin/admins/<int:user_id>")
def admin_edit(user_id):
    """تعديل أدمن — يغيّر صلاحيات أدمن."""
    perms = clean_perms(body().get("perms"))
    with write_tx() as con:
        need_perm(con, "admins")
        u = con.execute("SELECT * FROM users WHERE id=? AND role='ADMIN'", (user_id,)).fetchone()
        if u is None:
            raise Fail("الأدمن غير موجود", "Admin not found", 404)
        if is_super(u):
            raise Fail("الأدمن الرئيسي بياخد كل الصلاحيات دايماً", "The main admin always has every permission")
        con.execute("UPDATE users SET perms=? WHERE id=?", (json.dumps(perms), user_id))
    return jsonify({"ok": True})


@app.delete("/api/admin/admins/<int:user_id>")
def admin_remove(user_id):
    """شيل أدمن — يرجّع الأدمن لعميل عادي."""
    with write_tx() as con:
        me = need_perm(con, "admins")
        u = con.execute("SELECT * FROM users WHERE id=? AND role='ADMIN'", (user_id,)).fetchone()
        if u is None:
            raise Fail("الأدمن غير موجود", "Admin not found", 404)
        if is_super(u) or u["id"] == me["id"]:
            raise Fail("مينفعش تشيل الأدمن الرئيسي أو نفسك", "You cannot remove the main admin or yourself")
        con.execute("UPDATE users SET role='CUSTOMER', perms='[]' WHERE id=?", (user_id,))
    return jsonify({"ok": True})


# ---------------------- إعدادات الدفع ----------------------
SETTING_KEYS = {"pay_orange": PAY_ORANGE_NUMBER, "pay_vodafone": PAY_VODAFONE_NUMBER, "pay_intl_name": PAY_INTL_NAME, "pay_intl_details": PAY_INTL_DETAILS}


@app.get("/api/admin/settings")
def admin_settings_get():
    """قراءة إعدادات الدفع — أرقام المحافظ الحالية."""
    with db() as con:
        need_perm(con, "payments")
        return jsonify({k: get_setting(con, k, default) for k, default in SETTING_KEYS.items()})


@app.post("/api/admin/settings")
def admin_settings_set():
    """حفظ إعدادات الدفع — يحدّث أرقام وبيانات المحافظ."""
    d = body()
    with write_tx() as con:
        need_perm(con, "payments")
        for key in SETTING_KEYS:
            if key in d:
                set_setting(con, key, str(d[key] or "").strip()[:300])
    return jsonify({"ok": True})


# ---------------------- الفنادق ----------------------
@app.delete("/api/admin/hotels/<int:hotel_id>")
def admin_delete_hotel(hotel_id):
    """مسح فندق — يمسحه لو مفيش عليه حجوزات."""
    with write_tx() as con:
        need_perm(con, "hotels")
        if con.execute("SELECT 1 FROM bookings WHERE hotel_id=?", (hotel_id,)).fetchone():
            raise Fail("الفندق ده عليه حجوزات فمينفعش يتمسح", "This hotel has bookings, so it cannot be deleted", 409)
        con.execute("DELETE FROM favorites WHERE hotel_id=?", (hotel_id,))
        con.execute("DELETE FROM reviews WHERE hotel_id=?", (hotel_id,))
        if not con.execute("DELETE FROM hotels WHERE id=?", (hotel_id,)).rowcount:
            raise Fail("الفندق غير موجود", "Hotel not found", 404)
    build_model()
    return jsonify({"ok": True})
