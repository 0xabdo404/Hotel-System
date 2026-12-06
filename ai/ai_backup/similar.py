"""فنادق مشابهة + بحث الوصف الحر (TF-IDF): بيتحسب وقت التشغيل من وصف الفندق."""

import math
import re
from collections import Counter

from backend.database import db


STOPWORDS = {"the", "and", "with", "for", "from", "this", "that", "are", "has", "have", "hotel", "about",
             "city", "center", "location", "amenities", "available", "included", "property", "star"}
MODEL = {"vectors": {}, "meta": {}, "idf": {}}


def tokens(text):
    """تقطيع الكلمات — يحوّل النص لكلمات إنجليزية نظيفة من غير الكلمات الشائعة وجمع s."""
    result = []
    for w in re.findall(r"[a-z]+", (text or "").lower()):
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        if len(w) > 2 and w not in STOPWORDS:
            result.append(w)
    return result


def build_model():
    """بناء الموديل — يبني TF-IDF لكل فندق (وزن أعلى للكلمة النادرة) ويحفظه في الذاكرة."""
    with db() as con:
        rows = con.execute("SELECT id, name, city, stars, price_points, description, amenities, room_type FROM hotels").fetchall()
    docs = {r["id"]: Counter(tokens(" ".join([r["name"], r["city"], r["description"] or "", r["amenities"], r["room_type"] or ""])))
            for r in rows}
    df = Counter(w for c in docs.values() for w in c)
    idf = {w: math.log((len(docs) + 1) / (n + 1)) + 1 for w, n in df.items()}
    vectors = {}
    for hotel_id, counts in docs.items():
        vec = {w: (1 + math.log(c)) * idf[w] for w, c in counts.items()}
        vec = dict(sorted(vec.items(), key=lambda x: -x[1])[:40])          # أهم 40 كلمة بس (أسرع وأدق)
        length = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        vectors[hotel_id] = {w: v / length for w, v in vec.items()}
    MODEL.update(vectors=vectors, idf=idf, meta={r["id"]: (r["city"], r["stars"], r["price_points"]) for r in rows})


def cosine(a, b):
    """تشابه جيب التمام — يحسب تشابه متجهين من الكلمات المشتركة."""
    return sum(w * b[word] for word, w in a.items() if word in b)


def similar_hotels(con, hotel_id, limit=6):
    """الفنادق المشابهة — أقرب 6 فنادق لفندق معيّن بنص الوصف والمدينة والنجوم والسعر وحجوزات الناس المشتركة."""
    me = MODEL["vectors"].get(hotel_id)
    if me is None:
        return []
    city, stars, price = MODEL["meta"][hotel_id]
    together = Counter(r[0] for r in con.execute(
        "SELECT DISTINCT b2.hotel_id FROM bookings b1 JOIN bookings b2 ON b1.user_id = b2.user_id AND b2.hotel_id != b1.hotel_id "
        "WHERE b1.hotel_id=? AND b1.status IN ('PENDING','CONFIRMED') AND b2.status IN ('PENDING','CONFIRMED')", (hotel_id,)))
    scores = []
    for other, vec in MODEL["vectors"].items():
        if other == hotel_id:
            continue
        o_city, o_stars, o_price = MODEL["meta"][other]
        score = 0.6 * cosine(me, vec) + (0.2 if o_city == city else 0)
        if stars and o_stars:
            score += 0.1 * (1 - abs(stars - o_stars) / 4)
        if price and o_price:
            score += 0.1 * min(price, o_price) / max(price, o_price)
        scores.append((other, score + (0.3 if other in together else 0), other in together))
    scores.sort(key=lambda x: (-x[1], x[0]))
    return scores[:limit]


def model_search(query, limit=3000):
    """بحث الموديل — يقارن جملة المستخدم (إنجليزي) بكل فندق ويرجّع الأقرب."""
    counts = Counter(w for w in tokens(query) if w in MODEL["idf"])
    if not counts:
        return []
    q = {w: (1 + math.log(c)) * MODEL["idf"][w] for w, c in counts.items()}
    length = math.sqrt(sum(v * v for v in q.values())) or 1.0
    q = {w: v / length for w, v in q.items()}
    scores = [(i, cosine(q, vec)) for i, vec in MODEL["vectors"].items()]
    return sorted([s for s in scores if s[1] > 0], key=lambda x: -x[1])[:limit]
