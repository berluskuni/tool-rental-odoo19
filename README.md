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

Для перевода договора в статус **Paid** (`Оплачено`) отправьте POST-запрос на `/tool_rental/webhook/payment` с подписью `X-Signature`:

```bash
SECRET="change-me-webhook-secret"
URL="http://localhost:8080/tool_rental/webhook/payment"

# 1. Valid payment -> 200 OK ("idempotent": false, "state": "paid")
BODY_001='{"order_ref": "RENT/2026/0001", "amount": 500.00, "currency": "UAH", "status": "success", "transaction_id": "tx_demo_001"}'
SIG_001=$(printf '%s' "$BODY_001" | openssl dgst -sha256 -hmac "$SECRET" | awk '{print $NF}')

curl -i -s -X POST "$URL" \
  -H "Content-Type: application/json" \
  -H "X-Signature: $SIG_001" \
  --data-raw "$BODY_001"

# 2. Duplicate webhook with the same transaction_id -> 200 OK ("idempotent": true, "state": "paid")
curl -i -s -X POST "$URL" \
  -H "Content-Type: application/json" \
  -H "X-Signature: $SIG_001" \
  --data-raw "$BODY_001"

# 3. Invalid signature -> 401 Unauthorized
curl -i -s -X POST "$URL" \
  -H "Content-Type: application/json" \
  -H "X-Signature: 0000000000000000000000000000000000000000000000000000000000000000" \
  --data-raw "$BODY_001"

# 4. Transaction ID already used on another order -> 409 Conflict
BODY_CONFLICT='{"order_ref": "RENT/2026/0002", "amount": 500.00, "currency": "UAH", "status": "success", "transaction_id": "tx_demo_001"}'
SIG_CONFLICT=$(printf '%s' "$BODY_CONFLICT" | openssl dgst -sha256 -hmac "$SECRET" | awk '{print $NF}')

curl -i -s -X POST "$URL" \
  -H "Content-Type: application/json" \
  -H "X-Signature: $SIG_CONFLICT" \
  --data-raw "$BODY_CONFLICT"

# 5. Amount mismatch -> 422 Unprocessable Entity
BODY_MISMATCH='{"order_ref": "RENT/2026/0002", "amount": 999.00, "currency": "UAH", "status": "success", "transaction_id": "tx_demo_003"}'
SIG_MISMATCH=$(printf '%s' "$BODY_MISMATCH" | openssl dgst -sha256 -hmac "$SECRET" | awk '{print $NF}')

curl -i -s -X POST "$URL" \
  -H "Content-Type: application/json" \
  -H "X-Signature: $SIG_MISMATCH" \
  --data-raw "$BODY_MISMATCH"

---

## Запуск автотестов

Модуль покрыт unit- и интеграционными тестами (проверка бизнес-логики, прав доступа и HMAC-подписи вебхука):

```bash
make test
```

Тесты также автоматически запускаются в GitHub Actions при каждом `push` и `pull_request` в ветку `main`.

## Что исправлено по итогам проверки

- **Секреты и конфигурация:** убрали зашитые пароли и секреты из конфигов; пароли БД, `ODOO_ADMIN_PASSWD` и `ODOO_WEBHOOK_SECRET` подтягиваются из `.env` (шаблон — `.env.example`), а конфигурация собирается из `config/odoo.conf.template` при запуске.
- **Фиксация ставки в договорах:** суточная ставка копируется в строку заказа при подборе инструмента и создании строки, после чего не меняется при правке цены в каталоге; для уже существующих записей при обновлении модуля добавлен скрипт `post-migrate.py`.
- **Обработка повторных вебхуков:** добавлена уникальность идентификатора транзакции (`payment_reference`), блокировка заказа на время обработки и проверка повторов даже после статуса *Returned* — повторный запрос с тем же `transaction_id` возвращает `200 OK` (`"idempotent": true`), а дубль того же `transaction_id` на другой заказ отклоняется с конфликтом.
- **Запуск, лимиты и CI:**  добавлены лимиты памяти в шаблон конфига и переведён GitHub Actions на запуск `make test` при `push` в любую ветку.

### Защита от двойной выдачи при параллельных запросах

Сейчас доступность инструмента проверяется при переводе заказа в статус выдачи (`rented` / `paid`). Если два запроса на выдачу одного и того же инструмента придут одновременно, оба могут пройти проверку до фиксации изменений. Чтобы полностью закрыть этот случай, перед сменой статуса на выдачу нужно брать блокировку строки/заказа до сохранения статуса и повторно проверять доступность инструмента уже внутри заблокированного шага — тогда второй параллельный запрос получит отказ.

### Флаг запуска `-i tool_rental` и инициализация демоданных (`post_init_hook`)

Сейчас в команде запуска контейнера Odoo указан флаг `-i tool_rental`, чтобы при развёртывании с нуля (`docker compose down -v && docker compose up -d`) модуль автоматически устанавливался, отрабатывал `post_init_hook` и создавались демоданные (`RENT/2026/0001`, `RENT/2026/0002` и отдельные тестовые инструменты) «из коробки» без ручной настройки.

**Компромисс:** наличие `-i tool_rental` в команде запуска контейнера означает, что Odoo выполняет проход инициализации модуля при каждом перезапуске контейнера, а не только при первичной установке. Для этого тестового окружения приоритетом был гарантированный автозапуск на чистой базе при минимальных правках, поэтому текущая конфигурация оставлена максимально простой.

**Варианты доработки (опционально):**
1. **Условная инициализация через кастомный `entrypoint`:** перед запуском Odoo проверять, создана ли база и установлен ли модуль `tool_rental`; передавать `-i tool_rental` только при первом запуске, а при последующих рестартах стартовать обычный `odoo` без `-i`.
2. **Разделение первичной инициализации и основного сервиса:** вынести установку модуля в отдельный одноразовый шаг/сервис при разворачивании окружения, оставив основной контейнер Odoo без флага `-i`.

Если потребуется реализовать один из этих вариантов — готов добавить отдельным коммитом, в противном случае оставляем текущую рабочую схему.
