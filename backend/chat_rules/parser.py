"""محلل جملة الشات بالقواعد: بيطلّع المدن والنجوم والتقييم والسعر والمرافق من كلام المستخدم."""

import re

from .dictionaries import AMENITIES, CITY_ALIASES, CITY_AR, build_vocab, find_word, fix_spelling, has_word, norm_ar
from .price import parse_price


def parse_chat(message, cities):
    """تحليل رسالة الشات — يفهم الجملة بالقواعد ويرجّع الفلاتر (المدن، النجوم، التقييم، السعر، المرافق)."""
    t = " " + fix_spelling(norm_ar(message), build_vocab(cities)) + " "     # تصحيح إملائي بسيط قبل الفهم
    f = {"city": None, "cities": [], "min_stars": None, "min_rating": None, "min_points": None, "max_points": None, "amenities": []}

    # المدينة: كل المدن اللي اتذكرت بترتيب ظهورها في الجملة (الأولى هي الأساسية والباقي بدائل لو الأولى ملهاش نتايج)
    names = {norm_ar(c): c for c in cities}
    names.update({norm_ar(ar): en for en, ar in CITY_AR.items() if en in cities})
    names.update({norm_ar(a): c for a, c in CITY_ALIASES.items() if c in cities})
    found, masked = [], t
    for key in sorted(names, key=len, reverse=True):         # الأطول أولاً عشان "sharm el sheikh" قبل "sharm"
        m = find_word(masked, key)
        if m:
            found.append((m.start(), names[key]))
            masked = masked[:m.start()] + " " * (m.end() - m.start()) + masked[m.end():]   # نمسحها عشان ما تتعدّش مرتين
    order = []
    for _pos, city in sorted(found):
        if city not in order:
            order.append(city)
    f["cities"] = order
    f["city"] = order[0] if order else None

    # النجوم والتقييم: "5 stars" / "5 نجوم"  |  "rating 8" / "تقييم 8"
    m = re.search(r"(\d)\s*\+?\s*(?:stars?|نجوم|نجمه|نجمة)", t)
    if m and 1 <= int(m.group(1)) <= 5:
        f["min_stars"] = int(m.group(1))
    m = re.search(r"(?:rating|rated|تقييم)\s*(?:of|above|over|at least|اكتر من|فوق)?\s*(\d+(?:\.\d)?)", t)
    if m:
        value = float(m.group(1))
        f["min_rating"] = value * 2 if value <= 5 else min(value, 10)    # التقييم عندنا من 10

    # السعر: أقل من / أكتر من / بين رقمين / حدود رقم / رقم عادي (ميزانية)
    f["min_points"], f["max_points"] = parse_price(t)

    for key, _en, _ar, words in AMENITIES:
        if any(has_word(t, w) for w in words) and key not in f["amenities"]:
            f["amenities"].append(key)
    return f
