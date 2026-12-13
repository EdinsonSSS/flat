#!/usr/bin/env python3
"""Email-дайджест через обычный SMTP (Яндекс / Mail.ru — работает в России).

Секреты в GitHub Secrets:
  SMTP_USER     — адрес отправителя (например, ivanov@yandex.ru)
  SMTP_PASSWORD — «пароль приложения» почты (НЕ обычный пароль!)
  EMAIL_TO      — получатель (можно несколько через запятую)

Читает data/changes.json, шлёт письмо о новых объявлениях и снижениях цены.
В письмо попадают только квартиры не дороже MAX_PRICE_NOTIFY: в changes.json
записи дороже остаются (сайт фильтрует по-своему), а в письме их отрезаем.
"""
import json, os, smtplib, ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")

MAX_PRICE_NOTIFY = 2_500_000   # в письме — только квартиры не дороже этой суммы

# SMTP-серверы популярных провайдеров (порт 465, SSL)
HOSTS = {
    "yandex.ru": "smtp.yandex.ru",
    "ya.ru": "smtp.yandex.ru",
    "narod.ru": "smtp.yandex.ru",
    "mail.ru": "smtp.mail.ru",
    "inbox.ru": "smtp.mail.ru",
    "bk.ru": "smtp.mail.ru",
    "list.ru": "smtp.mail.ru",
    "internet.ru": "smtp.mail.ru",
    "gmail.com": "smtp.gmail.com",
}


def price_txt(n):
    """2_500_000 -> «2 500 000» (для темы и подвала письма)."""
    return f"{n:,}".replace(",", " ")


def within_budget(i):
    """Цена объявления в рамках бюджета: у новых — price, у снижений —
    новая цена now (упала в бюджет — значит, интересно)."""
    return (i.get("now") or i.get("price") or 0) <= MAX_PRICE_NOTIFY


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
    user = os.environ.get("SMTP_USER")
    pwd = os.environ.get("SMTP_PASSWORD")
    to = os.environ.get("EMAIL_TO")
    if not user or not pwd or not to:
        print("notify: секреты SMTP_USER/SMTP_PASSWORD/EMAIL_TO не заданы — пропуск")
        return
    ch = json.load(open(os.path.join(DATA, "changes.json"), encoding="utf-8"))
    all_new, all_drops = ch.get("new", []), ch.get("price_drops", [])
    new = [i for i in all_new if within_budget(i)]
    drops = [i for i in all_drops if within_budget(i)]
    skipped = len(all_new) + len(all_drops) - len(new) - len(drops)
    body = fmt(new, f"Новые объявления ({len(new)})") + \
           fmt(drops, f"Снижение цены ({len(drops)})")
    if not body:
        print("notify: изменений в бюджете нет"
              + (f" (пропущено {skipped} дороже {price_txt(MAX_PRICE_NOTIFY)} ₽)"
                 if skipped else ""))
        return
    domain = user.rsplit("@", 1)[-1].lower()
    host = HOSTS.get(domain, os.environ.get("SMTP_HOST", "smtp.yandex.ru"))
    msg = MIMEMultipart("alternative")
    msg["Subject"] = (f"Квартиры Ижевск (до {price_txt(MAX_PRICE_NOTIFY)} ₽): "
                      f"{len(new)} новых, {len(drops)} со снижением цены — {ch['date']}")
    msg["From"] = f"Flat Monitor <{user}>"
    msg["To"] = to
    html = body + (f"<p style='color:#888'>Автодайджест сайта мониторинга цен. "
                   f"В письме только квартиры до {price_txt(MAX_PRICE_NOTIFY)} ₽"
                   + (f", отфильтровано {skipped} дороже" if skipped else "")
                   + ".</p>")
    msg.attach(MIMEText(html, "html", "utf-8"))
    with smtplib.SMTP_SSL(host, 465, context=ssl.create_default_context(), timeout=30) as s:
        s.login(user, pwd)
        s.send_message(msg)
    print(f"notify: письмо отправлено через {host}: новых {len(new)}, "
          f"снижений {len(drops)}"
          + (f", пропущено {skipped} дороже {price_txt(MAX_PRICE_NOTIFY)} ₽"
             if skipped else ""))


if __name__ == "__main__":
    main()
