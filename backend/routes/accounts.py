"""الحسابات: تسجيل، دخول، وبيانات المستخدم."""

import re
import sqlite3

from flask import jsonify

from ..database import create_user, db, hash_password, write_tx
from ..wallet import Fail
from ..web import app, body, current_user, signer, user_json


# ---------------------- الحسابات ----------------------
@app.post("/api/register")
def register():
    """التسجيل — ينشئ حساب عميل أو صاحب فندق ويرجّع توكن الدخول."""
    d = body()
    email, name, password = (d.get("email") or "").strip().lower(), (d.get("name") or "").strip(), d.get("password") or ""
    role = "OWNER" if d.get("role") == "OWNER" else "CUSTOMER"
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise Fail("البريد الإلكتروني غير صحيح", "Invalid email address")
    if len(name) < 2:
        raise Fail("اكتب اسمك", "Enter your name")
    if len(password) < 8:
        raise Fail("كلمة السر لا تقل عن 8 أحرف", "Password must be at least 8 characters")
    try:
        with write_tx() as con:
            user_id = create_user(con, email, password, name[:120], role, (d.get("phone") or "").strip()[:40])
            user = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    except sqlite3.IntegrityError:
        raise Fail("هذا البريد مسجّل بالفعل", "This email is already registered", 409) from None
    return jsonify({"token": signer.dumps(user_id), "user": user_json(user)})


@app.post("/api/login")
def login():
    """تسجيل الدخول — يقارن بصمة كلمة السر ويرجّع توكن لو صح."""
    d = body()
    with db() as con:
        user = con.execute("SELECT * FROM users WHERE email=?", ((d.get("email") or "").strip().lower(),)).fetchone()
    if user is None or hash_password(d.get("password") or "", user["salt"]) != user["password_hash"]:
        raise Fail("البريد أو كلمة السر غير صحيحة", "Wrong email or password", 401)
    if user["blocked"]:
        raise Fail("الحساب ده موقوف. تواصل مع الدعم.", "This account is blocked. Contact support.", 403)
    return jsonify({"token": signer.dumps(user["id"]), "user": user_json(user)})


@app.get("/api/me")
def me():
    """أنا — يرجّع بيانات المستخدم الحالي."""
    with db() as con:
        return jsonify(user_json(current_user(con)))
