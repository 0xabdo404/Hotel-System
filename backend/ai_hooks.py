"""نقطة الربط الوحيدة بين الموقع وكود الـ AI الاحتياطي (ai/ai_backup). لو الفولدر ده اتشال الموقع بيكمل من غير الـ AI."""
try:
    from ai.ai_backup import bridge as ai_bridge
    from ai.ai_backup import semantic
    from ai.ai_backup.similar import build_model, model_search, similar_hotels
except ImportError:                                     # مفيش ai_backup: بدائل فاضية والباقي شغال عادي
    class _Off:
        """بديل فاضي بيرد "مش جاهز" على كل طلب."""
        state = {"status": "off", "error": None}
        ready = loaded = staticmethod(lambda: False)
        warm_up = refresh = staticmethod(lambda: None)
        search = staticmethod(lambda *a, **k: [])
    ai_bridge = semantic = _Off()

    def build_model():
        """بناء الموديل (بديل فاضي) — بيشتغل لو فولدر ai_backup مش موجود ومابيعملش حاجة."""

    def model_search(text):
        """بحث الموديل (بديل فاضي) — بيرجّع قايمة فاضية."""
        return []

    def similar_hotels(con, hotel_id):
        """الفنادق المشابهة (بديل فاضي) — بيرجّع قايمة فاضية."""
        return []
