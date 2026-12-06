"""فهم جملة الشات: قواعد محلية + Groq اختياري (بيطلّع المدينة والنجوم والتقييم والسعر والمرافق)."""
import hashlib
import json
import math
import os
import re
import secrets
import sqlite3
import urllib.parse
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from .config import *
from .dictionaries import *


PRICE_WORDS = r"(?:under|below|less than|max(?:imum)?|up to|within|budget|اقل من|حد اقصي|اقصي|ميزانيه|حدود|لحد|تحت)"

# ---------------------- السعر (اتجاه الكلام: أقل / أكتر / بين / حدود) ----------------------
_NUM = r"(\d[\d,]*(?:\.\d+)?)"
_UNIT = r"(نقطه|نقاط|points?|pts|جنيه|egp|le|pounds?|دولار|usd|dollars?)"
_MIN_WORDS = (r"(?:فوق|اكتر من|اكثر من|اعلي من|اكبر من|اغلي من|زياده عن|علي الاقل|لا يقل عن|ما يقلش عن|ابتداء من|"
              r"above|over|more than|greater than|higher than|at least|minimum|min|starting from)")
_MAX_WORDS = (r"(?:تحت|اقل من|ارخص من|حد اقصي|اقصي|لا يزيد عن|ما يزيدش عن|لحد|ميزانيه|ميزانيت\w*|"
              r"under|below|less than|cheaper than|max(?:imum)?|up to|within|budget|at most)")
_AROUND_WORDS = r"(?:حدود|تقريبا|حوالي|around|about|approximately|approx)"
_NOT_STARS = r"(?!\s*(?:نجوم|نجمه|stars?\b))"
_TO = r"(?:و|and|الي|لحد|ل|to|-)"


def _points(value, unit, raw):
    """رقم + وحدة -> نقاط. جنيه / 10 / 1.05 (بعد عمولة 5%)، دولار / 0.2 / 1.05، ومن غير وحدة: أكبر من 1000 = جنيه وإلا نقاط."""
    unit = unit or ""
    if unit in ("جنيه", "egp", "le", "pound", "pounds") or (not unit and value >= 1000 and "$" not in raw):
        return value / EGP_PER_POINT / 1.05
    if unit in ("دولار", "usd", "dollar", "dollars") or "$" in raw:
        return value / 0.2 / 1.05
    return value


def _value(m, num_group, unit_group):
    return float(m.group(num_group).replace(",", "")), (m.group(unit_group) if unit_group else None)


def _is_rating(t, m):
    """الرقم ده تقييم مش سعر؟ (قبله كلمة تقييم / rating)"""
    return re.search(r"(?:تقييم|rating|rated|score)\s*\S{0,12}$", t[max(0, m.start() - 16):m.start() + 6]) is not None


