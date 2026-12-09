#!/usr/bin/env python3
"""Email-дайджест через обычный SMTP (Яндекс / Mail.ru — работает в России).

Секреты в GitHub Secrets:
  SMTP_USER     — адрес отправителя (например, ivanov@yandex.ru)
  SMTP_PASSWORD — «пароль приложения» почты (НЕ обычный пароль!)
  EMAIL_TO      — получатель (можно несколько через запятую)

Читает data/changes.json, шлёт письмо о новых объявлениях и снижениях цены.
"""
import json, os, smtplib, ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")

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
    body = fmt(ch.get("new"), f"Новые объявления ({len(ch['new'])})") + \
           fmt(ch.get("price_drops"), f"Снижение цены ({len(ch['price_drops'])})")
    if not body:
        print("notify: изменений нет")
        return
    domain = user.rsplit("@", 1)[-1].lower()
    host = HOSTS.get(domain, os.environ.get("SMTP_HOST", "smtp.yandex.ru"))
    msg = MIMEMultipart("alternative")
    msg["Subject"] = (f"Квартиры Ижевск: {len(ch['new'])} новых, "
                      f"{len(ch['price_drops'])} со снижением цены — {ch['date']}")
    msg["From"] = f"Flat Monitor <{user}>"
    msg["To"] = to
    html = body + "<p style='color:#888'>Автодайджест сайта мониторинга цен</p>"
    msg.attach(MIMEText(html, "html", "utf-8"))
    with smtplib.SMTP_SSL(host, 465, context=ssl.create_default_context(), timeout=30) as s:
        s.login(user, pwd)
        s.send_message(msg)
    print("notify: письмо отправлено через", host)


if __name__ == "__main__":
    main()
