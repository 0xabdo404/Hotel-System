"""الإعدادات: القيم العادية هنا في الكود، والأسرار بس (كلمات السر والمفاتيح) بتتقرا من ملف .env اللي مش بيترفع على GitHub."""

import os
import secrets
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent      # فولدر المشروع (فوق backend)


def load_env():
    """تحميل ملف البيئة — يقرا .env سطر سطر ويحطه في متغيرات البيئة لو الملف موجود."""
    path = ROOT / ".env"
    if not path.exists():
        return
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:  # نوتباد ويندوز القديم بيحفظ بترميز عربي قديم
        text = path.read_text(encoding="cp1256", errors="replace")
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            name, _, value = line.partition("=")
            os.environ.setdefault(name.strip(), value.strip())


load_env()
get = os.getenv

# ======================= الأسرار (من .env فقط، مفيش قيم مكتوبة هنا) =======================
SECRET_KEY = get("SECRET_KEY", "")           # مفتاح توقيع تسجيل الدخول. فاضي = مفتاح مؤقت لحد ما السيرفر يقفل
if not SECRET_KEY:
    SECRET_KEY = secrets.token_hex(32)
    print("[تنبيه] SECRET_KEY مش موجود في .env: هنستخدم مفتاح مؤقت وتسجيل الدخول هيتلغي كل مرة السيرفر يتقفل.")
ADMIN_PASSWORD = get("ADMIN_PASSWORD", "")   # كلمة سر الأدمن الرئيسي. فاضي = بتتولّد عشوائي أول تشغيل وبتتطبع مرة واحدة
GROQ_KEY = get("GROQ_API_KEY", "").strip()   # مفتاح Groq لفهم الجملة (اختياري). فاضي = الشات بالقواعد
# (GEMINI_API_KEY كمان بيتقرا من .env بس بواسطة ملفات الـ AI الأصلية في فولدر ai)

# ======================= الإعدادات العادية (قيم مبدئية، وممكن تتغيّر من .env) =======================
ADMIN_EMAIL = get("ADMIN_EMAIL", "").strip().lower()   # إيميل الأدمن الرئيسي (من .env). فاضي = مفيش أدمن رئيسي
PORT = int(get("PORT", "8000"))
DB_PATH = Path(get("DB_PATH") or ROOT / "data" / "inbook.db")             # ملف قاعدة البيانات (بيتعمل لوحده)
PAYMENT_MODE = get("PAYMENT_MODE", "manual")      # manual: الأدمن يؤكد الشحن | demo: النقاط تتشحن فوراً (للتجربة)
DEMO_DATA = get("DEMO_DATA", "0") == "1"          # حسابات تجريبية (عميل + صاحب فندق) أول تشغيل
DEMO_PASSWORD = get("DEMO_PASSWORD", "")           # كلمة سر الحسابات التجريبية (من .env). فاضية = بتتولّد وتتطبع أول تشغيل
LOGIN_HOURS = 12                                  # مدة صلاحية تسجيل الدخول بالساعات
HOLD_HOURS = 24                                   # لو الفندق ما ردش في 24 ساعة الطلب ينتهي والنقاط ترجع
CUSTOMER_FEE_PCT = 5                              # عمولة بتتضاف على العميل %
HOTEL_FEE_PCT = 5                                 # عمولة بتتخصم من الفندق %
EGP_PER_POINT = 10                                # النقطة = 10 جنيه = 0.20 دولار
PACKAGES = {"BRONZE": {"points": 250, "usd": 50}, "SILVER": {"points": 1000, "usd": 200},
            "GOLD": {"points": 2500, "usd": 500}}
PAGE_SIZE = 12                                    # عدد الفنادق في الصفحة

# طرق الدفع: القيم دي مبدئية وبتتعدّل بعدين من لوحة الأدمن > إعدادات الدفع. الفاضي = الطريقة مش بتظهر للعميل
PAY_ORANGE_NUMBER = get("PAY_ORANGE_NUMBER", "").strip()
PAY_VODAFONE_NUMBER = get("PAY_VODAFONE_NUMBER", "").strip()
PAY_INTL_NAME = get("PAY_INTL_NAME", "PayPal").strip()
PAY_INTL_DETAILS = get("PAY_INTL_DETAILS", "").strip()

# رقم التواصل اللي بيظهر في فوتر الموقع، بالكود الدولي من غير + (مثال: 201234567890). فاضي = مش بيظهر
CONTACT_PHONE = get("CONTACT_PHONE", "").strip()

PURGE_IMPORTED_AT = int(get("PURGE_IMPORTED_AT", "600") or 0)      # لما فنادق الأونرز توصل الرقم ده الفنادق المستوردة بتتمسح مرة واحدة (0 = مقفول)
REVIEW_AFTER_CHECKOUT = get("REVIEW_AFTER_CHECKOUT", "1") == "1"   # 1: التقييم بعد تاريخ المغادرة | 0: بعد تأكيد الحجز (للتجربة)
SEMANTIC_SEARCH = get("SEMANTIC_SEARCH", "1") == "1"               # بحث بالمعنى بالعربي والإنجليزي (محتاج sentence-transformers)
GROQ_MODEL = get("GROQ_MODEL", "").strip() or "openai/gpt-oss-120b"
LLM_TIMEOUT = 8                                                    # ثواني. لو أطول من كده نكمل بالقواعد ومنعلقش

# صلاحيات الأدمنز: المفتاح = اسم الصلاحية، والقيمة = وصفها
ADMIN_PERMS = {"topups": "تأكيد الشحن", "bookings": "قرارات الحجوزات", "points": "تعديل النقاط والهدايا",
               "payments": "إعدادات الدفع", "hotels": "إدارة الفنادق", "users": "إدارة المستخدمين", "admins": "إدارة الأدمنز"}
