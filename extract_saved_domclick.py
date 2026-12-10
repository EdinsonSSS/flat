#!/usr/bin/env python3
"""Запасной путь для Домклик: конвертация сохранённой страницы (Ctrl+S,
«Веб-страница полностью») в выгрузку для merge_inbox.py.

Запуск: python scripts/extract_saved_domclick.py "Домклик.html" \
            [--out data/inbox/domclick-2026-12-10.json]

Данные лежат в window.__SSR_STATE__ (JS-литерал с undefined — санитизируем).
Формат выгрузки: {"source": "domclick", "savedAt": ISO, "url": ..., "entities": [...]}
Поля entity: id, path, price, squarePrice, address{displayName},
objectInfo{area,rooms,floor}, house{floors,buildYear}, location{lat,lon},
publishedDate, updatedDate, isSold, hasDiscount, discountValue.
Личные данные (продавец, пользователь) в выгрузку не попадают.
"""
import argparse, json, re, sys
from datetime import datetime, timezone

MARK = "window.__SSR_STATE__="

KEEP_KEYS = ["id", "path", "price", "squarePrice", "publishedDate",
             "updatedDate", "isSold", "hasDiscount", "discountValue"]


def extract_state(html):
    i = html.find(MARK)
    if i < 0:
        raise SystemExit("не найден window.__SSR_STATE__ — это точно страница "
                         "выдачи Домклик (search), сохранённая целиком?")
    raw = html[i + len(MARK):]
    # JS-литерал: undefined -> null (в позициях значений; внутри строк не встречается)
    raw = re.sub(r"([:\[,]\s*)undefined\b", r"\1null", raw)
    st, _ = json.JSONDecoder().raw_decode(raw)
    return st


def slim_entity(e):
    o = {k: e[k] for k in KEEP_KEYS if k in e}
    addr = (e.get("address") or {}).get("displayName")
    if addr:
        o["address"] = {"displayName": addr}
    oi = e.get("objectInfo") or {}
    if oi:
        o["objectInfo"] = {k: oi[k] for k in ("area", "rooms", "floor") if k in oi}
    hz = e.get("house") or {}
    if hz:
        o["house"] = {k: hz[k] for k in ("floors", "buildYear") if k in hz}
    loc = e.get("location") or {}
    if loc.get("lat"):
        o["location"] = {"lat": loc["lat"], "lon": loc["lon"]}
    return o


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("html", help="сохранённая страница Домклик (.html)")
    ap.add_argument("--out", default=None,
                    help="куда писать JSON (по умолчанию domclick-<дата>.json)")
    args = ap.parse_args()

    html = open(args.html, encoding="utf-8", errors="ignore").read()
    st = extract_state(html)
    s = st.get("search") or {}
    page = ((s.get("pages") or {}).get("0")) or {}
    ent = page.get("entities") or {}
    ids = page.get("ids") or []
    if not ent:
        raise SystemExit("в состоянии нет объявлений (search.pages['0'].entities пуст)")

    now = datetime.now(timezone.utc).isoformat()
    seen, out = set(), []
    for iid in ids:
        e = ent.get(str(iid))
        if not e or e.get("id") in seen:
            continue
        seen.add(e.get("id"))
        out.append(slim_entity(e))

    total = s.get("paginationTotal") or len(out)
    dump = {"source": "domclick", "savedAt": now,
            "url": "https://izhevsk.domclick.ru/search?deal_type=sale&category=living&offer_type=flat",
            "collected": len(out), "totalInSearch": total,
            "entities": out}
    outp = args.out or f"domclick-{now[:10]}.json"
    with open(outp, "w", encoding="utf-8") as f:
        json.dump(dump, f, ensure_ascii=False, indent=1)
    print(f"domclick: {len(out)} объявлений из {total} -> {outp}")
    if len(out) < total:
        print(f"ВНИМАНИЕ: в выборке {total}, сохранена страница с {len(out)} — "
              f"обходи страницы выборки и конвертируй каждую, или пользуйся букмарклетом")


if __name__ == "__main__":
    main()
