"""الجسر بين الموقع وملفات الـ AI بتاعتك (فولدر ai). الموقع بيستدعي ready() و search() و warm_up() بس.
تحميل الـ AI (الموديل + الـ embeddings) بياخد وقت، فبيتعمل في الخلفية أول ما السيرفر يشتغل والشات ما بيستناهوش."""
import importlib
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REQUIRED = ("reviews_clean.csv", "hotels.csv", "review_embeddings.npy", "review_sentiment.npy")
state = {"status": "idle", "error": None}      # idle | loading | ready | failed
_search = None


def ready():
    """هل ملفات الـ AI (csv + npy) موجودة؟"""
    try:
        from src import config
        return all((Path(config.REVIEWS_PROCESSED_DIR) / n).exists() for n in REQUIRED)
    except Exception:                          # noqa: BLE001
        return False


def _load():
    global _search
    try:
        try:
            module = importlib.import_module("src.routes.search_service")
        except ModuleNotFoundError as e:
            if e.name != "src.routes.search_service":
                raise
            module = importlib.import_module("src.routes.service_search")      # اسم الملف في النسخة التانية
        _search = module.search
        state["status"] = "ready"
        print("[AI] جاهز")
    except BaseException as e:                 # noqa: BLE001
        state.update(status="failed", error=f"{type(e).__name__}: {e}")
        print("[AI] مش شغال:", state["error"])


def warm_up():
    """يبدأ تحميل الـ AI في الخلفية (مرة واحدة) لو الملفات موجودة."""
    if state["status"] == "idle" and ready():
        state["status"] = "loading"
        threading.Thread(target=_load, daemon=True, name="ai-load").start()


def loaded():
    return state["status"] == "ready"


def search(text, top_k=10):
    if not loaded():
        raise RuntimeError(f"AI {state['status']}" + (f": {state['error']}" if state["error"] else ""))
    return verify(_search(text, top_k))


# ---------------------- طبقة التحقق من الأدلة (بعد نتيجة الـ AI، من غير تعديل في ملفاتك) ----------------------
# الـ AI بيدوّر بالتشابه، فساعات بيجيب جملة فيها الكلمة بس معناها عكس المطلوب ("not really quiet" أو "30 min walk to the beach").
# هنا بنستبعد الأدلة دي بقواعد بسيطة. قواعد مش ذكاء كامل: بتقلّل الغلط مش بتمنعه 100%.
TOPICS = {
    "quiet": ["quiet", "peaceful", "calm", "silent", "silence", "tranquil", "noise"],
    "beach": ["beach", "sea", "seaside", "shore", "sand", "coast", "waterfront"],
    "famil": ["family", "families", "kid", "kids", "child", "children", "baby", "toddler"],
    "clean": ["clean", "spotless", "tidy", "hygien", "immaculate", "cleanliness"],
    "breakfast": ["breakfast", "buffet", "brunch"],
    "staff": ["staff", "friendly", "helpful", "reception", "service", "welcoming", "host"],
    "metro": ["metro", "subway", "underground", "tube", "station"],
    "spacious": ["spacious", "large", "big", "roomy", "space", "size", "huge"],
    "location": ["location", "located", "central", "centre", "center", "walking distance", "close to", "near"],
    "value": ["value", "price", "money", "affordable", "cheap", "worth"],
    "bed": ["bed", "mattress", "comfortable", "pillow", "sleep"],
    "wifi": ["wifi", "wi-fi", "internet"],
    "parking": ["parking", "garage", "car park"],
    "view": ["view", "views", "scenery", "panoramic", "balcony", "terrace", "rooftop"],
    "pool": ["pool", "swimming", "roof"],
    "romantic": ["romantic", "couple", "honeymoon", "intimate", "cosy", "cozy", "adults only", "anniversary"],
}
STOP = {"hotel", "with", "close", "near", "very", "great", "good", "nice", "that", "this", "from", "have", "room", "rooms", "for", "and", "the"}
NEGATION = re.compile(r"\b(?:not|no|never|nothing|hardly|barely|without|nor|neither|nowhere|far from|too far)\b")
HYPOTHETICAL = re.compile(r"\bif you (?:want|are looking|re looking|need|like|prefer)\b|\bunless\b|\bexcept\b|\bnot what\b")
NEG_CUES = re.compile(r"\b(?:noisy|noise|loud|dirty|smell\w*|small|tiny|cramped|rude|unfriendly|unhelpful|expensive|overpriced|far|uncomfortable|broken|cold|old|"
                      r"outdated|poor|bad|terrible|awful|disappoint\w*|not|no|never|lack\w*|slow|crowded|worst|problem\w*|issue\w*|complain\w*|nowhere|obnoxious|annoying)\b")
