# XMLRiver TOP-10 URL Parser

Скрипт читает:
- `mask.txt` — маска (первая строка, опционально),
- `keys.txt` — ключи (по одному на строку),

и формирует запрос:
- если маска есть: `"<mask> <key>"`
- если маска пустая/отсутствует: `"<key>"`

Результат:
- `top_urls.csv` (или имя из `--output`)
- колонка 1: `key`
- колонки 2-11: `url_1 ... url_10`

## Что нового в логике парсинга

- CSV пишется **на лету батчами** (размер батча = число потоков).
- После каждого батча данные сразу сохраняются на диск.
- Есть контроль дублей:
  - дубли внутри `keys.txt` пропускаются,
  - ключи, которые уже есть в первой колонке `top_urls.csv`, пропускаются при следующем запуске.
- Если часть запросов падает, успешные строки остаются в CSV, а ошибки пишутся в `parse_errors.log`.

## Безопасная настройка (для публичного репо)

1) Создайте локальный `.env` из шаблона:

```powershell
Copy-Item .env.example .env
```

2) Откройте `.env` и заполните только своими значениями:

```env
XMLRIVER_USER_ID=your_user_id
XMLRIVER_API_KEY=your_api_key
XMLRIVER_BASE_URL=https://xmlriver.com/search/xml
XMLRIVER_LR=213
XMLRIVER_LANGUAGE=
XMLRIVER_COUNTRY_ID=
XMLRIVER_LOC_ID=
XMLRIVER_DOMAIN_ID=
XMLRIVER_DEVICE=
```

Пояснения:
- `XMLRIVER_USER_ID` — ваш ID в XMLRiver
- `XMLRIVER_API_KEY` — ваш API ключ
- `XMLRIVER_BASE_URL` — endpoint API
- `XMLRIVER_LR` / `XMLRIVER_LANGUAGE` — язык/регион по правилам выбранного endpoint
- `XMLRIVER_COUNTRY_ID` — страна (если endpoint поддерживает параметр `country`)
- `XMLRIVER_LOC_ID` — локация/регион (если endpoint поддерживает параметр `loc`)
- `XMLRIVER_DOMAIN_ID` — домен поисковой системы (если поддерживается)
- `XMLRIVER_DEVICE` — тип устройства (`desktop`, `tablet`, `mobile`, если поддерживается)

Важно: XMLRiver имеет разные endpoint и не все параметры поддерживаются в каждом.  
Если API возвращает ошибку вида "Неверный параметр ...", удалите этот параметр из `.env`.

## Что уже защищено через `.gitignore`

В игнор добавлены:
- все `*.csv`, `*.txt`, `*.log`
- `.env`, `.env.*`
- `venv/`, `.venv/`
- Python-кэш

Исключения (разрешено хранить в репо):
- `requirements.txt`
- `.env.example`

## Установка

Создание окружения:

```powershell
python -m venv .venv
```

Активация в Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

Установка зависимостей:

```bash
pip install -r requirements.txt
```

## Запуск

```bash
python collect_top_urls.py
```

Скрипт перед стартом спрашивает число потоков `1..10`.

Доп. параметры:

```bash
python collect_top_urls.py --keys keys.txt --mask mask.txt --output top_urls.csv --delay 0.15
```

## Где искать CSV

CSV сохраняется в ту же папку, откуда запускаете команду (по умолчанию `pars-urls`), файл `top_urls.csv`.

`parse_errors.log` создается рядом, если были ошибки по отдельным ключам.

## Проверка перед публикацией

Перед `commit/push` проверьте:

```bash
git status --short
```

В списке не должно быть:
- `.env`
- `keys.txt` / `mask.txt`
- `*.csv`
- `parse_errors.log`

Если ключ уже где-то засветился, сразу перевыпустите API-ключ в XMLRiver и замените его в локальном `.env`.
