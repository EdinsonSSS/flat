#!/usr/bin/env python3
"""Схема Б: слияние ручных выгрузок (букмарклет) в базу сайта.

Выгрузки кладутся в data/inbox/*.json (формат — см. extract_saved_yandex.py /
extract_saved_domclick.py или букмарклет со страницы bookmarklets.html).
Скрипт:
  1) нормализует записи Яндекса, Домклик и ЦИАН к формату data.json;
  2) вливает их в текущую базу: обновление цен, история цены, снижения;
     дубли между источниками (одна квартира на двух площадках) пропускаются;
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
SOURCES = ("yandex", "domclick", "cian")

# тип улицы после названия («Буммашевская улица») переставляем вперёд —
# Домклик и Яндекс пишут «улица Буммашевская», иначе склейка дублей не сработает
_STREET_TYPES = ("улица", "переулок", "проезд", "проспект", "бульвар")


def canon_street(s):
    s = (s or "").strip()
    for t in _STREET_TYPES:
        if s.lower().endswith(" " + t):
            return t + " " + s[: -(len(t) + 1)]
    return s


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


def norm_entity_dc(e, dump_date):
    """Запись Домклик -> нормализованное объявление (или None)."""
    price = e.get("price")
    if not price or e.get("isSold"):
        return None
    addr = (e.get("address") or {}).get("displayName") or ""
    parts = [p.strip() for p in addr.split(",") if p.strip()]
    if len(parts) > 1:          # первый элемент — город («Ижевск»), убираем
        parts = parts[1:]
    house, street = None, None
    if len(parts) >= 2 and re.match(r"^\d+[а-яА-Яё]?$", parts[-1], re.I):
        house, street = parts[-1], ", ".join(parts[:-1])
    elif parts:
        street = ", ".join(parts)
    oi = e.get("objectInfo") or {}
    rooms = oi.get("rooms")
    area = oi.get("area")
    hz = e.get("house") or {}
    floor = (f"{oi['floor']}/{hz['floors']}"
             if oi.get("floor") is not None and hz.get("floors") else None)
    head = ("студия" if rooms == 0
            else f"{rooms}-комн квартира" if rooms else "квартира")
    title = f"{head}, {street or ''}"
    if house:
        title += f", д. {house}"
    if area:
        title += f", {area} м²"
    url = e.get("path") or ""
    if url and not url.startswith(("http://", "https://")):
        # path бывает относительным («/buy/flat/1/») или без схемы («izhevsk.domclick.ru/…»)
        url = ("https://domclick.ru" + url) if url.startswith("/") else ("https://" + url)
    it = {"id": f"domclick-{e.get('id')}", "source": "domclick",
          "url": url, "title": title.strip(", "),
          "price": int(price), "rooms": rooms,
          "area": float(area) if area else None, "floor": floor,
          "street": street, "house": house, "is_new": False}
    loc = e.get("location") or {}
    if loc.get("lat"):           # Домклик отдаёт координаты сам
        it["lat"], it["lon"] = loc["lat"], loc["lon"]
    it["_hist"] = [{"d": dump_date, "p": int(price)}]
    return it


def norm_entity_cian(e, dump_date):
    """Запись ЦИАН -> нормализованное объявление (или None)."""
    price = e.get("price")
    if not price or e.get("isSold"):
        return None
    street = canon_street(e.get("street"))
    house = e.get("house")
    rooms = e.get("rooms")      # ЦИАН не размечает комнатность у части лотов
    area = e.get("area")
    fl, fls = e.get("floor"), e.get("floors")
    floor = (f"{fl}/{fls}" if fl is not None and fls else None)
    head = ("студия" if rooms == 0
            else f"{rooms}-комн квартира" if rooms else "квартира")
    title = f"{head}, {street or ''}"
    if house:
        title += f", д. {house}"
    if area:
        title += f", {area} м²"
    it = {"id": f"cian-{e.get('id')}", "source": "cian",
          "url": e.get("url") or "", "title": title.strip(", "),
          "price": int(price), "rooms": rooms,
          "area": float(area) if area else None, "floor": floor,
          "street": street, "house": house,
          "is_new": bool(e.get("isNew"))}
    if e.get("lat"):            # ЦИАН отдаёт координаты сам
        it["lat"], it["lon"] = e["lat"], e["lon"]
    it["_hist"] = [{"d": dump_date, "p": int(price)}]
    return it


NORM_BY_SOURCE = {"yandex": norm_entity, "domclick": norm_entity_dc,
                  "cian": norm_entity_cian}


def dup_key(it):
    """Ключ склейки дублей между источниками: адрес + комнатность + площадь.
    Берём последний сегмент улицы — Домклик добавляет приставку микрорайона
    («Татарбазар м-н, улица Чкалова»), Яндекс пишет без неё."""
    if not it.get("street") or not it.get("house") or it.get("rooms") is None:
        return None
    seg = it["street"].split(",")[-1].strip()
    area = round(float(it["area"]), 1) if it.get("area") else None
    return (norm_street(seg), str(it["house"]).lower(), it["rooms"], area)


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
            if d == INBOX or f.startswith(("yandex-", "domclick-", "cian-")):
                cands.append((os.path.join(d, f), pref + f))
    fresh_dumps = []
    for path, key in cands:
        fn = key
        try:
            d = json.load(open(path, encoding="utf-8"))
        except Exception as e:
            print(f"inbox: {fn}: битый JSON — пропуск ({e})")
            continue
        if d.get("source") not in SOURCES:
            continue
        saved = (d.get("savedAt") or "")[:10] or TODAY
        if state.get(fn, {}).get("savedAt") == saved:
            continue  # уже влито, идемпотентность
        fresh_dumps.append((fn, d, saved))

    if not fresh_dumps:
        print("merge_inbox: новых выгрузок нет")
        return

    items = {i["id"]: i for i in load_json("data.json", {"items": []}).get("items", [])}
    # устаревшие (не видны 14+ дней) выбрасываем ДО склейки дублей, чтобы
    # протухшая карточка Яндекса не блокировала свежую выгрузку Домклик
    cut0 = date.today().toordinal() - KEEP_DAYS
    items = {k: v for k, v in items.items()
             if date.fromisoformat(v.get("date_seen") or TODAY).toordinal() >= cut0}
    central = [norm_street(s) for s in load_json("central_streets.json", [])]
    # ключи существующих объявлений — для склейки дублей между площадками
    src_by_key = {}
    for i in items.values():
        k = dup_key(i)
        if k and i.get("id"):
            src_by_key[k] = (i["id"], i.get("source"))
    changes = load_json("changes.json", {"date": TODAY, "new": [], "price_drops": []})
    new_list = {c["id"]: c for c in changes.get("new", [])}
    drops = {c["id"]: c for c in changes.get("price_drops", [])}
    n_new = 0

    for fn, d, saved in fresh_dumps:
        ok = 0
        for e in d.get("entities") or []:
            it = NORM_BY_SOURCE[d["source"]](e, saved)
            if not it or it["price"] > MAX_PRICE_KEEP:
                continue
            if it["rooms"] is not None and it["rooms"] not in ROOMS_KEEP:
                continue
            k = dup_key(it)
            if k:
                ex_id, ex_src = src_by_key.get(k, (None, None))
                if ex_id and ex_id != it["id"] and ex_src != it["source"]:
                    continue    # та же квартира на другой площадке — одна карточка
                if not ex_id:
                    src_by_key[k] = (it["id"], it["source"])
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
    for src in SOURCES:
        cnt = sum(1 for i in out if i.get("source") == src)
        if cnt or src in meta["sources"]:
            meta["sources"][src] = {"ok": True, "count": cnt, "at": TODAY,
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

    by = {s: sum(1 for i in out if i.get("source") == s) for s in SOURCES}
    extra = sum(1 for i in out if i.get("source") not in SOURCES)
    print(f"merge_inbox: новых {n_new}, всего в базе {len(out)} "
          + ", ".join(f"{s}: {c}" for s, c in by.items() if c)
          + (f", прочие: {extra}" if extra else ""))


if __name__ == "__main__":
    main()
