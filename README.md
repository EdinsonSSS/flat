# Мониторинг цен квартир · Ижевск

Статический сайт для отслеживания бюджетных квартир (студии/1к/2к до 5 млн ₽, по умолчанию фильтр до 2,5 млн, «Центр» — по списку улиц). Хостинг — GitHub Pages, данные обновляются ежедневно GitHub Actions в 06:00 (Ижевск).

## Как включить (однократно)

1. **GitHub Pages**: Settings → Pages → Source: Deploy from a branch → Branch: `main` / root → Save.
2. **Email-дайджест** (опционально): Settings → Secrets and variables → Actions → New repository secret:
   - `RESEND_API_KEY` — ключ с [resend.com](https://resend.com) (бесплатно 100 писем/день);
   - `EMAIL_TO` — твоя почта;
   - `MAIL_FROM` — адрес отправителя (по умолчанию `onboarding@resend.dev`, писать может только на подтверждённый адрес аккаунта).
3. Проверка: вкладка **Actions** → «Обновление данных» → Run workflow.

## Авито и Яндекс Недвижимость

Блокируют облачные IP (Qrator/капча), поэтому собираются только локально, с домашнего IP:

```bash
python scripts/run_local.py --push
```

Пока этап 7 не реализован: движок Авито с Playwright будет добавлен отдельно. Облачные источники (Restate и др.) собираются автоматически.

## Структура

```
index.html, style.css, app.js   # сайт
data/data.json                  # актуальные объявления
data/history.json               # медианная цена ₽/м² по дням
data/meta.json                  # статус источников
data/central_streets.json       # список улиц «Центра» (редактируй при желании)
scripts/scraper.py              # сбор + фильтры + геокод OSM (кэш data/geocode.json)
scripts/notify.py               # Email-дайджест (Resend)
scripts/run_local.py            # локальный запуск + push
.github/workflows/update.yml    # ежедневный cron
```

## Фильтры «Центра»

В Ижевске нет административного Центрального района — «Центр» определяется списком улиц в `data/central_streets.json`. Дополняй/сокращай список — фильтр подхватит изменения после следующего сбора.
