"""بحث بالمعنى (عربي + إنجليزي) على وصف فنادق مصر. اختياري: محتاج sentence-transformers (من requirements-ai.txt).
لو المكتبة أو الموديل مش موجودين الشات بيكمل بالطريقة العادية (القواعد + TF-IDF).
بيتحمّل في الخلفية أول ما السيرفر يقوم، والـ embeddings بتتحفظ في data/hotel_embeddings.npz وبتتحدّث لوحدها لما الفنادق تتغيّر."""

import hashlib
import json
import os
import threading

from backend.config import ROOT, SEMANTIC_SEARCH
from backend.database import db


MODEL_NAME = os.environ.get("SEMANTIC_MODEL", "paraphrase-multilingual-MiniLM-L12-v2")   # بيفهم العربي والإنجليزي
CACHE = ROOT / "data" / "hotel_embeddings.npz"
state = {"status": "idle", "error": None}       # idle | loading | ready | failed
_model = _ids = _emb = None


def _hotel_texts():
    """نصوص الفنادق — يجمع اسم ووصف ومرافق كل فندق في نص واحد لحساب الـ embeddings."""
    with db() as con:
        rows = con.execute("SELECT id, name, city, description, amenities, room_type FROM hotels ORDER BY id").fetchall()
    texts = [f"{r['name']}. {r['city']}. {r['room_type'] or ''}. {(r['description'] or '')[:600]}. {', '.join(json.loads(r['amenities']))}" for r in rows]
    return [r["id"] for r in rows], texts


def _load():
    """تحميل — يحمّل موديل المعنى ويحسب (أو يقرا من الكاش) embeddings الفنادق."""
    global _model, _ids, _emb
    try:
        import numpy as np
        from sentence_transformers import SentenceTransformer
        ids, texts = _hotel_texts()
        digest = hashlib.sha1(("|".join(texts) + MODEL_NAME).encode()).hexdigest()
        if _model is None:
            _model = SentenceTransformer(MODEL_NAME, device="cpu")
        emb = None
        if CACHE.exists():
            cached = np.load(CACHE, allow_pickle=False)
            if str(cached["digest"]) == digest:
                emb = cached["emb"]
        if emb is None:
            emb = _model.encode(texts, batch_size=64, normalize_embeddings=True, show_progress_bar=False).astype("float32")
            np.savez(CACHE, emb=emb, digest=np.array(digest))
        _ids, _emb = np.array(ids), emb
        state.update(status="ready", error=None)
        print("[semantic] جاهز:", len(ids), "فندق")
    except BaseException as e:                  # noqa: BLE001  (مكتبة ناقصة، مفيش نت للموديل، ...)
        state.update(status="failed", error=f"{type(e).__name__}: {e}")
        print("[semantic] مش شغال (الشات هيكمل بالطريقة العادية):", state["error"])


def warm_up():
    """تسخين — يبدأ التحميل في الخلفية لو البحث بالمعنى مفعّل."""
    if SEMANTIC_SEARCH and state["status"] == "idle":
        state["status"] = "loading"
        threading.Thread(target=_load, daemon=True, name="semantic-load").start()


def refresh():
    """تحديث — لما فندق يتضاف أو يتعدّل يعيد حساب الـ embeddings في الخلفية."""
    if state["status"] == "ready":
        state["status"] = "idle"
        warm_up()


def ready():
    """هل جاهز؟ — يرجّع True لو بحث المعنى اتحمّل."""
    return state["status"] == "ready"


def search(query, limit=300):
    """بحث — يرجّع أقرب الفنادق لمعنى الجملة مع درجة التشابه، وفاضية لو الموديل مش جاهز."""
    if not ready():
        return []
    try:
        import numpy as np
        q = _model.encode([query], normalize_embeddings=True)[0]
        sims = _emb @ q
        top = np.argsort(-sims)[:limit]
        return [(int(_ids[i]), float(sims[i])) for i in top]
    except Exception as e:                      # noqa: BLE001
        print("[semantic] error:", e)
        return []
