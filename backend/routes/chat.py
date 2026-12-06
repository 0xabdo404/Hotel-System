"""الشات: /api/chat بيفهم الجملة ويرجّع الفنادق، و/api/ai/search بحث الـ AI (تقييمات + embeddings)."""

import html

from flask import jsonify, request

from ..ai_hooks import ai_bridge, model_search, semantic
from ..chat_rules.dictionaries import AMENITIES, CITY_AR
from ..chat_rules.followup import CONTEXT_KEYS, apply_context, clean_context
from ..chat_rules.llm import llm_filters
from ..chat_rules.parser import parse_chat
from ..chat_rules.reasons import price_text, reasons_for
from ..database import db
from ..wallet import Fail
from ..web import app, body, hotel_card, lang, like, say, search_hotels


def amenity_exists(con, key):
    """هل المرفق موجود؟ — يتأكد إن فندق واحد على الأقل في الداتا عنده المرفق."""
    return con.execute("SELECT 1 FROM hotels WHERE amenities LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\' LIMIT 1",
                       (like(key), like(key))).fetchone() is not None


ai_bridge.warm_up()                                   # تحميل الـ AI في الخلفية أول ما السيرفر يقوم
semantic.warm_up()                                    # وبحث المعنى كمان (لو المكتبة متثبّتة)
_ai_down_until = 0.0
_ai_pool = None


def ai_ranked_ids(con, message, seconds=6):
    """ترتيب الـ AI — يسأل خوارزمية الـ AI بمهلة 6 ثواني ويرجّع أرقام الفنادق، ولو تأخر يكمل من غيره."""
    global _ai_down_until, _ai_pool
    import time
    from concurrent.futures import ThreadPoolExecutor
    if time.time() < _ai_down_until:
        return []
    try:
        if not ai_bridge.ready():
            return []
        ai_bridge.warm_up()
        if not ai_bridge.loaded():                         # لسه بيتحمّل في الخلفية: الشات يكمل بدونه
            return []
        _ai_pool = _ai_pool or ThreadPoolExecutor(max_workers=1)
        names = [h["name"] for h in _ai_pool.submit(ai_bridge.search, message, 20).result(timeout=seconds)["hotels"]]
        return [r[0] for n in names for r in con.execute("SELECT id FROM hotels WHERE name=?", (n,))]
    except Exception as e:                                # noqa: BLE001  (بما فيها التأخير)
        print("AI skipped:", type(e).__name__, e)
        _ai_down_until = time.time() + 120               # ما نجرّبش تاني دقيقتين
        return []




def semantic_order(con, message, best):
    """ترتيب المعنى — يرتّب الفنادق بالأقرب لمعنى الجملة مع جودة الفندق."""
    found = semantic.search(message, 300)
    if not found:
        return best
    ids = [i for i, sim in found if sim >= 0.2]
    if not ids:
        return best
    sims = dict(found)
    marks = ",".join("?" * len(ids))
    quality = {r["id"]: ((r["rating"] or 0) * (r["rating_count"] or 0) + 7.5 * 20) / ((r["rating_count"] or 0) + 20)
               for r in con.execute(f"SELECT id, rating, rating_count FROM hotels WHERE id IN ({marks})", ids)}
    ids.sort(key=lambda i: -(0.75 * sims[i] + 0.25 * quality.get(i, 7.5) / 10))
    return ids + [i for i in best if i not in set(ids)]



