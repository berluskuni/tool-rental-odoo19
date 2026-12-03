# Tool Rental Management Module (Odoo 19)

Кастомный модуль автоматизации проката строительного инструмента для **Odoo 19 Community Edition**, развёрнутый в Docker-окружении с **PostgreSQL 16** и реверс-прокси **Nginx**.

## Архитектура и стек

- **ERP:** Odoo 19.0
- **База данных:** PostgreSQL 16 (`odoo_tool_rental`)
- **Reverse Proxy:** Nginx (порт `8080`)
- **CI/CD:** GitHub Actions (`.github/workflows/ci.yml`)
- **Локализация:** Украинский интерфейс (`addons/tool_rental/i18n/uk.po`, `uk_UA`)

## Основной функционал

1. **Учёт инструмента и договоров аренды:**
  - Справочник инструментов с инвентарными номерами, суточной ставкой и контролем доступности.
  - Автоматическая нумерация договоров аренды по последовательности `RENT/YYYY/XXXX` (например, `RENT/2026/0001`).
  - Жизненный цикл заказа: `Draft` (Чернетка) → `Rented` (Видано) → `Paid` (Оплачено) → `Returned` (Повернуто), а также отмена (`Cancelled`).
  - Расчёт итоговой суммы аренды по позициям и сроку проката, фиксация фактической даты возврата и контроль просрочки (мастер возврата с расчётом пени).

2. **Ролевая модель доступа:**
  - `group_tool_rental_user` (*Прокат інструменту: Користувач*) — создание и ведение договоров аренды, оформление выдачи и возврата без права удаления записей и отмены договоров.
  - `group_tool_rental_manager` (*Прокат інструменту: Менеджер*) — полный доступ к справочникам, настройкам, отмене и удалению договоров.

3. **Платёжный вебхук (`HMAC-SHA256`):**
  - Эндпоинт `POST /tool_rental/webhook/payment` принимает уведомления об оплате в формате JSON.
  - Аутентификация запроса выполняется по заголовку `X-Signature` — шестнадцатеричному HMAC-SHA256 от сырого тела запроса (`raw body`) с использованием секрета из системного параметра `tool_rental.webhook_secret`.
  - Обеспечена идемпотентность по `transaction_id`: повторная отправка подтверждённой транзакции возвращает `200 OK` (`"idempotent": true`) без повторного изменения состояния заказа.

---

## Быстрый старт

### 1. Подготовка переменных окружения

Скопируйте шаблон конфигурации и при необходимости отредактируйте секреты:

```bash
cp .env.example .env
```

### 2. Запуск контейнеров

```bash
docker compose up -d --build
```

После запуска веб-интерфейс Odoo доступен по адресу:
- **URL:** `http://localhost:8080/web/login`
- **База данных:** `odoo_tool_rental` (выбор БД скрыт через `dbfilter = ^odoo_tool_rental$` и `list_db = False`)
- **Логин:** `admin`
- **Пароль:** `admin`

### 3. Загрузка украинской локализации (если требуется обновить переводы)

```bash
docker compose run --rm --no-deps odoo odoo \
  -c /etc/odoo/odoo.conf \
  -d odoo_tool_rental \
  --load-language=uk_UA \
  --i18n-overwrite \
  -u tool_rental \
  --stop-after-init \
  --no-http
docker compose restart odoo
```

---

## Проверка платёжного вебхука

Для перевода договора в статус **Paid** (`Оплачено`) отправьте POST-запрос на `/tool_rental/webhook/payment` с подписью `X-Signature`.

После развёртывания окружения в системе создаётся демо-договор `RENT/2026/0001` на сумму `75.00 USD` в статусе `draft`.

### 1. Проверка обработки ошибок (`401`, `404`, `422`)

```bash
SECRET="change-me-webhook-secret"
URL="http://localhost:8080/tool_rental/webhook/payment"

# 1. Неверная подпись -> 401 Unauthorized
BODY_BAD='{"order_ref": "RENT/2026/0001", "amount": 75.00, "currency": "USD", "status": "success", "transaction_id": "tx_demo_001"}'
curl -i -s -X POST "$URL" \
  -H "Content-Type: application/json" \
  -H "X-Signature: invalid_signature" \
  --data-raw "$BODY_BAD"

# 2. Неизвестный договор -> 404 Not Found
BODY_404='{"order_ref": "RENT/2026/9999", "amount": 75.00, "currency": "USD", "status": "success", "transaction_id": "tx_demo_404"}'
SIG_404=$(printf '\%s' "$BODY_404" | openssl dgst -sha256 -hmac "$SECRET" \vert{} awk '{print $NF}')
curl -i -s -X POST "$URL" \
  -H "Content-Type: application/json" \
  -H "X-Signature: $SIG_404" \
  --data-raw "$BODY_404"

# 3. Несовпадение суммы -> 422 Unprocessable Entity
BODY_MISMATCH='{"order_ref": "RENT/2026/0001", "amount": 999.00, "currency": "USD", "status": "success", "transaction_id": "tx_demo_002"}'
SIG_MISMATCH=$(printf '\%s' "$BODY_MISMATCH" | openssl dgst -sha256 -hmac "$SECRET" \vert{} awk '{print $NF}')
curl -i -s -X POST "$URL" \
  -H "Content-Type: application/json" \
  -H "X-Signature: $SIG_MISMATCH" \
  --data-raw "$BODY_MISMATCH"
```

