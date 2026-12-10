#!/usr/bin/env python3
"""Сохранённая страница Яндекс Недвижимости (Ctrl+S) -> выгрузка схемы Б.

Дублирует логику букмарклета: достаёт window.INITIAL_STATE из
<script id="initial_state_script">, отбирает поля объявлений и складывает
в data/inbox/*.json. Удобен для разовой конвертации старых сохранений
или если букмарклет сломался.

Запуск: python scripts/extract_saved_yandex.py "страница.html" [ещё.html ...] --out data/inbox/yandex-2026-12-10.json
Несколько файлов (страницы выборки) объединяются в одну выгрузку без дубликатов.
"""
import argparse, json, os, re, sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# поля, нужные merge_inbox.py; остальное (фото и т.п.) выкидываем
KEYS = ("offerId", "url", "price", "roomsTotal", "roomsTotalKey", "area",
        "floorsOffered", "floorsTotal", "flatType", "newBuilding",
        "creationDate", "updateDate")


def parse_state(txt):
    """JSON из текста скрипта: от первого '{' до последнего '}'."""
    a, b = txt.find("{"), txt.rfind("}") + 1
    if a < 0 or b <= a:
        raise ValueError("INITIAL_STATE не найден в скрипте")
    return json.loads(txt[a:b])


def strip_entity(e):
    o = {k: e[k] for k in KEYS if k in e}
    o["location"] = {"address": (e.get("location") or {}).get("address") or ""}
    return o


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("htmls", nargs="+", help="сохранённые .html страницы выборки")
    ap.add_argument("--out", required=True, help="путь выгрузки, напр. data/inbox/yandex-2026-12-10.json")
    ap.add_argument("--saved-at", default=None, help="дата выгрузки YYYY-MM-DD (по умолчанию — сегодня)")
    args = ap.parse_args()

    from datetime import date
    saved = args.saved_at or date.today().isoformat()

    ents, seen, pages = {}, [], 0
    for path in args.htmls:
        html = open(path, encoding="utf-8", errors="ignore").read()
        m = re.search(r'<script id="initial_state_script"[^>]*>([\s\S]*?)</script>', html)
        if not m:
            print(f"{os.path.basename(path)}: initial_state_script не найден — пропуск", file=sys.stderr)
            continue
        st = parse_state(m.group(1))
        so = (st.get("search") or {}).get("offers") or {}
        pager = so.get("pager") or {}
        for e in so.get("entities") or []:
            ents[e["offerId"]] = strip_entity(e)
        pages += 1
        seen.append(f"стр.{(pager.get('page') or 0) + 1}: {len(so.get('entities') or [])}")
        if not ents and not (so.get("entities") or []):
            print(f"{os.path.basename(path)}: объявлений нет (капча?)", file=sys.stderr)

    if not ents:
        print("Объявлений не найдено ни в одном файле", file=sys.stderr)
        sys.exit(1)

    dump = {"source": "yandex", "savedAt": saved + "T12:00:00Z",
            "url": "https://realty.yandex.ru/izhevsk/kupit/kvartira/",
            "entities": list(ents.values())}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    json.dump(dump, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"выгрузка: {args.out} — {len(ents)} объявлений ({'; '.join(seen)}; страниц: {pages})")


if __name__ == "__main__":
    main()
