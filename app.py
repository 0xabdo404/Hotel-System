"""inbook — نقطة التشغيل. كل الكود جوه فولدر backend (مقسّم ملفات). التشغيل:  python app.py"""
import os
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")   # يمنع وقوع السيرفر على ويندوز (libiomp5md.dll) لما الشات يحمّل موديل الـ AI

from backend.main import app, run   # app متاح كمان لو هتشغّله بـ gunicorn/flask

if __name__ == "__main__":
    run()
