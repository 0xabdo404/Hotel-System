"""أسباب الترشيح: جمل قصيرة بتقول ليه الفندق مناسب، من بياناته الحقيقية."""

def reasons_for(r, fc, ar, label):
    """أسباب الترشيح — يكتب سطور قصيرة بتقول ليه الفندق مناسب من بياناته الحقيقية."""
    out, text = [], (r["amenities"] + " " + (r["description"] or "")).lower()
    if r["rating"] and fc["min_rating"] and r["rating"] >= fc["min_rating"]:
        out.append(f"{'تقييم' if ar else 'rating'} {r['rating']:g}")
    elif r["rating"] and r["rating"] >= 8.5:
        out.append(f"{'تقييم عالي' if ar else 'highly rated'} ({r['rating']:g})")
    if r["stars"] and fc["min_stars"] and r["stars"] >= fc["min_stars"]:
        out.append(f"{r['stars']} {'نجوم' if ar else 'stars'}")
    p = r["price_points"]
    if p and fc["max_points"] and p <= fc["max_points"]:
        out.append(f"{p} {'نقطة، داخل ميزانيتك' if ar else 'points, within your budget'}")
    elif p and fc["min_points"] and p >= fc["min_points"]:
        out.append(f"{p} {'نقطة' if ar else 'points'}")
    hits = [label[k] for k in fc["amenities"] if k.lower() in text and k in label]
    if hits:
        out.append(("فيه " if ar else "has ") + ", ".join(hits))
    return out[:4]


def price_text(f, ar):
    """نص السعر — يكتب السعر اللي الشات فهمه بالكلام (أكتر من / حتى / من إلى)."""
    lo, hi, unit = f["min_points"], f["max_points"], ("نقطة" if ar else "points")
    if lo and hi:
        return f"{'من' if ar else 'from'} {lo} {'إلى' if ar else 'to'} {hi} {unit}"
    if lo:
        return f"{'أكتر من' if ar else 'more than'} {lo} {unit}"
    if hi:
        return f"{'حتى' if ar else 'up to'} {hi} {unit}"
    return None
