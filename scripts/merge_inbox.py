#!/usr/bin/env python3
"""Схема Б: слияние ручных выгрузок (букмарклет) в базу сайта.

Выгрузки кладутся в data/inbox/*.json (формат — см. extract_saved_yandex.py
или букмарклет со страницы README). Скрипт:
  1) нормализует записи Яндекса к формату data.json (студии, этаж, адрес);
  2) вливает их в текущую базу: обновление цен, история цены, снижения;
  3) отмечает обработанное в data/inbox_state.json (идемпотентно);
  4) обновляет changes.json / meta.json / history.json, геокодирует новые.

Запускается ПОСЛЕ scraper.py (в workflow порядок шагов соответствующий).
"""
import json, os, re, sys, time
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scraper import (BASE, DATA, TODAY, load_json, save_json, norm_street,
                     geocode, MAX_PRICE_KEEP, ROOMS_KEEP)

INBOX = os.path.join(DATA, "inbox")
KEEP_DAYS = 14   # сколько дней объявление живёт без новых выгрузок


def norm_entity(e, dump_date):
    """Запись Яндекса -> нормализованное объявление (или None)."""
    pr = e.get("price") or {}
    price = pr.get("valueForWhole") or pr.get("value")
    if not price:
        return None
    addr = (e.get("location") or {}).get("address") or ""
    street, house = None, None
    parts = [p.strip() for p in addr.split(",") if p.strip()]
    if len(parts) >= 2 and re.match(r"^\d+[а-яА-Яё]?$", parts[-1]):
        house, street = parts[-1], ", ".join(parts[:-1])
    elif parts:
        street = addr
    rooms = e.get("roomsTotal")
    if rooms is None and e.get("roomsTotalKey") == "studio":
        rooms = 0
    area = (e.get("area") or {}).get("value")
    fl = e.get("floorsOffered") or []
    floor = f"{fl[0]}/{e['floorsTotal']}" if fl and e.get("floorsTotal") else None
    head = ("студия" if rooms == 0
            else f"{rooms}-комн квартира" if rooms else "квартира")
    title = f"{head}, {street or ''}"
    if house:
        title += f", д. {house}"
    if area:
        title += f", {area} м²"
    it = {"id": f"yandex-{e.get('offerId')}", "source": "yandex",
          "url": ("https:" + e["url"]) if (e.get("url") or "").startswith("//") else e.get("url"),
          "title": title.strip(", "), "price": int(price), "rooms": rooms,
          "area": float(area) if area else None, "floor": floor,
          "street": street, "house": house,
          "is_new": e.get("flatType") == "PRIMARY" or bool(e.get("newBuilding"))}
    # собственная история цены Яндекса (trend/previous) — видна сразу
    hist = []
    if pr.get("previous") and pr.get("trend") in ("INCREASED", "DECREASED"):
        hist.append({"d": dump_date, "p": int(pr["previous"])})
    hist.append({"d": dump_date, "p": int(price)})
    it["_hist"] = hist
    return it


