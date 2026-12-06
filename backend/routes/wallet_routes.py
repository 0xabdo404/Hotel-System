"""محفظة العميل: الرصيد وطرق الدفع وطلبات الشحن."""

from flask import jsonify

from ..config import PACKAGES, PAYMENT_MODE, PAY_INTL_DETAILS, PAY_INTL_NAME, PAY_ORANGE_NUMBER, PAY_VODAFONE_NUMBER
from ..database import db, get_setting, now, write_tx
from ..wallet import Fail, credit
from ..web import app, body, current_user, user_json


def payment_methods(con):
    """طرق الدفع — الطرق اللي بياناتها موجودة بس (الفاضية بتختفي)."""
    items = [("orange", "Orange Cash", get_setting(con, "pay_orange", PAY_ORANGE_NUMBER), "EGP"),
             ("vodafone", "Vodafone Cash", get_setting(con, "pay_vodafone", PAY_VODAFONE_NUMBER), "EGP"),
             ("intl", get_setting(con, "pay_intl_name", PAY_INTL_NAME) or "International wallet", get_setting(con, "pay_intl_details", PAY_INTL_DETAILS), "USD")]
    return [{"id": i, "name": n, "details": d.strip(), "currency": c} for i, n, d, c in items if d and d.strip()]


# ---------------------- المحفظة ----------------------
@app.get("/api/payment-methods")
def get_payment_methods():
    """عرض طرق الدفع — يرجّع الطرق المتاحة للعميل."""
    with db() as con:
        return jsonify({"methods": payment_methods(con), "demo": PAYMENT_MODE == "demo"})


@app.get("/api/wallet")
def wallet():
    """المحفظة — رصيد العميل وسجل حركاته وطلبات شحنه."""
    with db() as con:
        user = current_user(con, "CUSTOMER")
        log = con.execute("SELECT * FROM wallet_log WHERE user_id=? ORDER BY id DESC LIMIT 30", (user["id"],)).fetchall()
        topups = con.execute("SELECT * FROM topups WHERE user_id=? ORDER BY id DESC LIMIT 20", (user["id"],)).fetchall()
    return jsonify({"user": user_json(user), "log": [dict(r) for r in log], "topups": [dict(r) for r in topups]})


@app.post("/api/wallet/topup")
def topup():
    """طلب شحن — العميل يختار باقة وطريقة دفع ويبعت رقم التحويل."""
    d = body()
    name = d.get("package")
    package = PACKAGES.get(name)
    if package is None:
        raise Fail("باقة غير معروفة", "Unknown package")
    method, reference = (d.get("method") or "").strip(), (d.get("reference") or "").strip()
    with write_tx() as con:
        user = current_user(con, "CUSTOMER")
        if PAYMENT_MODE != "demo":
            if method not in {m["id"] for m in payment_methods(con)}:
                raise Fail("اختر طريقة دفع متاحة", "Choose an available payment method")
            if len(reference) < 4:
                raise Fail("اكتب رقم عملية التحويل (أو آخر 4 أرقام من رقم المحفظة اللي حوّلت منها)", "Enter the transfer reference (or the last 4 digits of the sending wallet)")
        status = "CONFIRMED" if PAYMENT_MODE == "demo" else "PENDING"
        con.execute("INSERT INTO topups (user_id, package, points, usd, status, created_at, method, reference) VALUES (?,?,?,?,?,?,?,?)",
                    (user["id"], name, package["points"], package["usd"], status, now(), method or None, reference[:80] or None))
        if status == "CONFIRMED":
            credit(con, user["id"], package["points"], f"top-up {name}")
    return jsonify({"status": status}), 201