### 2. Перевод демо-договора в `rented` и подтверждение оплаты (`200 OK`)

По умолчанию демо-договор `RENT/2026/0001` создаётся в статусе `draft` (черновик), а оплата по бизнес-логике принимается только для уже выданных договоров (`rented`). Чтобы протестировать успешную оплату через `curl` без захода в веб-интерфейс, сначала необходимо авторизоваться и перевести договор из `draft` в `rented` вызовом метода `action_issue`:

```bash
# 4. Авторизация администратора и сохранение cookie сессии
curl -s -c /tmp/odoo_cookie.txt -X POST "http://localhost:8080/web/session/authenticate" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","method":"call","params":{"db":"odoo_tool_rental","login":"admin","password":"admin"}}' > /dev/null

# 5. Перевод демо-договора RENT/2026/0001 (id=1) из draft в rented
curl -s -b /tmp/odoo_cookie.txt -X POST "http://localhost:8080/web/dataset/call_kw" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","method":"call","params":{"model":"tool.rental.order","method":"action_issue","args":[[1]],"kwargs":{}}}'

# 6. Валидная оплата -> 200 OK (договор переходит в paid)
SECRET="change-me-webhook-secret"
URL="http://localhost:8080/tool_rental/webhook/payment"
BODY_VALID='{"order_ref": "RENT/2026/0001", "amount": 75.00, "currency": "USD", "status": "success", "transaction_id": "tx_demo_001"}'
SIG_VALID=$(printf '\%s' "$BODY_VALID" | openssl dgst -sha256 -hmac "$SECRET" \vert{} awk '{print $NF}')

curl -i -s -X POST "$URL" \
  -H "Content-Type: application/json" \
  -H "X-Signature: $SIG_VALID" \
  --data-raw "$BODY_VALID"
```

## Запуск автотестов

Модуль покрыт unit- и интеграционными тестами (проверка бизнес-логики, прав доступа, параллельной выдачи, конфликтных транзакций и HMAC-подписи вебхука):

```bash
make test
```

Тесты также автоматически запускаются в GitHub Actions при каждом `push` и `pull_request` в ветку `main`.

## Что исправлено по итогам проверки

- **Секреты и конфигурация:** убрали зашитые пароли и секреты из конфигов; пароли БД, `ODOO_ADMIN_PASSWD` и `ODOO_WEBHOOK_SECRET` подтягиваются из `.env` (шаблон — `.env.example`), а конфигурация собирается из `config/odoo.conf.template` при запуске.
- **Фиксация ставки в договорах:** суточная ставка копируется в строку заказа при подборе инструмента и создании строки, после чего не меняется при правке цены в каталоге; для уже существующих записей при обновлении модуля добавлен скрипт `post-migrate.py`.
- **Обработка повторных вебхуков:** добавлена уникальность идентификатора транзакции (`payment_reference`), блокировка заказа на время обработки и проверка повторов даже после статуса *Returned* — повторный запрос с тем же `transaction_id` возвращает `200 OK` (`"idempotent": true`), а дубль того же `transaction_id` на другой заказ отклоняется с конфликтом.
- **Запуск, лимиты и CI:** добавлены лимиты памяти в шаблон конфига и переведён GitHub Actions на запуск `make test` при `push` в любую ветку.
### Миграция суточной ставки (`daily_rate`)

При миграции данных заполнение пустых или нулевых значений `daily_rate` в строках заказа (`tool_rental_order_line`) выполняется из **текущего** каталога инструментов (`tool_rental_item.daily_rate`).

### Миграция суточной ставки (`daily_rate`)

При обновлении модуля пустые или нулевые ставки в старых строках заказа (`tool_rental_order_line`) заполняются из **текущего** каталога инструментов (`tool_rental_item.daily_rate`).

**Почему нельзя восстановить старую ставку, которая действовала на момент оформления заказа:**
* Раньше ставка не записывалась в сам заказ, а каждый раз бралась напрямую из карточки инструмента.
* При изменении цены в каталоге старое значение просто перезаписывается новым, а история прошлых цен в базе не ведётся.
* Поэтому узнать, сколько стоила аренда в прошлом, уже невозможно — при миграции подставляется актуальная цена из каталога.

**Makefile остался -U odoo**
* Проверил Makefile — отдельного флага обновления модуля в самом вызове odoo там не было, а -U odoo относится к psql (пользователь БД odoo из .env), поэтому оставили его намеренно;