@app.post("/api/chat")
def chat():
    """الشات — يفهم الجملة (قواعد + ذاكرة الحوار) ويرجّع أنسب الفنادق مع سبب كل ترشيح."""
    d = body()
    message = (d.get("message") or "").strip()[:500]
    if len(message) < 2:
        raise Fail("اكتب وصفاً لما تبحث عنه", "Describe what you are looking for")
    ctx = clean_context(d.get("context"))
    ar = lang() == "ar"
    with db() as con:
        cities = [r[0] for r in con.execute("SELECT DISTINCT city FROM hotels")]
        f = parse_chat(message, cities)
        ai = llm_filters(message, cities)               # لو Groq شغال بنزوّد بيه فهم الجملة
        if ai:
            rule_price = f["min_points"] or f["max_points"]       # لو القواعد فهمت السعر (أقل/أكتر/بين) نثق فيها، والـ LLM يكمّل بس
            for k, v in ai.items():
                if v and k != "city" and not (rule_price and k in ("min_points", "max_points")):
                    f[k] = v
            if f["min_points"] and f["max_points"] and f["min_points"] > f["max_points"]:
                f["min_points"] = None
            if ai.get("city") and not f["cities"]:
                f["cities"], f["city"] = [ai["city"]], ai["city"]
        followup = apply_context(f, ctx, message)           # "أرخص" / "أحسن تقييم" بعد طلب سابق
        missing = [k for k in f["amenities"] if not amenity_exists(con, k)]       # مرافق مفيش فندق في الداتا عنده
        f["amenities"] = [k for k in f["amenities"] if k not in missing]
        fc = {k: (list(v) if isinstance(v, list) else v) for k, v in f.items()}   # نسخة من الفلاتر قبل التخفيف (للأسباب وللحوار)
        best = [i for i, _ in model_search(message)]
        for hotel_id in ai_ranked_ids(con, message):       # جزء الـ AI (تقييمات + embeddings): بوقت أقصى عشان الشات ما يتعلّقش
            if hotel_id not in best:
                best.insert(0, hotel_id)
        best = semantic_order(con, message, best)          # بحث بالمعنى بالعربي والإنجليزي (لو الموديل جاهز)

        def search_cities():
            """بحث المدن — يجرّب المدن بالترتيب لحد ما يلاقي نتايج."""
            for city in (f["cities"] or [None]):
                f["city"] = city
                rows, total = search_hotels(con, f, "best", 1, 8, best)
                if total:
                    return rows, total, city
            return [], 0, None

        primary = f["cities"][0] if f["cities"] else None
        rows, total, used = search_cities()
        relaxed = []                                      # لو مفيش نتايج نخفّف الشروط واحد واحد
        label = {k: (a if ar else e) for k, e, a, _ in AMENITIES}
        while not total and f["amenities"]:               # المرافق: نشيل مرفق واحد كل مرة (مش كلهم) عشان نفضل أقرب ما يمكن لطلبه
            relaxed.append(label[f["amenities"].pop()])
            rows, total, used = search_cities()
        for keys, text in ((("min_rating",), ("التقييم", "rating")), (("min_stars",), ("النجوم", "stars")),
                           (("min_points", "max_points"), ("السعر", "price"))):
            if total or not any(f[k] for k in keys):
                continue
            for k in keys:
                f[k] = None
            relaxed.append(text[0] if ar else text[1])
            rows, total, used = search_cities()
    name = lambda c: CITY_AR.get(c, c) if ar else c  # noqa: E731
    known = [name(primary) if primary else None,
             f"{f['min_stars']}+ " + ("نجوم" if ar else "stars") if f["min_stars"] else None,
             f"{'تقييم' if ar else 'rating'} {f['min_rating']:g}+" if f["min_rating"] else None,
             price_text(f, ar),
             ", ".join(label[k] for k in f["amenities"]) if f["amenities"] else None]
    known = [x for x in known if x]
    lead = ("فهمت (كمّلت على طلبك السابق): " if ar else "I understood (continuing your last request): ") if followup else ("فهمت: " if ar else "I understood: ")
    reply = lead + " | ".join(known) if known else say("دي أنسب الفنادق لوصفك.", "Here are the best matches for your description.")
    if total and primary and used != primary:
        reply += "\n" + say(f"مفيش نتايج في {name(primary)} فجبتلك من {name(used)}.", f"No results in {name(primary)}, so these are from {name(used)}.")
    if relaxed:
        reply += "\n" + say("مفيش تطابق كامل فخففت: ", "No exact match, so I relaxed: ") + ", ".join(relaxed)
    if missing:
        reply += "\n" + say("مفيش بيانات في الداتا عن: ", "The data has nothing about: ") + ", ".join(label[k] for k in missing)
    if not total:
        reply = say("ما لقيتش فنادق مناسبة. جرّب وصفاً تانياً.", "I found no matching hotels. Try another description.")
    prices = sorted(r["price_points"] for r in rows if r["price_points"])
    context = {k: fc[k] for k in CONTEXT_KEYS if k in fc and fc[k]}
    if prices:
        context["ref_price"] = prices[len(prices) // 2]    # سعر مرجعي لكلمة "أرخص / أغلى" في الرسالة اللي بعدها
    return jsonify({"reply": reply, "context": context,
                    "hotels": [{**hotel_card(r), "reasons": reasons_for(r, fc, ar, label)} for r in rows]})


def ai_html(title, inner):
    """صفحة الـ AI — الهيكل (HTML) لصفحة اختبار الـ AI في المتصفح."""
    return ("<!doctype html><html lang='ar' dir='rtl'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{html.escape(title)}</title><style>body{{font-family:Cairo,Tahoma,Arial,sans-serif;background:#f8fafc;color:#111827;margin:0;padding:24px}}"
            ".w{max-width:860px;margin:0 auto}.c{background:#fff;border:1px solid #e5e7eb;border-radius:14px;padding:16px 18px;margin:12px 0}"
            ".m{color:#6b7280;font-size:.9rem}.ok{color:#15803d}.bad{color:#b91c1c}h1{font-size:1.4rem}h3{margin:0 0 4px}li{margin:4px 0}"
            ".t{display:inline-block;background:#e0ebff;color:#1d4ed8;border-radius:6px;padding:2px 9px;margin:2px;font-size:.82rem;font-weight:600}"
            f"form{{display:flex;gap:8px}}input{{flex:1;padding:10px;border:1px solid #d1d5db;border-radius:10px;font:inherit}}button{{padding:10px 18px;border:0;border-radius:10px;background:#2563eb;color:#fff;font:inherit;font-weight:700}}"
            f"</style></head><body><div class='w'><h1>{html.escape(title)}</h1>"
            "<form><input name='q' placeholder='romantic hotel with a rooftop pool' value=''><button>بحث</button></form>" + inner + "</div></body></html>")


def ai_result_html(text, out):
    """نتيجة الـ AI كصفحة — يعرض الفنادق والأدلة والتحذيرات بشكل مقروء."""
    p = out.get("parsed", {})
    parts = [f"<div class='c'><b>فهمت:</b> " + "".join(f"<span class='t'>{html.escape(a)}</span>" for a in p.get("aspects", []))
             + (f" <span class='t'>{html.escape(p['city'])}</span>" if p.get("city") else "")
             + (f" <span class='t'>تقييم {p['min_avg_score']}+</span>" if p.get("min_avg_score") else "")
             + f" <span class='m'>({'Gemini' if p.get('parser') == 'gemini' else 'قواعد'})</span></div>"]
    for h in out.get("hotels", []):
        ev = "".join(f"<li class='ok'>✔ <b>{html.escape(e['aspect'])}:</b> {html.escape(e['review'])}</li>" for e in h.get("evidence", []) if e.get("review"))
        miss = ", ".join(html.escape(e["aspect"]) for e in h.get("evidence", []) if not e.get("review"))
        w = h.get("warning")
        parts.append(f"<div class='c'><h3>{html.escape(h['name'])} <span class='m'>— {html.escape(str(h.get('city') or ''))} · تقييم {h['avg_score']} · درجة {h['score']}</span></h3>"
                     f"<ul>{ev}</ul>" + (f"<div class='m'>مفيش دليل على: {miss}</div>" if miss else "")
                     + (f"<div class='bad'>⚠ {html.escape(w['aspect'])}: {html.escape(w['review'])}</div>" if w else "") + "</div>")
    if not out.get("hotels"):
        parts.append("<div class='c'>مفيش نتايج. جرّب وصفاً تانياً بالإنجليزي.</div>")
    return ai_html("نتيجة الـ AI", "".join(parts))


@app.route("/api/ai/search", methods=["GET", "POST"])
def ai_search():
    """بحث الـ AI — يشغّل خوارزمية التقييمات ويرجّع JSON أو صفحة مقروءة للمتصفح."""
    wants_html = request.accept_mimetypes.best == "text/html" and request.args.get("format") != "json"
    text = (request.args.get("q") or body().get("message") or "").strip()[:500]
    try:
        if len(text) < 2:
            if wants_html:
                return ai_html("اختبار الـ AI", "<div class='c m'>اكتب وصف الفندق بالإنجليزي (مثلاً: quiet hotel near the beach for a family in Barcelona).</div>")
            raise Fail("اكتب وصفاً لما تبحث عنه", "Describe what you are looking for")
        if not ai_bridge.ready():
            raise Fail("جزء الـ AI لسه ملفاته مش موجودة (حط الـ csv في data/reviews والـ npy في ai/index)", "The AI files are missing (csv in data/reviews, npy in ai/index)", 503)
        ai_bridge.warm_up()
        if ai_bridge.state["status"] == "loading":
            raise Fail("جزء الـ AI لسه بيتحمّل، جرّب بعد دقيقة", "The AI part is still loading, try again in a minute", 503)
        out = ai_bridge.search(text, min(int(request.args.get("k", 10)), 30))
        return ai_result_html(text, out) if wants_html else jsonify(out)
    except Fail as e:
        if wants_html:
            return ai_html("اختبار الـ AI", f"<div class='c bad'>{html.escape(e.ar)}</div>"), e.code
        raise
    except Exception as e:  # noqa: BLE001
        print("AI error:", e)
        if wants_html:
            return ai_html("اختبار الـ AI", "<div class='c bad'>حصلت مشكلة في جزء الـ AI. بص في النافذة السودا بعد كلمة [AI].</div>"), 500
        raise Fail("حصلت مشكلة في جزء الـ AI", "The AI part hit an error", 500) from None
