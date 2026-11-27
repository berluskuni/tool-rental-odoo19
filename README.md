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
BODY='{"order_ref": "RENT/2026/0001", "amount": 500.00, "currency": "UAH", "status": "success", "transaction_id": "tx_demo_001"}'
SIGNATURE=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$SECRET" | awk '{print $NF}')

curl -i -X POST http://localhost:8080/tool_rental/webhook/payment \
  -H "Content-Type: application/json" \
  -H "X-Signature: $SIGNATURE" \
  -d "$BODY"
```

### Ожидаемые ответы

- **Успешная обработка (`200 OK`):**
  ```json
  {"status": "ok", "idempotent": false, "order_ref": "RENT/2026/0001", "state": "paid"}
  ```
- **Повторный запрос с тем же `transaction_id` (`200 OK`):**
  ```json
  {"status": "ok", "idempotent": true, "order_ref": "RENT/2026/0001", "state": "paid"}
  ```
- **Неверная или отсутствующая подпись (`401 Unauthorized`):**
  ```json
  {"status": "error", "message": "Invalid or missing signature"}
  ```

---

## Запуск автотестов

Модуль покрыт unit- и интеграционными тестами (проверка бизнес-логики, прав доступа и HMAC-подписи вебхука):

```bash
make test
```

Тесты также автоматически запускаются в GitHub Actions при каждом `push` и `pull_request` в ветку `main`.
