#!/usr/bin/env python3
"""Сбор объявлений о продаже квартир в Ижевске.
Запуск: python scripts/scraper.py [--sources restate,etagi] [--pages 3]
Результат: data/data.json, data/history.json, data/meta.json, data/changes.json
"""
import argparse, json, os, re, time, urllib.parse, urllib.request
from datetime import date

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
ETAGI_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
TODAY = date.today().isoformat()

MAX_PRICE_KEEP = 5_000_000   # храним объявления до этой цены (точные фильтры — на сайте)
ROOMS_KEEP = {0, 1, 2}       # студия=0
MAX_GEO_NEW = 40             # новых геокодов за прогон (лимиты Nominatim ~1/сек)

os.makedirs(DATA, exist_ok=True)


def http(url, headers=None, timeout=25):
    h = {"User-Agent": UA, "Accept-Language": "ru"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def load_json(name, default):
    p = os.path.join(DATA, name)
    if os.path.exists(p):
        try:
            return json.load(open(p, encoding="utf-8"))
        except Exception:
            pass
    return default


def save_json(name, obj):
    json.dump(obj, open(os.path.join(DATA, name), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)


def parse_title(name):
    """'1-комн квартира, 1-я Подлесная улица, 1, 34 м², 8/20 эт.' -> поля"""
    out = {"rooms": None, "area": None, "floor": None, "street": None, "house": None}
    m = re.match(r"\s*(студия|квартира-студия|\d-комн)", name.lower())
    if m:
        out["rooms"] = 0 if "студ" in m.group(1) else int(m.group(1)[0])
    m = re.search(r"([\d.,]+)\s*(?:м²|м2|кв\.?\s*м)", name)
    if m:
        out["area"] = float(m.group(1).replace(",", "."))
    m = re.search(r"(\d+)\s*/\s*(\d+)\s*(?:эт|этаж)", name)
    if m:
        out["floor"] = f"{m.group(1)}/{m.group(2)}"
    parts = [p.strip() for p in name.split(",")]
    for i, p in enumerate(parts):
        if re.search(r"(улица|проспект|переулок|бульвар)\s*$", p):
            st = re.sub(r"\s*(улица|проспект|переулок|бульвар)\s*$", "", p).strip()
            out["street"] = re.sub(r"^\d+-?(?:я|й|е)\s+", "", st)
            if i + 1 < len(parts) and re.match(r"^\d+[а-як]?$", parts[i + 1]):
                out["house"] = parts[i + 1]
            break
    return out


def norm_street(s):
    return re.sub(r"[\s\-\.]", "", (s or "").lower())


# ------------------- Источники -------------------

def src_restate(pages=3):
    """izhevsk.restate.ru — JSON-LD ItemList (структура проверена)."""
    cats = [("kupit-kvartiru-vtorichka-izhevsk", False),
            ("kupit-kvartiru-v-novostroyke-izhevsk", True),
            ("kupit-kvartiru-studiu-izhevsk", None),
            ("kupit-odnokomnatnuyu-kvartiru-izhevsk", None)]
    out = []
    for cat, is_new in cats:
        for page in range(1, pages + 1):
            url = f"https://izhevsk.restate.ru/{cat}/" + ("" if page == 1 else f"?page={page}")
            try:
                html = http(url)
            except Exception:
                break
            blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>',
                                html, re.S)
            items = []
            if blocks:
                try:
                    g = json.loads(blocks[0]).get("@graph", [])
                    il = [e for e in g if e.get("@type") == "ItemList"]
                    items = il[0].get("itemListElement", []) if il else []
                except Exception:
                    items = []
            if not items:
                break
            for el in items:
                it = el.get("item") or {}
                off = it.get("offers") or {}
                if not off.get("price"):
                    continue
                title = it.get("name", "")
                p = parse_title(title)
                if p["rooms"] is None and "студ" not in title.lower():
                    p["rooms"] = 1
                uid = re.search(r"-(\d+)/", it.get("url", ""))
                out.append({"id": f"restate-{uid.group(1) if uid else abs(hash(title)) % 10**8}",
                            "source": "restate",
                            "url": it.get("url", "").split("#")[0],
                            "title": title, "price": int(off["price"]),
                            "is_new": bool(is_new), **p})
            time.sleep(1)
    return out


def src_etagi(pages=1):
    """izh.etagi.com — каталог отдаёт JSON в var data/lists/flats.

    Защита: десктопный UA — всегда 403 (JS-челлендж), мобильный UA пускает,
    но выдерживает только одиночные запросы с нового IP (повторные → 403).
    Поэтому берём одну страницу каталога (~30 офферов) за прогон.
    """
    html = http("https://izh.etagi.com/vtorichnoe/", {"User-Agent": ETAGI_UA})
    return _etagi_parse(html)


def _etagi_parse(html):
    m = re.search(r"var data=(\{.*?\})\s*;?\s*</script>", html, re.S)
    if not m:
        return []
    try:
        flats = json.loads(m.group(1)).get("lists", {}).get("flats") or []
    except Exception:
        return []
    out = []
    for r in flats:
        try:
            price = int(str(r.get("price") or "").strip() or 0)
        except ValueError:
            price = 0
        if not price:
            continue
        rooms = r.get("rooms")
        if r.get("studio"):
            rooms = 0
        meta = r.get("meta") or {}
        street = meta.get("street")
        house = r.get("house_num") or r.get("house_address_number")
        floor, floors, area = r.get("floor"), r.get("floors"), r.get("square")
        rooms_txt = ("студия" if rooms == 0
                     else f"{rooms}-комн квартира" if rooms else "квартира")
        title = f"{rooms_txt}, {street or ''}"
        if house:
            title += f", д. {house}"
        if area:
            title += f", {area} м²"
        it = {"id": f"etagi-{r.get('object_id')}", "source": "etagi",
              "url": f"https://izh.etagi.com/realty/offer/{r.get('object_id')}/",
              "title": title.strip(', '), "price": price, "rooms": rooms,
              "area": float(area) if area else None,
              "floor": f"{floor}/{floors}" if floor and floors else None,
              "street": street, "house": str(house) if house else None,
              "is_new": bool(r.get("deadline_y") or meta.get("newcomplex"))}
        if r.get("la") and r.get("lo"):
            it["lat"], it["lon"] = float(r["la"]), float(r["lo"])
        out.append(it)
    return out


def src_mirkvartir(pages=2):
    """mirkvartir.ru — из облака жёсткий блок HAProxy (403 на всех хостах,
    проверено 2026-12-09). Оставлен для локальных прогонов run_local.py:
    с домашнего IP сайт обычно доступен. Парсим JSON-LD, при его отсутствии —
    пары price/url из встроенного JSON."""
    out = []
    base = "https://www.mirkvartir.ru/%D0%A3%D0%B4%D0%BC%D1%83%D1%80%D1%82%D1%81%D0%BA%D0%B0%D1%8F+%D0%A0%D0%B5%D1%81%D0%BF%D1%83%D0%B1%D0%BB%D0%B8%D0%BA%D0%B0/%D0%98%D0%B6%D0%B5%D0%B2%D1%81%D0%BA/"
    for page in range(1, pages + 1):
        url = base + ("" if page == 1 else f"?page={page}")
        try:
            html = http(url)
        except Exception:
            if page == 1 and not out:
                raise          # показать реальную ошибку в meta.json
            break
        ld = re.findall(r'<script type="application/ld\+json">(.*?)</script>',
                        html, re.S)
        parsed = False
        for block in ld:
            try:
                g = json.loads(block)
            except Exception:
                continue
            g = g if isinstance(g, list) else [g]
            for e in g:
                off = (e.get("offers") or {}) if isinstance(e, dict) else {}
                if off.get("price") and e.get("url"):
                    p = parse_title(e.get("name", ""))
                    out.append({"id": "mk-" + e["url"].rstrip("/").split("/")[-1][:20],
                                "source": "mirkvartir", "url": e["url"].split("#")[0],
                                "title": e.get("name", ""), "price": int(off["price"]),
                                "is_new": False, **p})
                    parsed = True
        if not parsed:
            for m in re.finditer(r'"price"\s*:\s*(\d+)[^}]*?"url"\s*:\s*"(https://www\.mirkvartir\.ru/[^"]+)"', html):
                out.append({"id": "mk-" + m.group(2)[-20:], "source": "mirkvartir",
                            "url": m.group(2), "title": "", "price": int(m.group(1)),
                            "rooms": None, "area": None, "floor": None,
                            "street": None, "house": None, "is_new": False})
        time.sleep(1)
    return out


SOURCES_CLOUD = {"restate": src_restate, "etagi": src_etagi, "mirkvartir": src_mirkvartir}


# ------------------- Геокодирование -------------------

def geocode(items):
    cache = load_json("geocode.json", {})
    n = 0
    for it in items:
        key = norm_street(it.get("street")) + "|" + str(it.get("house") or "")
        if it.get("lat"):
            continue
        if key in cache:
            it["lat"], it["lon"] = cache[key]
            continue
        if n >= MAX_GEO_NEW or not it.get("street") or not it.get("house"):
            continue
        q = f"Ижевск, {it['street']} {it['house']}"
        try:
            u = ("https://nominatim.openstreetmap.org/search?format=json&limit=1&q="
                 + urllib.parse.quote(q))
            d = json.loads(http(u, {"User-Agent": "izhevsk-flat-monitor/0.1"}))
            time.sleep(1.1)
            n += 1
            if d:
                ll = [float(d[0]["lat"]), float(d[0]["lon"])]
                cache[key] = ll
                it["lat"], it["lon"] = ll
        except Exception:
            time.sleep(1)
    save_json("geocode.json", cache)


# ------------------- Основной пайплайн -------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default="restate,etagi")   # mirkvartir — только локально (403 из облака)
    ap.add_argument("--pages", type=int, default=3)
    args = ap.parse_args()

    central = [norm_street(s) for s in load_json("central_streets.json", [])]
    old_items = {i["id"]: i for i in load_json("data.json", {"items": []}).get("items", [])}
    meta = load_json("meta.json", {"sources": {}})

    fresh = []
    for name in args.sources.split(","):
        name = name.strip()
        if not name or name not in SOURCES_CLOUD:
            continue
        t0 = time.time()
        try:
            got = SOURCES_CLOUD[name](pages=args.pages)
            meta["sources"][name] = {"ok": True, "count": len(got),
                                     "at": TODAY, "sec": round(time.time() - t0, 1),
                                     "err": None}
            fresh += got
        except Exception as e:
            meta["sources"][name] = {"ok": False, "count": 0, "at": TODAY,
                                     "sec": round(time.time() - t0, 1),
                                     "err": str(e)[:200]}

    # Источники, которые в этом прогоне не собирались (например, yandex из
    # ручных выгрузок схемы Б), не выбрасываем — их обновляет merge_inbox.py
    scraped = {s.strip() for s in args.sources.split(",") if s.strip()}
    merged = {k: v for k, v in old_items.items() if v.get("source") not in scraped}
    new_list, drops = [], []
    for it in fresh:
        if not it.get("price") or it["price"] > MAX_PRICE_KEEP:
            continue
        if it.get("rooms") is not None and it["rooms"] not in ROOMS_KEEP:
            continue
        pid = old_items.get(it["id"])
        hist = list(pid.get("price_history") or []) if pid else []
        if pid and pid.get("price") and pid["price"] != it["price"]:
            hist += [{"d": TODAY, "p": pid["price"]}]
            if it["price"] < pid["price"]:
                drops.append({"id": it["id"], "title": it["title"], "url": it["url"],
                              "was": pid["price"], "now": it["price"]})
        hist += [{"d": TODAY, "p": it["price"]}]
        it["price_history"] = hist[-30:]
        it["date_found"] = pid.get("date_found", TODAY) if pid else TODAY
        it["date_seen"] = TODAY
        st = norm_street(it.get("street"))
        it["district"] = "Центр" if st and any(st == c or c in st or st in c
                                               for c in central) else None
        if not pid:
            new_list.append({"id": it["id"], "title": it["title"],
                             "url": it["url"], "price": it["price"]})
        merged[it["id"]] = it

    items = list(merged.values())
    cut = date.today().toordinal() - 14
    items = [i for i in items
             if date.fromisoformat(i["date_seen"]).toordinal() >= cut]

    geocode(items)
    items.sort(key=lambda x: x.get("price") or 0)

    save_json("data.json", {"updated": f"{TODAY}T{time.strftime('%H:%M')}",
                            "items": items})
    save_json("meta.json", {"sources": meta["sources"],
                            "last_run": f"{TODAY}T{time.strftime('%H:%M')}"})
    save_json("changes.json", {"date": TODAY, "new": new_list[:50],
                               "price_drops": drops[:50]})

    h = load_json("history.json", {"dates": [], "median_pm2": [], "counts": []})
    pm2 = sorted(round(i["price"] / i["area"]) for i in items if i.get("area"))
    med = pm2[len(pm2) // 2] if pm2 else None
    if h["dates"] and h["dates"][-1] == TODAY:
        h["median_pm2"][-1], h["counts"][-1] = med, len(items)
    else:
        h["dates"].append(TODAY)
        h["median_pm2"].append(med)
        h["counts"].append(len(items))
    save_json("history.json", h)
    os.makedirs(os.path.join(DATA, "history"), exist_ok=True)
    save_json(f"history/{TODAY}.json", {"count": len(items), "median_pm2": med})

    print(f"OK {TODAY}: items={len(items)} new={len(new_list)} drops={len(drops)}")
    for s, v in meta["sources"].items():
        print(f"  {s}: ok={v['ok']} n={v['count']} err={v['err']}")


if __name__ == "__main__":
    main()
