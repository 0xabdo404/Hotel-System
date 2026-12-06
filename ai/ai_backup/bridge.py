"""الجسر بين الموقع وملفات الـ AI الأصلية بتاعتك (فولدر ai). الموقع بيستدعي ready() و search() و warm_up() بس.
تحميل الـ AI (الموديل + الـ embeddings) بياخد وقت، فبيتعمل في الخلفية أول ما السيرفر يشتغل والشات ما بيستناهوش."""

import importlib
import sys
import threading
from pathlib import Path

from ai.ai_backup.verify import verify


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REQUIRED = ("reviews_clean.csv", "hotels.csv", "review_embeddings.npy", "review_sentiment.npy")
state = {"status": "idle", "error": None}      # idle | loading | ready | failed
_search = None


def ready():
    """هل جاهز؟ — يتأكد إن ملفات الـ AI الأساسية (csv و npy) موجودة."""
    try:
        from src import config
        return all((Path(config.REVIEWS_PROCESSED_DIR) / n).exists() for n in REQUIRED)
    except Exception:                          # noqa: BLE001
        return False


def _load():
    """تحميل — يستورد خوارزمية البحث الأصلية (search_service) ويحفظ دالتها، ولو فشل يسجّل السبب."""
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
    """تسخين — يبدأ تحميل الـ AI في خيط خلفي مرة واحدة عشان السيرفر ما يستناهوش."""
    if state["status"] == "idle" and ready():
        state["status"] = "loading"
        threading.Thread(target=_load, daemon=True, name="ai-load").start()


def loaded():
    """هل اتحمّل؟ — يرجّع True لو الـ AI جاهز للاستخدام."""
    return state["status"] == "ready"


def search(text, top_k=10):
    """بحث — يشغّل خوارزمية الـ AI الأصلية ويمرّر النتيجة على طبقة التحقق من الأدلة."""
    if not loaded():
        raise RuntimeError(f"AI {state['status']}" + (f": {state['error']}" if state["error"] else ""))
    return verify(_search(text, top_k))
