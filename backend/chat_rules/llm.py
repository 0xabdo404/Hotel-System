"""فهم الجملة بنموذج لغوي (Groq): اختياري، ولو فشل الشات يكمل بالقواعد."""

import json
import re

from .dictionaries import AMENITIES
from ..config import GROQ_KEY, GROQ_MODEL, LLM_TIMEOUT


# ---------------------- الـ LLM (Groq) ----------------------
_llm_down_until = 0.0    # لو Groq فشل نوقف المحاولة دقيقة عشان البحث ما يتأخرش


def llm_filters(message, cities):
    """فلاتر النموذج اللغوي — يسأل Groq يطلّع الفلاتر من الجملة، ولو فشل يرجّع None والقواعد تكمل."""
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
