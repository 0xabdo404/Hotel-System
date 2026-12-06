"""تنظيف داتا فنادق مصر خطوة بخطوة، ويطلّع ملف الداتا النظيفة + تقرير بالأرقام.

التشغيل (اختياري، الملف الناتج موجود جاهز):   python data/clean_data.py

المدخلات (داتا خام في data/raw):   Booking (فيها سعر)  +  TripAdvisor (بدون سعر)
المخرجات:   data/hotels_egypt.json  (الداتا النظيفة اللي السيرفر بيستوردها أول تشغيل)
            data/cleaning_report.md (تقرير بالأرقام للمناقشة)
لا تحتاج أي مكتبة خارج بايثون.
"""
import csv
import json
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
EGP_PER_POINT = 10          # النقطة = 0.20 دولار = 10 جنيه (الدولار = 50 جنيه)
DISCOUNT_PCT = 10           # سعر inbook أقل 10% من سعر Booking المرجعي
MIN_PRICE, MAX_PRICE = 20, 60_000   # سعر الليلة المقبول بالجنيه (خارجه = خطأ في الداتا الأصلية)

# ---------- قواميس توحيد أسماء المدن ----------
CITY_NAMES = {'cairo': 'Cairo',
 'giza': 'Giza',
 'alexandria': 'Alexandria',
 'hurghada': 'Hurghada',
 'sharm el sheikh': 'Sharm El Sheikh',
 'sharm el-sheikh': 'Sharm El Sheikh',
 'luxor': 'Luxor',
 'aswan': 'Aswan',
 'marsa matruh': 'Marsa Matruh',
 'matrouh': 'Marsa Matruh',
 'el gouna': 'El Gouna',
 'marsa alam': 'Marsa Alam',
 'siwa oasis': 'Siwa',
 'siwa': 'Siwa',
 'el alamein': 'El Alamein',
 'ain sokhna': 'Ain Sokhna',
 'dahab': 'Dahab',
 'fayoum': 'Fayoum',
 'assyut': 'Asyut',
 'asyut': 'Asyut',
 'al minya': 'Minya',
 'minya': 'Minya',
 'sohag': 'Sohag',
 'port said': 'Port Said',
 'suez': 'Suez',
 'taba': 'Taba',
 'nuweiba': 'Nuweiba',
 'safaga': 'Safaga',
 'el quseir': 'El Quseir',
 'ismailia': 'Ismailia'}

CITY_HINTS = [('el gouna', 'El Gouna'),
 ('gouna', 'El Gouna'),
 ('sharm', 'Sharm El Sheikh'),
 ('naama', 'Sharm El Sheikh'),
 ('nabq', 'Sharm El Sheikh'),
 ('dahab', 'Dahab'),
 ('taba', 'Taba'),
 ('nuweiba', 'Nuweiba'),
 ('marsa alam', 'Marsa Alam'),
 ('port ghalib', 'Marsa Alam'),
 ('abu dabbab', 'Marsa Alam'),
 ('quseir', 'El Quseir'),
 ('kosseir', 'El Quseir'),
 ('safaga road', 'Hurghada'),
 ('safaga', 'Safaga'),
 ('sahl hasheesh', 'Hurghada'),
 ('sahl hashish', 'Hurghada'),
 ('makadi', 'Hurghada'),
 ('soma bay', 'Hurghada'),
 ('hurghada', 'Hurghada'),
 ('sheraton road', 'Hurghada'),
 ('sheraton str', 'Hurghada'),
 ('el dahar', 'Hurghada'),
 ('mashraba', 'Hurghada'),
 ('masraba', 'Hurghada'),
 ('el ahyaa', 'Hurghada'),
 ('yousef afify', 'Hurghada'),
 ('yussif afifi', 'Hurghada'),
 ('giftun', 'Hurghada'),
 ('abu tig', 'El Gouna'),
 ('soukhna', 'Ain Sokhna'),
 ('zaafarana', 'Ain Sokhna'),
 ('coraya', 'Marsa Alam'),
 ("ne'ema bay", 'Sharm El Sheikh'),
 ('sharks bay', 'Sharm El Sheikh'),
 ('ras nusrani', 'Sharm El Sheikh'),
 ('om elsid', 'Sharm El Sheikh'),
 ('el alamein', 'El Alamein'),
 ('alamein', 'El Alamein'),
 ('sidi abdel rahman', 'El Alamein'),
 ('marsa matruh', 'Marsa Matruh'),
 ('matruh', 'Marsa Matruh'),
 ('matrouh', 'Marsa Matruh'),
 ('siwa', 'Siwa'),
 ('sokhna', 'Ain Sokhna'),
 ('luxor', 'Luxor'),
 ('karnak', 'Luxor'),
 ('aswan', 'Aswan'),
 ('abu simbel', 'Aswan'),
 ('kom ombo', 'Aswan'),
 ('edfu', 'Aswan'),
 ('cairo', 'Cairo')]

