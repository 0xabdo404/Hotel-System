"""ذاكرة الحوار: رسالة المتابعة ("أرخص" / "أحسن تقييم") بتكمّل على فلاتر الطلب اللي فات."""

from .dictionaries import norm_ar
from .price import parse_price


# ---------------------- الشات: ترتيب، ذاكرة الحوار، أسباب الترشيح ----------------------
CONTEXT_KEYS = ("city", "cities", "min_stars", "min_rating", "min_points", "max_points", "amenities", "ref_price")
RESET_WORDS = ("من الاول", "ابدا من جديد", "بحث جديد", "انسي", "new search", "start over", "reset")
CHEAPER = ("ارخص", "اقل سعر", "سعر اقل", "اوفر", "cheaper", "less expensive", "lower price")
PRICIER = ("اغلي", "افخم", "فخم", "ارقي", "اعلي سعر", "more expensive", "luxury", "higher price", "fancier")
BETTER = ("احسن تقييم", "اعلي تقييم", "تقييم اعلي", "تقييم احسن", "better rated", "top rated", "higher rating", "best rated")


def clean_context(raw):
    """تنظيف السياق — ياخد آخر فلاتر الحوار من المتصفح ويقبل منها الأنواع الصحيحة بس."""
    if not isinstance(raw, dict):
        return {}
    out = {}
    try:
        for k in ("min_stars",):
            if raw.get(k): out[k] = int(raw[k])
        for k in ("min_points", "max_points", "ref_price"):
            if raw.get(k): out[k] = int(float(raw[k]))
        if raw.get("min_rating"): out["min_rating"] = float(raw["min_rating"])
        if isinstance(raw.get("city"), str): out["city"] = raw["city"][:80]
        if isinstance(raw.get("cities"), list): out["cities"] = [c[:80] for c in raw["cities"] if isinstance(c, str)][:6]
        if isinstance(raw.get("amenities"), list): out["amenities"] = [a[:60] for a in raw["amenities"] if isinstance(a, str)][:8]
    except (TypeError, ValueError):
        return {}
    return out


def apply_context(f, ctx, message):
    """تطبيق السياق — رسالة المتابعة ('أرخص'، 'أحسن تقييم') تكمّل على فلاتر الطلب السابق."""
    t = norm_ar(message)
    if not ctx or f["cities"] or any(w in t for w in RESET_WORDS):
        return False
    for k in ("min_stars", "min_rating", "min_points", "max_points"):
        if not f[k] and ctx.get(k):
            f[k] = ctx[k]
    f["cities"], f["city"] = list(ctx.get("cities") or []), ctx.get("city")
    f["amenities"] = list(dict.fromkeys((ctx.get("amenities") or []) + f["amenities"]))
    own_price = bool(parse_price(t)[0] or parse_price(t)[1])
    ref = ctx.get("ref_price") or ctx.get("max_points") or ctx.get("min_points")
    if not own_price and ref and any(w in t for w in CHEAPER):
        f["max_points"], f["min_points"] = max(1, int(ref * 0.8)), None
    elif not own_price and ref and any(w in t for w in PRICIER):
        f["min_points"], f["max_points"] = int(ref * 1.2), None
    if any(w in t for w in BETTER):
        f["min_rating"] = min(10, max(8.5, (ctx.get("min_rating") or 0) + 0.5))
    return True
