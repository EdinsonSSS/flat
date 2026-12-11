#!/usr/bin/env python3
"""Запасной путь для ЦИАН: конвертация сохранённой страницы (Ctrl+S,
«Веб-страница полностью») в выгрузку для merge_inbox.py.

Запуск: python scripts/extract_saved_cian.py "ЦИАН.html" \
            [--out data/inbox/cian-2026-12-11.json]

Данные лежат в window._cianConfig['frontend-serp'] — большой concat-массив
конфигов, внутри записи {"key": "initialState", "value": {...}} с
results.offers. Формат выгрузки: {"source": "cian", "savedAt": ISO,
"url": ..., "entities": [...]} — поля entity: id, url, price, area, rooms,
floor, floors, buildYear, street, house, lat, lon, published, isSold, isNew.
Личные данные (телефоны, пользователь) в выгрузку не попадают.
"""
import argparse, json, re, sys
from datetime import datetime, timezone

KEEP_KEYS = ["id", "url", "price", "area", "rooms", "floor", "floors",
             "buildYear", "street", "house", "lat", "lon", "published",
             "isSold", "isNew"]


def iter_concat_arrays(html):
    """Все JSON-массивы после window._cianConfig[...].concat( — баланс скобок."""
    for m in re.finditer(r"window\._cianConfig\[", html):
        j = html.find(".concat(", m.start())
        if j < 0 or j - m.start() > 300:
            continue
        s = html.find("[", j + 8)
        if s < 0 or s - j > 300:
            continue
        depth, q, esc, end = 0, None, False, None
        for k in range(s, len(html)):
            c = html[k]
            if q:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == q:
                    q = None
                continue
            if c in "\"'":
                q = c
            elif c in "[{(":
                depth += 1
            elif c in "]})":
                depth -= 1
                if depth == 0:
                    end = k + 1
                    break
        if end:
            yield html[s:end]


def extract_states(html):
    """Состояния с results.offers из всех конфиг-массивов страницы."""
    out = []
    for raw in iter_concat_arrays(html):
        try:
            arr = json.loads(raw)
        except Exception:
            continue
        for it in arr:
            if not isinstance(it, dict) or it.get("key") != "initialState":
                continue
            v = it.get("value") or {}
            if isinstance(v.get("results"), dict) and isinstance(v["results"].get("offers"), list):
                out.append(v)
    return out


def slim(o):
    bt = o.get("bargainTerms") or {}
    b = o.get("building") or {}
    g = o.get("geo") or {}
    street = house = None
    for p in g.get("address") or []:
        gt = p.get("geoType")
        if gt == "street":
            street = p.get("fullName") or p.get("name")
        elif gt == "house":
            house = p.get("fullName") or p.get("name")
    c = g.get("coordinates") or {}
    ta = o.get("totalArea")
    ent = {"id": o.get("id"),
           "url": (o.get("fullUrl") or "").split("?")[0],
           "price": bt.get("price"),
           "area": float(ta) if ta is not None else None,
           "rooms": o.get("roomsCount"),
           "floor": o.get("floorNumber"),
           "floors": b.get("floorsCount"),
           "buildYear": b.get("buildYear"),
           "street": street, "house": house,
           "lat": c.get("lat"), "lon": c.get("lng"),
           "published": o.get("creationDate"),
           "isSold": o.get("status") != "published",
           "isNew": bool(o.get("fromDeveloper")) or "new" in (o.get("category") or "").lower()}
    return {k: ent[k] for k in KEEP_KEYS if ent.get(k) is not None or k in ("id", "url", "price", "isSold", "isNew")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("html", help="сохранённая страница ЦИАН (.html)")
    ap.add_argument("--out", default=None,
                    help="куда писать JSON (по умолчанию cian-<дата>.json)")
    args = ap.parse_args()

    html = open(args.html, encoding="utf-8", errors="ignore").read()
    states = extract_states(html)
    if not states:
        raise SystemExit("в состоянии нет объявлений (results.offers) — это точно "
                         "страница выдачи ЦИАН, сохранённая целиком?")
    st = states[0]
    r = st["results"]
    total = r.get("totalOffers") or 0

    now = datetime.now(timezone.utc).isoformat()
    seen, out = set(), []
    for o in r["offers"]:
        if not isinstance(o, dict) or o.get("id") in seen:
            continue
        seen.add(o["id"])
        out.append(slim(o))

    sub = st.get("currentSubdomain") or "www"
    dump = {"source": "cian", "savedAt": now,
            "url": f"https://{sub}.cian.ru/",
            "collected": len(out), "totalInSearch": total,
            "entities": out}
    outp = args.out or f"cian-{now[:10]}.json"
    with open(outp, "w", encoding="utf-8") as f:
        json.dump(dump, f, ensure_ascii=False, indent=1)
    print(f"cian: {len(out)} объявлений из {total} -> {outp}")
    if len(out) < total:
        print(f"ВНИМАНИЕ: в выборке {total}, сохранена страница с {len(out)} — "
              f"обойди страницы выборки (Ctrl+S на каждой) или пользуйся букмарклетом")


if __name__ == "__main__":
    main()