def main():
    state = load_json("inbox_state.json", {})
    os.makedirs(INBOX, exist_ok=True)
    # выгрузки ищем в data/inbox/ и в корне репо (веб-загрузка GitHub кладёт файлы в корень)
    cands = []
    for d, pref in ((INBOX, "inbox/"), (BASE, "")):
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if not f.endswith(".json") or f == "inbox_state.json":
                continue
            if d == INBOX or f.startswith("yandex-"):
                cands.append((os.path.join(d, f), pref + f))
    fresh_dumps = []
    for path, key in cands:
        fn = key
        try:
            d = json.load(open(path, encoding="utf-8"))
        except Exception as e:
            print(f"inbox: {fn}: битый JSON — пропуск ({e})")
            continue
        if d.get("source") != "yandex":
            continue
        saved = (d.get("savedAt") or "")[:10] or TODAY
        if state.get(fn, {}).get("savedAt") == saved:
            continue  # уже влито, идемпотентность
        fresh_dumps.append((fn, d, saved))

    if not fresh_dumps:
        print("merge_inbox: новых выгрузок нет")
        return

    items = {i["id"]: i for i in load_json("data.json", {"items": []}).get("items", [])}
    central = [norm_street(s) for s in load_json("central_streets.json", [])]
    changes = load_json("changes.json", {"date": TODAY, "new": [], "price_drops": []})
    new_list = {c["id"]: c for c in changes.get("new", [])}
    drops = {c["id"]: c for c in changes.get("price_drops", [])}
    n_new = 0

    for fn, d, saved in fresh_dumps:
        ok = 0
        for e in d.get("entities") or []:
            it = norm_entity(e, saved)
            if not it or it["price"] > MAX_PRICE_KEEP:
                continue
            if it["rooms"] is not None and it["rooms"] not in ROOMS_KEEP:
                continue
            hist = it.pop("_hist")
            old = items.get(it["id"])
            if old:
                ph = list(old.get("price_history") or [])
                last_p = ph[-1]["p"] if ph else old.get("price")
                if last_p and it["price"] != last_p:
                    ph.append({"d": saved, "p": last_p})
                    if it["price"] < last_p:
                        drops[it["id"]] = {"id": it["id"], "title": it["title"],
                                           "url": it["url"], "was": last_p,
                                           "now": it["price"]}
                if not ph or ph[-1]["p"] != it["price"] or ph[-1]["d"] != saved:
                    ph.append({"d": saved, "p": it["price"]})
                it["price_history"] = ph[-30:]
                it["date_found"] = old.get("date_found", saved)
            else:
                it["price_history"] = hist[-30:]
                it["date_found"] = saved
                n_new += 1
                new_list[it["id"]] = {"id": it["id"], "title": it["title"],
                                      "url": it["url"], "price": it["price"]}
            it["date_seen"] = saved
            st = norm_street(it.get("street"))
            it["district"] = ("Центр" if st and any(st == c or c in st or st in c
                              for c in central) else None)
            items[it["id"]] = it
            ok += 1
        state[fn] = {"savedAt": saved, "merged": ok}
        print(f"inbox: {fn}: влито {ok} объявлений (дата выгрузки {saved})")

    out = list(items.values())
    cut = date.today().toordinal() - KEEP_DAYS
    out = [i for i in out
           if date.fromisoformat(i["date_seen"]).toordinal() >= cut]
    geocode(out)
    out.sort(key=lambda x: x.get("price") or 0)

    save_json("data.json", {"updated": f"{TODAY}T{time.strftime('%H:%M')}",
                            "items": out})
    changes["date"] = TODAY
    changes["new"] = list(new_list.values())[:50]
    changes["price_drops"] = list(drops.values())[:50]
    save_json("changes.json", changes)

    meta = load_json("meta.json", {"sources": {}})
    ycount = sum(1 for i in out if i.get("source") == "yandex")
    meta["sources"]["yandex"] = {"ok": True, "count": ycount, "at": TODAY,
                                 "sec": None, "err": None}
    save_json("meta.json", meta)

    h = load_json("history.json", {"dates": [], "median_pm2": [], "counts": []})
    pm2 = sorted(round(i["price"] / i["area"]) for i in out if i.get("area"))
    med = pm2[len(pm2) // 2] if pm2 else None
    if h["dates"] and h["dates"][-1] == TODAY:
        h["median_pm2"][-1], h["counts"][-1] = med, len(out)
    else:
        h["dates"].append(TODAY)
        h["median_pm2"].append(med)
        h["counts"].append(len(out))
    save_json("history.json", h)
    save_json("inbox_state.json", state)

    print(f"merge_inbox: новых {n_new}, всего в базе {len(out)} "
          f"(yandex: {ycount})")


if __name__ == "__main__":
    main()
