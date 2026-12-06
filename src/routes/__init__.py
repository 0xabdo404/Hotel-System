"""الباكدج src.routes هو نفسه فولدر ai: عشان ملفاتك الأصلية (recommend.py, search_service.py ...) تتستورد بالاسم بتاعها
`from src.routes.recommend import recommend` من غير أي تعديل فيها."""
from pathlib import Path

__path__.append(str(Path(__file__).resolve().parent.parent.parent / "ai"))