def parse_price(t):
    """بيرجّع (min_points, max_points). أي واحد فيهم ممكن يكون None."""
    # 1) نطاق: بين 50 و 100 | من 50 لحد 100 | 50-100 | between 50 and 100
    m = re.search(rf"(?:بين|between|من|from)\s*\$?\s*{_NUM}\s*{_UNIT}?\s*{_TO}\s*\$?\s*{_NUM}\s*{_UNIT}?", t) \
        or re.search(rf"\b{_NUM}\s*{_UNIT}?\s*(?:-|to)\s*{_NUM}\s*{_UNIT}?", t)
    if m:
        a, ua, b, ub = float(m.group(1).replace(",", "")), m.group(2), float(m.group(3).replace(",", "")), m.group(4)
        unit = ub or ua
        lo, hi = sorted((_points(a, unit, m.group(0)), _points(b, unit, m.group(0))))
        if hi >= 1 and not re.match(r"\s*(?:نجوم|stars?)", t[m.end():]):
            return max(0, int(lo)), int(hi)
    # 2) أكتر من / فوق
    for m in re.finditer(rf"{_MIN_WORDS}\s*\$?\s*{_NUM}{_NOT_STARS}\s*{_UNIT}?", t):
        if _is_rating(t, m):
            continue
        v, u = _value(m, 1, 2)
        if u or v >= 1000 or "$" in m.group(0) or v >= 20:
            return int(_points(v, u, m.group(0))), None
    m = re.search(rf"{_NUM}\s*{_UNIT}\s*(?:او اكتر|او اكثر|فما فوق|or more|and above|and up|\+)", t)
    if m:
        v, u = _value(m, 1, 2)
        return int(_points(v, u, m.group(0))), None
    # 3) أقل من / تحت / ميزانية
    for m in re.finditer(rf"{_MAX_WORDS}\s*\$?\s*{_NUM}{_NOT_STARS}\s*{_UNIT}?", t):
        if _is_rating(t, m):
            continue
        v, u = _value(m, 1, 2)
        return None, int(_points(v, u, m.group(0)))
    m = re.search(rf"{_NUM}\s*{_UNIT}\s*(?:او اقل|or less|and below|and under)", t)
    if m:
        v, u = _value(m, 1, 2)
        return None, int(_points(v, u, m.group(0)))
    # 4) حدود / تقريبا: نطاق حوالين الرقم (±20%)
    m = re.search(rf"{_AROUND_WORDS}\s*\$?\s*{_NUM}{_NOT_STARS}\s*{_UNIT}?", t)
    if m and not _is_rating(t, m):
        v, u = _value(m, 1, 2)
        p = _points(v, u, m.group(0))
        return int(p * 0.8), int(p * 1.2)
    # 5) رقم + وحدة من غير أي كلمة: ميزانية (حد أقصى)
    m = re.search(rf"{_NUM}\s*{_UNIT}", t)
    if m:
        v, u = _value(m, 1, 2)
        return None, int(_points(v, u, m.group(0)))
    return None, None


def parse_chat(message, cities):
    """يفهم الجملة بالقواعد. بيرجّع قاموس الفلاتر: city / min_stars / min_rating / max_points / amenities."""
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


# ---------------------- الـ LLM (Groq) ----------------------
_llm_down_until = 0.0    # لو Groq فشل نوقف المحاولة دقيقة عشان البحث ما يتأخرش


def llm_filters(message, cities):
    """يسأل Groq يطلّع الفلاتر من الجملة. أي فشل (مفيش مفتاح/نت/وقت) = بيرجّع None والقواعد تكمل."""
    global _llm_down_until
    import time, urllib.request
    if not GROQ_KEY or time.time() < _llm_down_until:
        return None
    system = ("You turn a hotel search request (Egyptian Arabic, Arabic, English or mixed) into JSON filters. "
              "Reply with ONLY one JSON object with keys: city (one of: " + ", ".join(cities) + " or null), "
              "min_stars (1-5 or null), min_rating (0-10 or null), min_points (minimum price per night in points, only if the user wants MORE expensive than a number; 1 point = 10 EGP = 0.2 USD; or null), max_points (maximum price per night in points, only if the user wants LESS than a number; or null), "
              "amenities (subset of: " + ", ".join(k for k, _, _, _ in AMENITIES) + ").")
    payload = {"model": GROQ_MODEL, "temperature": 0, "max_tokens": 400,
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": message}]}
    if GROQ_MODEL.startswith("openai/gpt-oss"):
        payload["reasoning_effort"] = "low"
    req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions", json.dumps(payload).encode(),
                                 {"Content-Type": "application/json", "Authorization": "Bearer " + GROQ_KEY})
    try:
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT) as r:
            raw = json.load(r)["choices"][0]["message"]["content"]
        data = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    except Exception as e:  # noqa: BLE001  أي مشكلة: نكمل بالقواعد
        print("[LLM] مش شغال دلوقتي، بكمل بالقواعد:", type(e).__name__)
        _llm_down_until = time.time() + 60
        return None
    out = {}
    if data.get("city") in cities:
        out["city"] = data["city"]
    for key, low, high, cast in (("min_stars", 1, 5, int), ("min_rating", 0, 10, float), ("min_points", 1, 10**6, int), ("max_points", 1, 10**6, int)):
        try:
            v = cast(data.get(key))
            if low <= v <= high:
                out[key] = v
        except (TypeError, ValueError):
            pass
    valid = {k for k, _, _, _ in AMENITIES}
    if isinstance(data.get("amenities"), list):
        out["amenities"] = [a for a in data["amenities"] if a in valid][:6]
    return out