REGION_NAMES = {'cairo governorate': 'Cairo',
 'giza governorate': 'Giza',
 'alexandria governorate': 'Alexandria',
 'ismailia governorate': 'Ismailia',
 'suez governorate': 'Suez',
 'al fayyum governorate': 'Fayoum',
 'ad-daqahliyah governorate': 'Dakahlia',
 'new valley governorate': 'New Valley',
 'al minya governorate': 'Minya',
 'matrouh governorate': 'Marsa Matruh',
 'red sea and sinai': 'Red Sea and Sinai',
 'nile river valley': 'Nile Valley'}


# ---------- دوال التنظيف (كل واحدة بتعمل حاجة واحدة) ----------
def text(value):
    """نص نظيف: بدون مسافات زيادة."""
    return (value or "").strip()


def to_float(value):
    """أول رقم في النص ('4.5' -> 4.5) أو None."""
    m = re.search(r"-?\d+(?:\.\d+)?", text(value).replace(",", "."))
    return float(m.group(0)) if m else None


def distance_km(value):
    """'11.3 km from downtown' -> 11.3  |  '500 m' -> 0.5  | غير منطقي -> None."""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(km|m)\b", text(value).lower())
    if not m:
        return None
    km = float(m.group(1).replace(",", ".")) / (1000 if m.group(2) == "m" else 1)
    return round(km, 2) if 0 <= km <= 200 else None


def price_egp(value):
    """السعر بالجنيه، ويرفض القيم الغريبة (أقل من 20 أو أكثر من 60,000 لليلة)."""
    v = to_float(value)
    return round(v) if v is not None and MIN_PRICE <= v <= MAX_PRICE else None


def stars(value):
    v = to_float(value)
    return int(v) if v is not None and 1 <= v <= 5 else None


def split_amenities(value):
    """'Spa, Bar,Hot tub/Jacuzzi' -> ['Spa','Bar','Hot tub','Jacuzzi'] بدون تكرار، وأول حرف كبير."""
    result, seen = [], set()
    for chunk in re.split(r"[,;|]+", text(value)):
        for part in re.split(r"(?<=\S)/(?=\S)", chunk):      # الشرطة الملتصقة بس (Bar / lounge تفضل زي ما هي)
            part = part.strip()[:60]
            if part and part.lower() not in seen:
                seen.add(part.lower())
                result.append(part[0].upper() + part[1:])
    return result[:40]


def review_count(value):
    """رقم، أو قاموس زي {'Excellent': 10, 'Good': 5} فنجمع قيمه."""
    s = text(value)
    return sum(int(n) for n in re.findall(r":\s*(\d+)", s)) if "{" in s else int(to_float(s) or 0)


def city_name(value):
    return CITY_NAMES.get(re.sub(r"\s+", " ", text(value).lower()), text(value).title())


def guess_city(name, address, region, description):
    """TripAdvisor مفيهوش عمود مدينة: نستنتجها من الاسم ثم العنوان ثم الوصف، وإلا من المحافظة."""
    for part in (name, address, description[:400]):
        for hint, city in CITY_HINTS:
            if hint in part.lower():
                return city
    return REGION_NAMES.get(region.lower(), "")


def dedupe_key(name, city):
    """مفتاح منع التكرار: الاسم + المدينة بعد شيل المسافات والرموز."""
    clean = lambda s: re.sub(r"[\W_]+", "", s.lower())  # noqa: E731
    return clean(name) + "|" + clean(city)


def describe(city, kind, star, address, km, amenities, meal, cancel):
    """وصف مقروء للفنادق اللي أصلها ما فيهاش وصف (Booking)."""
    parts = [(f"{star}-star {kind.lower()} in {city}." if star else f"{kind} in {city}.")]
    if address and address.lower() not in (city.lower(), "egypt"):
        parts.append(f"Location: {address}.")
    if km is not None:
        parts.append(f"About {km:g} km from the city center.")
    if amenities:
        parts.append("Amenities: " + ", ".join(amenities[:12]) + ".")
    if meal:
        parts.append(meal + ".")
    if cancel.lower() == "yes":
        parts.append("Free cancellation available.")
    return " ".join(parts)


def to_points(egp):
    """جنيه -> نقاط: السعر المرجعي ناقص 10%، مقسوم على 10 جنيه للنقطة (أقل حاجة نقطة)."""
    return max(1, round(egp * (1 - DISCOUNT_PCT / 100) / EGP_PER_POINT)) if egp else None


