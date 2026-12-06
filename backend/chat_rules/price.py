"""قواعد السعر في الشات: بيفهم "أقل من / أكتر من / بين / حدود" بالنقاط أو الجنيه أو الدولار."""

import re

from ..config import EGP_PER_POINT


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
    """تحويل لنقاط — يحوّل رقم بوحدته (جنيه/دولار/نقطة) لنقاط بعد حساب العمولة."""
    unit = unit or ""
    if unit in ("جنيه", "egp", "le", "pound", "pounds") or (not unit and value >= 1000 and "$" not in raw):
        return value / EGP_PER_POINT / 1.05
    if unit in ("دولار", "usd", "dollar", "dollars") or "$" in raw:
        return value / 0.2 / 1.05
    return value


def _value(m, num_group, unit_group):
    """قراءة القيمة — يطلّع الرقم والوحدة من نتيجة المطابقة."""
    return float(m.group(num_group).replace(",", "")), (m.group(unit_group) if unit_group else None)


def _is_rating(t, m):
    """هل الرقم تقييم؟ — يفرّق بين رقم التقييم ورقم السعر."""
    return re.search(r"(?:تقييم|rating|rated|score)\s*\S{0,12}$", t[max(0, m.start() - 16):m.start() + 6]) is not None


def parse_price(t):
    """تحليل السعر — يفهم 'أقل من / أكتر من / بين / حدود / ميزانية' ويرجّع (أقل سعر، أعلى سعر) بالنقاط."""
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
