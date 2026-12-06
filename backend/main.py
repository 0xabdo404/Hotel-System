"""نقطة التشغيل: بيجهّز الداتابيز والموديل ويشغّل الموقع.   python app.py"""

from .ai_hooks import build_model
from .config import ADMIN_EMAIL, PORT
from .database import init_db
from .web import app
from . import routes  # noqa: F401  (بيسجّل كل الصفحات)


init_db()       # يجهّز قاعدة البيانات أول ما الملف يتحمّل
build_model()   # ويبني موديل الفنادق المشابهة


def run():
    """تشغيل — يطبع رابط الموقع ويفتح المتصفح ويشغّل السيرفر."""
    import threading
    import webbrowser
    url = f"http://localhost:{PORT}"
    print(f"\n  الموقع شغال على:  {url}\n  (لو المتصفح ما فتحش لوحده، انسخ اللينك ده في كروم)\n  الأدمن: {ADMIN_EMAIL}\n  لإيقاف الموقع: اقفل النافذة دي.\n")
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()   # يفتح المتصفح أوتوماتيك
    app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)