# ---------- التشغيل ----------
def read(name):
    return list(csv.DictReader((HERE / "raw" / name).open(encoding="utf-8-sig")))


def main():
    seen, hotels, report = set(), [], []
    stats = Counter()
    for source in ("Booking", "TripAdvisor"):
        rows = read("all_egypt_hotels.csv" if source == "Booking" else "tripadvisor_egypt_hotels.csv")
        raw = len(rows)
        kept = dups = bad_price = 0
        for r in rows:
            if source == "Booking":
                name, city, address = text(r["hotel_name"]), city_name(r["city"]), text(r["location"])
                rating, count = to_float(r["rating"]), review_count(r["reviews_count"])
                km, egp, room = distance_km(r["distance_from_center"]), price_egp(r["price"]), text(r["room_type"])
                bad_price += bool(text(r["price"])) and egp is None
                amen, star = split_amenities(r["amenities"]), stars(r["star_rating"])
                desc = describe(city, text(r["property_type"]) or "Property", star, address, km, amen,
                                text(r["meal_plan"]), text(r["free_cancellation"]))
            else:                                                       # TripAdvisor: مصر بس، والتقييم من 5 فنضربه x2
                if text(r["country"]).lower() != "egypt":
                    continue
                name, address = text(r["name"]), text(r["street"])
                desc = text(r["official_description"])
                city = city_name(guess_city(name, address, text(r["region"]), desc))
                rating = to_float(r["rating"])
                rating = rating * 2 if rating is not None else None
                count, km, egp, room, star = review_count(r["reviews"]), None, None, "", None
                amen = split_amenities(r["amenities"])
                desc = desc or describe(city, "Property", None, address, None, amen, "", "")
            if not name or not city:
                continue
            key = dedupe_key(name, city)
            if key in seen:
                dups += 1
                continue
            seen.add(key)
            rating = round(rating, 1) if rating is not None and 0 <= rating <= 10 else None
            hotels.append({"id": len(hotels) + 1, "name": name[:200], "city": city, "address": address[:250],
                           "description": desc[:3000], "stars": star, "rating": rating, "rating_count": count,
                           "distance_km": km, "price_points": to_points(egp), "other_price_egp": egp,
                           "room_type": room or "Standard Room", "amenities": amen, "source": source})
            kept += 1
        report.append(f"| {source} | {raw} | {dups} | {bad_price} | {kept} |")
        stats["raw"] += raw
        stats["dups"] += dups

    for h in hotels:
        h["image"] = f"h{h['id'] % 8 + 1}.jpg"       # 8 صور بنوزعها على الفنادق
    (HERE / "hotels_egypt.json").write_text(json.dumps(hotels, ensure_ascii=False), encoding="utf-8")

    cities = Counter(h["city"] for h in hotels)
    priced = sum(1 for h in hotels if h["price_points"])
    lines = [
        "# تقرير تنظيف الداتا", "",
        f"- صفوف خام: **{stats['raw']}**  ←  فنادق نظيفة: **{len(hotels)}** في **{len(cities)}** مدينة/منطقة",
        f"- مكرر اتشال: **{stats['dups']}**   |   فنادق لها سعر: **{priced}**   |   بدون سعر: **{len(hotels) - priced}**", "",
        "| المصدر | صفوف خام | مكرر اتشال | سعر غير منطقي اتشال | فنادق نظيفة |", "|---|---|---|---|---|", *report, "",
        "## الخطوات", "",
        "1. قراءة الملفين (Booking فيه سعر، TripAdvisor مفيهوش).",
        "2. استنتاج المدينة لفنادق TripAdvisor من الاسم/العنوان/الوصف/المحافظة، وتوحيد أسماء المدن.",
        "3. منع التكرار: مفتاح = الاسم + المدينة بعد تنظيفهم.",
        "4. تنظيف الأرقام: نجوم 1..5، تقييم 0..10 (TripAdvisor من 5 فنضربه x2)، مسافة بالكم، سعر بين 20 و60,000 جنيه.",
        "5. تفكيك المرافق لقائمة بدون تكرار.",
        "6. بناء وصف مقروء لفنادق Booking.",
        "7. تحويل السعر لنقاط: (السعر بالجنيه - 10%) ÷ 10 جنيه للنقطة.", "",
        "## أكثر المدن", "", "| المدينة | العدد |", "|---|---|", *[f"| {c} | {n} |" for c, n in cities.most_common(10)],
    ]
    (HERE / "cleaning_report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"تم: {len(hotels)} فندق نظيف من {stats['raw']} صف خام ({priced} لها سعر)")


if __name__ == "__main__":
    main()
