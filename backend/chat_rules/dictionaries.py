"""قواميس عربي/إنجليزي: المدن والمرافق + دوال توحيد الحروف العربية."""

import difflib
import re


CITY_AR = {
    "Cairo": "القاهرة", "Giza": "الجيزة", "Alexandria": "الإسكندرية", "Hurghada": "الغردقة",
    "Sharm El Sheikh": "شرم الشيخ", "Luxor": "الأقصر", "Aswan": "أسوان", "Marsa Matruh": "مرسى مطروح",
    "El Gouna": "الجونة", "Marsa Alam": "مرسى علم", "Siwa": "سيوة", "Dahab": "دهب", "El Alamein": "العلمين",
    "Ain Sokhna": "العين السخنة", "Red Sea And Sinai": "البحر الأحمر وسيناء", "Fayoum": "الفيوم",
    "Minya": "المنيا", "Asyut": "أسيوط", "Nile Valley": "وادي النيل", "Sohag": "سوهاج", "Taba": "طابا",
    "Ismailia": "الإسماعيلية", "El Quseir": "القصير", "Nuweiba": "نويبع", "Safaga": "سفاجا",
    "Dakahlia": "الدقهلية", "Suez": "السويس", "New Valley": "الوادي الجديد",
}
CITY_ALIASES = {"sharm": "Sharm El Sheikh", "gouna": "El Gouna", "alex": "Alexandria", "matruh": "Marsa Matruh",
                "sokhna": "Ain Sokhna", "شرم": "Sharm El Sheikh", "مطروح": "Marsa Matruh"}

# (المفتاح اللي بنبحث به في المرافق، الاسم بالإنجليزي، بالعربي، كلمات الشات)
AMENITIES = [
    ("pool", "Pool", "مسبح", ["pool", "swimming", "مسبح", "حمام سباحه", "بسين", "بيسين", "بيسن", "بسن"]),
    ("wifi", "WiFi", "واي فاي", ["wifi", "wi-fi", "internet", "واي فاي", "وايفاي", "انترنت"]),
    ("parking", "Parking", "موقف سيارات", ["parking", "جراج", "موقف", "باركينج"]),
    ("breakfast", "Breakfast", "فطار", ["breakfast", "فطار", "افطار", "فطور"]),
    ("restaurant", "Restaurant", "مطعم", ["restaurant", "مطعم"]),
    ("spa", "Spa", "سبا", ["spa", "سبا", "مساج"]),
    ("fitness", "Gym", "جيم", ["gym", "fitness", "جيم", "نادي رياضي"]),
    ("bar", "Bar", "بار", ["bar", "بار"]),
    ("beach", "Beach", "شاطئ", ["beach", "شاطي", "شاطئ", "بحر"]),
    ("air conditioning", "Air conditioning", "تكييف", ["air conditioning", "ac", "تكييف"]),
    ("family", "Family rooms", "غرف عائلية", ["family", "عائلي", "عائله", "اسره", "عايلي", "عيلي", "عيله", "عيلتي", "عيال", "اطفال"]),
    ("hot water", "Hot water", "مياه ساخنة", ["hot water", "مياه ساخنه", "ميه ساخنه", "مايه ساخنه", "مياه سخنه", "ميه سخنه", "مايه سخنه", "ماي سخنه"]),
    ("airport", "Airport shuttle", "مطار", ["airport", "مطار"]),
]


def norm_ar(text):
    """توحيد العربي — يوحّد الحروف (أإآ ← ا، ى ← ي، ة ← ه) ويشيل التشكيل ويحوّل الأرقام العربية."""
    text = re.sub("[ً-ٟـ]", "", (text or "").lower())
    text = text.translate(str.maketrans("أإآىة٠١٢٣٤٥٦٧٨٩", "ااايه0123456789"))
    return re.sub(r"\s+", " ", text).strip()


def find_word(text, word):
    """إيجاد كلمة — يدوّر على الكلمة في النص ويقبل سوابق عربية بسيطة (ب، ال، في)."""
    word = norm_ar(word)
    if word.isascii():
        return re.search(rf"(?<![a-z0-9]){re.escape(word)}s?(?![a-z0-9])", text)
    return re.search(rf"(?<!\w)[وبلفك]?(?:ال)?{re.escape(word)}\w{{0,2}}(?!\w)", text)


def has_word(text, word):
    """هل الكلمة موجودة؟ — نفس البحث لكن بيرجّع صح أو غلط."""
    return find_word(text, word) is not None




def build_vocab(cities):
    """بناء المفردات — يجمع كل الكلمات المعروفة (مرافق ومدن) للتصحيح الإملائي."""
    words = set()
    for _k, _en, _ar, ws in AMENITIES:
        words.update(w for w in map(norm_ar, ws) if " " not in w and len(w) >= 4)
    for name in list(cities) + list(CITY_AR.values()) + list(CITY_ALIASES):
        words.update(w for w in norm_ar(name).split() if len(w) >= 4)
    return sorted(words)


def fix_spelling(text, vocab):
    """تصحيح الإملاء — يصلّح الكلمة الغلط لأقرب كلمة معروفة لو التشابه 82% أو أكتر."""
    known = set(vocab)
    out = []
    for tok in text.split():
        if len(tok) >= 4 and tok not in known and not tok.isdigit():
            same_script = [v for v in vocab if v.isascii() == tok.isascii() and abs(len(v) - len(tok)) <= 2]
            close = difflib.get_close_matches(tok, same_script, n=1, cutoff=0.82)
            if close:
                tok = close[0]
        out.append(tok)
    return " ".join(out)