LUCKY = re.compile(r"\b(?:luckily|fortunately|thankfully)\b")


def _topic_words(aspect):
    a = aspect.lower()
    words = set()
    for key, syn in TOPICS.items():
        if key in a or any(w in a for w in syn[:3]):
            words.update(syn)
    if not words:                                              # ميزة مش في القايمة: كلماتها نفسها
        words = {w for w in re.findall(r"[a-z]{4,}", a) if w not in STOP}
    return words


def _occurrences(text, words):
    for w in words:
        for m in re.finditer(r"\b" + re.escape(w), text):
            yield m.start()


def valid_evidence(aspect, review):
    """الدليل فعلاً بيمدح الميزة المطلوبة؟ (مش عكسها ولا بعيد عنها ولا كلام افتراضي)."""
    t, words = " " + review.lower() + " ", _topic_words(aspect)
    if words and not any(True for _ in _occurrences(t, words)):
        return False
    if HYPOTHETICAL.search(t):
        return False
    positions = list(_occurrences(t, words)) if words else []
    if positions and all(NEGATION.search(" ".join(t[max(0, p - 40):p].split()[-5:])) for p in positions):
        return False                                           # كل ذكر للميزة فيه نفي قبله ("not really quiet")
    if any(k in aspect.lower() for k in ("close", "near", "beach", "metro", "walk", "location")):
        for m in re.finditer(r"(\d+)\s*(?:min|mins|minute|minutes)\b", t):
            if int(m.group(1)) >= 15:
                return False                                   # "30 min walk" مش قريب
        for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:km|kilometers|kilometres)\b", t):
            if float(m.group(1)) >= 2:
                return False
    return True


COMPLAINTS = {"quiet": ["noisy", "loud", "noise"], "clean": ["dirty", "smell", "smelly", "filthy", "stain"], "staff": ["rude", "unfriendly", "unhelpful"],
              "breakfast": ["breakfast"], "spacious": ["small", "tiny", "cramped"], "value": ["expensive", "overpriced"], "bed": ["uncomfortable", "hard"]}


def valid_warning(aspect, review):
    """التحذير فعلاً شكوى عن الميزة دي؟ (لازم فيه كلمة شكوى، ومش جملة "الحمد لله" ، ومرتبط بالميزة)."""
    t, a = " " + review.lower() + " ", aspect.lower()
    if LUCKY.search(t) or not NEG_CUES.search(t):
        return False
    words = _topic_words(aspect)
    for key, extra in COMPLAINTS.items():
        if key in a:
            words = words | set(extra)
    return not words or any(True for _ in _occurrences(t, words))


def verify(result):
    """يستبعد الأدلة والتحذيرات الضعيفة، ويقلّل درجة الفندق اللي دليله ناقص، ويعيد الترتيب."""
    hotels = []
    for h in result.get("hotels", []):
        h = dict(h)
        evidence = []
        for e in h.get("evidence", []):
            e = dict(e)
            if e.get("review") and not valid_evidence(e["aspect"], e["review"]):
                e["review"] = None
            evidence.append(e)
        valid = sum(1 for e in evidence if e.get("review"))
        w = h.get("warning")
        if w and not valid_warning(w["aspect"], w["review"]):
            w = None
        total = len(evidence) or 1
        h.update(evidence=evidence, warning=w, verified_aspects=valid,
                 score=round(h.get("score", 0) * (0.4 + 0.6 * valid / total), 4))
        hotels.append(h)
    if any(h["verified_aspects"] for h in hotels):             # لو فيه فنادق دليلها سليم نشيل اللي مفيهاش أي دليل
        hotels = [h for h in hotels if h["verified_aspects"]]
    hotels.sort(key=lambda h: -h["score"])
    return {**result, "hotels": hotels}
