"""إعدادات مسارات الـ AI: ملفاتك الأصلية في فولدر ai بتعمل `from src.config import ...` وده الملف اللي بيرد عليها.
الكود بتاعك ما اتغيّرش خالص، الملف ده بس بيقول فين الداتا.

ملفات الـ AI (csv + npy) كودك بيقراها كلها من فولدر واحد. هنا بنختار الفولدر ده (ai/index)،
ولو ملف من دول موجود في مكان تاني (زي الـ csv في data/reviews) بنعمله hard link جوه ai/index من غير ما ناخد مساحة تانية.
"""
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AI_DIR = ROOT / "ai"

REVIEWS_DATA_PATH = str(ROOT / "data" / "reviews" / "Hotel_Reviews.csv")    # الملف الخام (للـ preprocess و evaluate بس)

_NAMES = ("reviews_clean.csv", "hotels.csv", "review_embeddings.npy", "review_sentiment.npy",
          "chunk_embeddings.npy", "chunk_review_idx.npy", "chunk_pos.npy")
_PLACES = (AI_DIR / "index", AI_DIR, ROOT / "data" / "reviews", ROOT / "data")


def _pick_dir():
    for d in _PLACES:
        if (d / "review_embeddings.npy").exists():
            return d
    return AI_DIR / "index"


def _gather(target):
    for name in _NAMES:
        if (target / name).exists():
            continue
        src = next((d / name for d in _PLACES if d != target and (d / name).exists()), None)
        if src is None:
            continue
        target.mkdir(parents=True, exist_ok=True)         # بنعمل الفولدر بس لو فيه ملف هيتوصّل
        try:
            os.link(src, target / name)                 # نفس الملف من غير نسخ
        except OSError:
            shutil.copy2(src, target / name)            # لو الدرايفات مختلفة بننسخه


try:
    _dir = _pick_dir()
    _gather(_dir)
except OSError as e:                                    # مجلد للقراءة بس أو غيره: نكمل بالمكان زي ما هو
    print("[ai config]", e)
    _dir = _pick_dir()

REVIEWS_PROCESSED_DIR = str(_dir)
