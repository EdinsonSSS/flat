#!/usr/bin/env python3
"""Email-дайджест через Resend (ключ в GitHub Secrets).
Читает data/changes.json, шлёт письмо о новых объявлениях и снижениях цены.
"""
import json, os, urllib.request

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
API = "https://api.resend.com/emails"


def fmt(items, header):
    if not items:
        return ""
    rows = "".join(
        f"<li><a href='{i['url']}'>{i.get('title') or i['id']}</a> — "
        f"{i.get('now', i.get('price')):,}".replace(",", " ")
        + (f" ₽ (было {i['was']:,} ₽)".replace(",", " ") if "was" in i else " ₽")
        + "</li>" for i in items)
    return f"<h3>{header}</h3><ul>{rows}</ul>"


def main():
    key = os.environ.get("RESEND_API_KEY")
    to = os.environ.get("EMAIL_TO")
    frm = os.environ.get("MAIL_FROM", "onboarding@resend.dev")
    if not key or not to:
        print("notify: секреты RESEND_API_KEY/EMAIL_TO не заданы — пропуск")
        return
    ch = json.load(open(os.path.join(DATA, "changes.json"), encoding="utf-8"))
    body = fmt(ch.get("new"), f"Новые объявления ({len(ch['new'])})") + \
           fmt(ch.get("price_drops"), f"Снижение цены ({len(ch['price_drops'])})")
    if not body:
        print("notify: изменений нет")
        return
    msg = json.dumps({
        "from": f"Flat Monitor <{frm}>",
        "to": [to],
        "subject": f"Квартиры Ижевск: {len(ch['new'])} новых, "
                   f"{len(ch['price_drops'])} со снижением цены — {ch['date']}",
        "html": body + "<p style='color:#888'>Автодайджест сайта мониторинга цен</p>"
    }).encode()
    req = urllib.request.Request(API, data=msg, method="POST",
                                 headers={"Authorization": f"Bearer {key}",
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        print("notify: письмо отправлено", r.status)


if __name__ == "__main__":
    main()
