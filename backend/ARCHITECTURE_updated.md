# Архитектура MVP: конструктор опросов и форм

Основание: `Кейс1_Конструктор_опросов_и_форм.pdf`, MerlionTech / НИЯУ МИФИ. Документ описывает проектируемую систему, а не реализованные функции.

## 1. Границы MVP

- **Автор** создаёт опрос, редактирует название, описание, состав и порядок вопросов, публикует форму и получает ссылку. В кабинете он видит свои формы, сводку и отдельные заполненные анкеты.
- **Респондент** без аккаунта открывает `/f/{slug}`, заполняет форму, получает подтверждение отправки. Публичная ссылка не даёт доступа к результатам.
- Типы вопросов: `text`, `single_choice`, `multiple_choice`, `rating`. Для оценки используются целые числа, диапазон настраивается, по умолчанию 1–5.
- **Решение для MVP:** `draft → published`. Черновик может быть незаполненным; публикация проверяет готовность всей формы. Опубликованные название, описание, вопросы и варианты неизменяемы. Это исключает смешивание статистики по разным формулировкам. Если редактирование уже опубликованных форм станет обязательным, следует ввести неизменяемые версии и привязывать анкеты к версии, а не снимать блокировку.
- Публикация по ссылке означает «доступно любому, у кого есть ссылка», а не приватность. Нет каталога форм, аккаунтов, ролей, ветвления, совместного редактирования, экспорта и запрета на повторное прохождение. После публикации форма продолжает принимать ответы; закрытие сбора вне MVP. Если форма содержит персональные данные, автор должен не использовать учебный стенд для реального сбора: политика хранения и удаления данных не входит в MVP.

## 2. Архитектура и технологии

```mermaid
flowchart TD
    A[Автор: кабинет и редактор] --> UI[React SPA]
    R[Респондент: публичная форма] --> UI
    UI -->|JSON REST /api/v1| API[FastAPI: маршруты и схемы]
    API --> S[Сервисы: формы, публикация, ответы, результаты]
    S --> D[SQLAlchemy + SQLite]
```

Один репозиторий, один backend-процесс и одна БД. В production один origin для SPA и API: прокси раздаёт сборку React, маршруты SPA возвращают `index.html`, запросы `/api/` направляются в FastAPI. В разработке Vite проксирует `/api` к Uvicorn. Задачи аналитики выполняются по запросу SQL-агрегациями; очередь, кэш и отдельный сервис аналитики не нужны. Нужны healthcheck (`GET /healthz`) без доступа к данным и структурированные логи без cookie, токенов и тел анкет.

| Зона | Технологии и назначение |
| --- | --- |
| Backend | Python, FastAPI, Uvicorn, Pydantic: REST, схемы, валидация; синхронные обработчики для синхронной БД |
| Данные | SQLite, SQLAlchemy 2.x, Alembic: таблицы, транзакции, воспроизводимые миграции |
| Frontend | TypeScript, React, Vite, React Router; `fetch` и общий API-клиент для запросов и обработки ошибок |
| Графики | Горизонтальные столбцы для вариантов (можно на CSS); среднее и гистограмма для оценки. Свободный текст — в деталях анкет, без анализа текста |
| Контракт и качество | OpenAPI (`/openapi.json`), Swagger UI (`/docs`), pytest + FastAPI TestClient, Ruff, проверки TypeScript и сборка Vite, Git/GitHub Actions |

Предлагаемая структура:

```text
backend/
  app/
    main.py           # создание приложения, подключение маршрутов
    api/              # маршруты: private forms, public forms, results
    schemas/          # схемы запросов, ответов и ошибок
    services/         # бизнес-правила и границы транзакций
    db/               # модели, подключения и SQL-запросы
  migrations/
  tests/
frontend/
  src/
    api/              # клиент и типы контракта
    pages/            # кабинет, редактор, публичная форма, результаты
    components/       # поля вопросов, редактор вариантов, графики
```

Маршруты SPA: `/forms`, `/forms/{formId}/edit`, `/forms/{formId}/results`, `/forms/{formId}/results/{submissionId}`, `/f/{slug}`. Для опубликованной формы редактор показывает структуру в режиме чтения и позволяет скопировать ссылку.

## 3. Доступ без регистрации

Минимальное разделение авторов — анонимная сессия браузера, а не полноценная авторизация. При первом успешном `POST /forms` сервер создаёт автора и случайный непрозрачный токен сессии, если действующей сессии нет; в БД хранится только SHA-256-хеш токена (токен должен быть криптографически случайным, не UUID от клиента). Токен передаётся в cookie `HttpOnly; SameSite=Lax; Path=/api/v1`, в HTTPS-окружении также `Secure`. Срок жизни cookie и серверной сессии задаётся одной настройкой (например, 30 дней). На изменяющих авторских запросах сервер проверяет `Origin` относительно настроенного origin приложения, а production-конфигурация запрещает wildcard CORS. Это только прототип: для реального сервиса нужны email/OIDC-вход, восстановление доступа, logout/отзыв сессий и управление аккаунтом.

`GET /forms` без действующей сессии возвращает пустой список; остальные авторские запросы к конкретной форме без сессии — `401`, с чужим или неизвестным ID — `404`. Во всех запросах к результатам сервер проверяет владельца формы, а анкета ищется в пределах этой формы. `slug` — случайный уникальный URL-safe идентификатор, не секрет и не авторский ключ. Потеря cookie или истечение сессии означает потерю доступа к прежним формам; это ограничение прототипа нужно явно показать в интерфейсе. Публичные запросы не требуют авторской cookie.

## 4. REST API

Префикс всех маршрутов ниже: `/api/v1`. Запросы и ответы — JSON. Идентификаторы сущностей — UUID-строки, даты — ISO 8601 в UTC. Имена полей — `snake_case`.

| Метод и путь | Назначение | Успех |
| --- | --- | --- |
| `POST /forms` | Создать черновик; тело `{title, description?}` | `201`, представление формы и `Location` |
| `GET /forms?limit=20&offset=0` | Список своих форм: ID, заголовок, статус, даты, публичный путь после публикации | `200` |
| `GET /forms/{formId}` | Полная авторская схема, включая `revision`, статус, вопросы и варианты | `200` |
| `PUT /forms/{formId}` | Заменить редактируемые поля черновика целиком: `{revision, title, description, questions}`. Порядок задан массивами | `200`, обновлённая форма |
| `POST /forms/{formId}/publish` | Опубликовать черновик; тело `{revision}`. Вернуть статус, новую ревизию, `slug` и `public_path` | `200` |
| `GET /public/forms/{slug}` | Получить только опубликованную схему: название, описание, вопросы и настройки. Без данных автора и результатов | `200` |
| `POST /public/forms/{slug}/submissions` | Проверить и сохранить анкету целиком; обязательный `Idempotency-Key` позволяет повторить запрос без второй анкеты | `201` (или `200` для повторного идемпотентного запроса) |
| `GET /forms/{formId}/results/summary` | Количество анкет и агрегаты по вопросам опубликованной формы | `200` |
| `GET /forms/{formId}/submissions?limit=20&offset=0` | Список анкет: ID и время отправки | `200` |
| `GET /forms/{formId}/submissions/{submissionId}` | Одна анкета: ID, время, ответы; подписи берутся из неизменяемой схемы формы | `200` |

Списки возвращают `{items, total, limit, offset}`, `limit` от 1 до 100. Сортировка форм — `updated_at DESC, id DESC`, анкет — `submitted_at DESC, id DESC`. При одновременном добавлении строк offset-пагинация может смещаться; для MVP это допустимо. Публичный POST требует `Idempotency-Key` длиной 16–128 ASCII-символов: ключ хранится в отдельной таблице вместе с хешем тела запроса, статусом и результатом, имеет TTL (например, 24 часа), а повтор с тем же ключом и другим телом получает `409`. Это защищает от дубля при таймауте клиента; одно только отключение кнопки не защищает от повторного HTTP-запроса.

### Редактор и публикация

`POST /forms` создаёт форму с `revision=1` и пустым массивом вопросов. В `PUT` массивы `questions` и `options` определяют позиции с нуля; отсутствие ранее сохранённого элемента в полном запросе означает его удаление из черновика. Для новых вопросов и вариантов клиент генерирует UUID; сервер проверяет уникальность и принадлежность существующих ID. При смене типа несовместимые поля удаляются. Пример фрагмента тела `PUT` (UUID приведены для иллюстрации):

```json
{
  "revision": 1,
  "title": "Обратная связь по практикуму",
  "description": "Займёт две минуты",
  "questions": [
    {
      "id": "888ca6ad-bef3-46bc-9d5b-beb8fb2b1132",
      "type": "rating",
      "title": "Как вы оцените практикум?",
      "required": true,
      "rating_min": 1,
      "rating_max": 5
    }
  ]
}
```

`single_choice` и `multiple_choice` передают `options: [{id, label}, ...]`; у `text` нет ни вариантов, ни границ оценки. `PUT` и публикация проверяют `revision` и `draft` в одной транзакции с изменением и увеличивают ревизию на 1 при успехе. При конфликте интерфейс предлагает перезагрузить форму перед повтором, а не затирает чужое сохранение из другой вкладки. `PUT` разрешает пустые заголовки вопросов и незаполненные варианты в процессе работы; публикация требует хотя бы один вопрос, непустые заголовки формы и вопросов, минимум два непустых и различных после `trim` варианта у вопроса с выбором и корректные границы оценки. Повторная публикация уже опубликованной формы должна быть безопасным `409` с понятным кодом `form_already_published`, а не повторно генерировать `slug`.

### Отправка анкеты

```json
{
  "answers": [
    {
      "question_id": "888ca6ad-bef3-46bc-9d5b-beb8fb2b1132",
      "rating_value": 4
    }
  ]
}
```

У ответа ровно одно поле значения: `text_value` (строка), `option_ids` (массив UUID; ровно один для `single_choice`, один или больше для `multiple_choice`) или `rating_value` (строго целое число в диапазоне вопроса). Необязательный вопрос можно пропустить, не передавая его вовсе. Пустой после `trim` текст и пустой массив вариантов не считаются ответом и не принимаются. API отклоняет повторные `question_id`, повторные варианты, неизвестные вопросы и варианты не из данного вопроса, неверный тип значения и пропуск обязательного вопроса. Запись анкеты и всех её ответов атомарна. Каждый успешно обработанный POST создаёт анкету, кроме повторной доставки с тем же `Idempotency-Key`. Интерфейс отключает двойное нажатие и передаёт ключ, созданный до первого запроса; автоматический retry разрешён только с тем же ключом.

### Ошибки и лимиты

Единый формат, включая ошибки Pydantic: `{"error":{"code":"validation_error","message":"Проверьте ответы","details":[{"path":"answers.0.rating_value","code":"out_of_range"}]}}`. `401` — нет сессии автора; `403` — отклонён `Origin` или запрос запрещён политикой; `404` — нет доступного ресурса (в том числе публичной схемы черновика); `409` — конфликт ревизии, состояния или идемпотентности; `422` — ошибка тела запроса или правил публикации/ответа; `413` — превышен лимит тела; `429` — ограничена частота запросов. Для публичного API rate limit должен быть включён на production, а не оставлен только «если настроено».

Предлагаемые лимиты MVP, не требования кейса: заголовок формы 200 символов, описание 2 000, до 100 вопросов, заголовок вопроса 500, до 30 вариантов по 200 символов, текстовый ответ до 5 000 символов. Для оценки: `0 <= rating_min < rating_max <= 10`. Лимит HTTP-тела 8 МиБ на прокси; он не заменяет лимиты полей и массивов, которые проверяет API.

## 5. Модель SQLite

```mermaid
erDiagram
    AUTHORS ||--o{ FORMS : owns
    FORMS ||--o{ QUESTIONS : contains
    QUESTIONS ||--o{ QUESTION_OPTIONS : offers
    FORMS ||--o{ SUBMISSIONS : receives
    SUBMISSIONS ||--o{ ANSWERS : contains
    QUESTIONS ||--o{ ANSWERS : answered_by
    ANSWERS ||--o{ ANSWER_OPTIONS : selects
    QUESTION_OPTIONS ||--o{ ANSWER_OPTIONS : selected_as
    FORMS ||--o{ SUBMISSION_IDEMPOTENCY : deduplicates
    SUBMISSIONS ||--o| SUBMISSION_IDEMPOTENCY : resolves
```

`PK` — первичный ключ, `FK` — внешний, `UQ` — уникальность. UUID и даты хранятся как `TEXT`; даты записываются единой UTC-строкой фиксированного формата. Все поля обязательны, кроме отмеченных `NULL`. `required` хранится как `INTEGER` (`0/1`).

| Таблица | Поля и ограничения |
| --- | --- |
| `authors` | `id PK`, `session_token_hash UQ`, `session_expires_at`, `created_at` |
| `forms` | `id PK`, `owner_id FK→authors.id`, `title`, `description`, `status` (`draft`/`published`), `revision INTEGER >= 1`, `slug NULL UQ`, `created_at`, `updated_at`, `published_at NULL`; черновик не имеет `slug` и времени публикации, у опубликованной формы заполнены оба |
| `questions` | `id PK`, `form_id FK→forms.id`, `type`, `title`, `required`, `position INTEGER >= 0`, `rating_min NULL`, `rating_max NULL`; `UQ(form_id, position)`, `UQ(id, form_id)`; границы заполнены и допустимы только для `rating` |
| `question_options` | `id PK`, `question_id FK→questions.id`, `label`, `position INTEGER >= 0`; `UQ(question_id, position)`, `UQ(id, question_id)` |
| `submissions` | `id PK`, `form_id FK→forms.id`, `submitted_at`; `UQ(id, form_id)`; повторная доставка определяется через отдельную `submission_idempotency` (см. ниже) |
| `answers` | `id PK`, `submission_id`, `form_id`, `question_id`, `text_value NULL`, `rating_value INTEGER NULL`; `UQ(submission_id, question_id)`, `UQ(id, question_id)`; оба значения не могут быть заполнены одновременно; для выбора оба `NULL` |
| `answer_options` | `answer_id`, `question_id`, `option_id`; составной `PK(answer_id, option_id)` |
| `submission_idempotency` | `form_id FK→forms.id`, `idempotency_key`, `request_hash`, `submission_id NULL`, `response_status`, `created_at`; `PK(form_id, idempotency_key)`, `UQ(submission_id, form_id)`, индекс/очистка по `created_at`; составной FK `(submission_id, form_id) → submissions(id, form_id)` |

Для `submission_idempotency` `submission_id` заполняется в той же транзакции, что и анкета; до завершения транзакции конкурентный запрос с тем же ключом блокируется или получает повтор результата после commit. Хеш тела нужен, чтобы тот же ключ нельзя было незаметно применить к другой анкете.

Ключевые составные FK (в скобках порядок колонок):

- `answers(submission_id, form_id) → submissions(id, form_id)` и `answers(question_id, form_id) → questions(id, form_id)` — нельзя записать ответ на вопрос другой формы.
- `answer_options(answer_id, question_id) → answers(id, question_id)` и `answer_options(option_id, question_id) → question_options(id, question_id)` — нельзя записать вариант от другого вопроса.

Составные `UQ` на родительских таблицах нужны SQLite для таких ссылок, хотя `id` сам по себе уникален. `CHECK` и `NOT NULL` обеспечивают локальные ограничения. В сервисе остаются межстрочные правила: тип значения соответствует вопросу, у одиночного выбора ровно один вариант, оценка в пределах вопроса, заполнены обязательные вопросы, анкеты принимаются только для опубликованной формы. Так как эти правила зависят от нескольких строк и состояния формы, нельзя считать одних SQL `CHECK` достаточной защитой: валидатор должен читать опубликованную схему в той же транзакции, которая создаёт анкету.

Индексы поверх `PK`/`UQ`: `forms(owner_id, updated_at DESC, id DESC)`, `submissions(form_id, submitted_at DESC, id DESC)`, `answers(question_id)`, `answer_options(option_id)`. Удаление вариантов при удалении вопроса черновика — `ON DELETE CASCADE` для `question_options.question_id`; ссылки на данные с ответами — `RESTRICT`, публичного удаления форм и анкет нет. Поскольку в черновике нет анкет, для `PUT` можно удалить старый набор вопросов и вставить новый со стабильными UUID в одной транзакции: это также исключает временные конфликты уникальных позиций при перестановке.

`PRAGMA foreign_keys=ON` — при открытии каждого соединения; `journal_mode=WAL` — при настройке файла БД; `busy_timeout` — на каждом соединении. Для записи держать короткие транзакции, при сохранении/публикации брать блокировку записи до чтения состояния (`BEGIN IMMEDIATE` либо эквивалентная реализация с условным `UPDATE`). Хранить файл БД на постоянном локальном томе и создавать резервные копии через SQLite Backup API. SQLite подходит для одного учебного инстанса; при необходимости нескольких инстансов с общей БД или высокой конкуренции записи — переход на PostgreSQL.

## 6. Аналитика

Общий объём — `COUNT` строк `submissions` формы, не количество строк в `answers`. Для каждого вопроса возвращаются `question_id`, `type`, `answered_count` и `skipped_count = total_submissions - answered_count`. Группировки выполняются раздельно, чтобы соединение с таблицей вариантов не размножало строки ответов.

| Тип | Агрегат и отображение |
| --- | --- |
| `text` | Число заполненных и пропущенных; сами тексты — только в деталях анкет |
| `single_choice`, `multiple_choice` | `options: [{option_id, count}]` в порядке формы; включить варианты с `count=0`. Доля при показе процентов: `count / answered_count`; у множественного выбора сумма долей может превышать 100% |
| `rating` | `average` по фактически оставленным оценкам, `distribution: [{value, count}]` по всему диапазону. При отсутствии значений среднее `null`, а не `0`; округление для отображения делает UI |

Для формы без анкет сводка сохраняет структуру вопросов, показывает нули и `average: null` для оценок. Рекомендуемая форма ответа: `{total_submissions, questions: [{question_id, type, answered_count, skipped_count, options?, average?, distribution?}]}`; `options` содержит также варианты с нулевым числом, `distribution` — весь диапазон оценки. Для графиков нужны текстовые числа и подписи, чтобы значения были доступны не только по цвету или наведению.

## 7. Реализация и критерии приёмки

1. **Основа:** поднять FastAPI и React, настроить `/api/v1`, миграции SQLite и сборку в GitHub Actions. Опубликовать схемы запросов и ответов через OpenAPI, согласовать их до параллельной работы над frontend и backend.
2. **Редактор:** сессия автора, список, создание, полное сохранение, изменение порядка, публикация. Проверка: незаполненная форма сохраняется как черновик, но не публикуется; устаревшая ревизия не перезаписывает данные; опубликованная структура неизменяема.
3. **Прохождение:** публичный экран и отправка всех четырёх типов. Проверка: черновик недоступен по публичному API; неизвестные ID и невалидные ответы не оставляют ни анкеты, ни части ответов в БД; валидная анкета сохраняется после перезапуска приложения.
4. **Результаты:** сводка, графики, список и детализация. Проверка: фиксированный набор анкет даёт ожидаемые нули, суммы и среднее; варианты из `multiple_choice` не увеличивают число анкет; чужой автор не видит ни сводку, ни отдельную анкету.
5. **Безопасность и демонстрация:** включить HTTPS, production rate limit на публичные GET/POST, CSP и запрет framing (`frame-ancestors 'none'`), ограниченный CORS, не логировать тела ответов, cookie и токены, не собирать реальные чувствительные данные в учебной демонстрации. Для анонимной авторской cookie достаточно `SameSite=Lax` только при одном origin; если frontend и API разводятся по site/origin, нужно явно добавить CSRF-токен и не полагаться на CORS как на CSRF-защиту. Сквозной сценарий: создать → опубликовать → открыть по ссылке → отправить → увидеть обновление сводки и анкету.

Минимум CI: `ruff check`, `ruff format --check`, `pytest`, проверка типов и production-сборка фронтенда. Интеграционные тесты API используют отдельную временную SQLite БД с применёнными миграциями и включёнными внешними ключами.

## 8. Логирование и наблюдаемость: FastAPI → Filebeat → Elasticsearch → Kibana

### 8.1. Цель и границы решения

Для MVP вводится централизованный сбор структурированных backend-логов:

```mermaid
flowchart TD
    API[FastAPI] -->|Python logging| JSON[JSON Lines файл]
    API -->|те же записи| STDOUT[stdout контейнера]
    JSON -->|общий Docker volume| FB[Filebeat]
    FB -->|Bulk API| ES[Elasticsearch]
    ES --> KB[Kibana: Discover и Dashboards]
```

Backend **не подключается к Elasticsearch напрямую** и не ждёт подтверждения индексации при обработке HTTP-запроса. Приложение пишет события локально в JSON Lines-файл и stdout; Filebeat независимо читает файл и доставляет события в Elasticsearch. Временная недоступность Elasticsearch не должна останавливать создание форм или приём анкет.

Для MVP используется один Filebeat, один узел Elasticsearch в режиме `single-node` и Kibana. Это учебная/локальная конфигурация, а не отказоустойчивая production-инсталляция. Все компоненты Elastic Stack должны иметь одинаковую закреплённую версию (`STACK_VERSION`); не использовать `latest`.

**Разделение ответственности:**

- FastAPI и сервисы формируют события и безопасные поля.
- Python `logging` сериализует записи в JSON.
- Filebeat читает файл, разбирает JSON и отправляет документы.
- Elasticsearch индексирует документы и обеспечивает поиск.
- Kibana предоставляет интерфейс поиска и визуализации.
- Docker Compose запускает инфраструктуру локально.

Не добавлять очередь, отдельный logging API или прямой Elasticsearch-клиент в бизнес-сервисы.

### 8.2. Каталог файлов

Дополнить репозиторий следующими файлами:

```text
project/
├── docker-compose.yml
├── .env.example
├── .gitignore
├── filebeat/
│   └── filebeat.yml
└── backend/
    └── app/
        └── core/
            ├── __init__.py
            ├── request_context.py
            ├── logging.py
            └── middleware.py
```

`backend/app/core/__init__.py` может быть пустым. Если `docker-compose.yml` уже существует, не заменять его целиком: перенести в него сервисы Elasticsearch, Kibana и Filebeat, общий volume и соответствующие настройки backend.

### 8.3. Схема одного события

Каждая запись — отдельный JSON-объект на одной строке. Минимальный формат:

```json
{
  "@timestamp": "2026-12-05T10:00:00+00:00",
  "level": "INFO",
  "logger": "app.http",
  "message": "HTTP request completed",
  "service": "forms-api",
  "environment": "development",
  "event": "request_completed",
  "request_id": "c0b9f1d0-5d4c-4a64-a5d1-1b9e8d7f0a12",
  "method": "POST",
  "path": "/api/v1/forms",
  "status_code": 201,
  "duration_ms": 14.5
}
```

| Поле | Тип | Назначение |
| --- | --- | --- |
| `@timestamp` | date | Время события в UTC; поле времени Elasticsearch/Kibana |
| `level` | keyword | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `logger` | keyword | Имя Python logger |
| `message` | text | Короткое человекочитаемое описание |
| `service` | keyword | Постоянное имя сервиса: `forms-api` |
| `environment` | keyword | `development`, `test` или `production` |
| `event` | keyword | Стабильное машинное имя события, например `form_published` |
| `request_id` | keyword | Идентификатор HTTP-запроса для корреляции |
| `method` | keyword | HTTP-метод |
| `path` | keyword | Шаблон маршрута без query string |
| `status_code` | integer | HTTP-статус |
| `duration_ms` | float | Время обработки запроса в миллисекундах |
| `form_id` | keyword | ID формы, только если нужен для расследования события |
| `submission_id` | keyword | ID анкеты, только если нужен для расследования события |
| `error_type` | keyword | Имя класса исключения без текста исключения |

`event` — стабильный машинный идентификатор. Текст `message` можно уточнять, но имена событий следует менять осознанно: на них будут завязаны фильтры и dashboard.

### 8.4. Контекст HTTP-запроса

Файл `backend/app/core/request_context.py`:

```python
from contextvars import ContextVar

request_id_var: ContextVar[str | None] = ContextVar(
    "request_id",
    default=None,
)
```

`ContextVar` нужен вместо глобальной переменной: одновременно обрабатываемые запросы не должны перезаписывать request ID друг друга. Для логов вне HTTP-запроса (например, при старте приложения) `request_id` будет отсутствовать.

### 8.5. Конфигурация Python logging

Файл `backend/app/core/logging.py`:

```python
import json
import logging
import os
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.core.request_context import request_id_var


LOG_DIR = Path(os.getenv("LOG_DIR", "/var/log/forms-api"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
SERVICE_NAME = os.getenv("SERVICE_NAME", "forms-api")
ENVIRONMENT = os.getenv("APP_ENV", "development")


class RequestContextFilter(logging.Filter):
    """Добавляет request_id к каждой записи."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    """Сериализует только явно разрешённые поля LogRecord."""

    ALLOWED_FIELDS = (
        "event",
        "request_id",
        "method",
        "path",
        "status_code",
        "duration_ms",
        "form_id",
        "submission_id",
        "error_type",
    )

    def format(self, record: logging.LogRecord) -> str:
        data = {
            "@timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "service": SERVICE_NAME,
            "environment": ENVIRONMENT,
        }

        for field in self.ALLOWED_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                data[field] = value

        # Не сериализуем произвольный record.__dict__ и аргументы.
        return json.dumps(data, ensure_ascii=False, default=str)


def setup_logging() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    formatter = JsonFormatter()
    context_filter = RequestContextFilter()

    file_handler = RotatingFileHandler(
        filename=LOG_DIR / "app.jsonl",
        maxBytes=20 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(context_filter)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    console_handler.addFilter(context_filter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(LOG_LEVEL)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)

    # HTTP access log заменён собственным middleware.
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("uvicorn.error").setLevel(LOG_LEVEL)

    # Не выводить SQL и параметры запросов в application logs.
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
```

Важные замечания:

- `RotatingFileHandler` ограничивает размер одного файла и количество локальных резервных файлов. При указанных настройках верхняя оценка размера — около 120 МиБ, не считая небольших накладных расходов.
- Filebeat читает каталог с логами через общий Docker volume. Не монтировать в Filebeat только один файл: при ротации появятся резервные файлы.
- Для одного backend-процесса достаточно стандартного `RotatingFileHandler`. Если позднее появятся несколько процессов, не использовать несколько независимых `RotatingFileHandler`, пишущих в один файл: перейти на stdout с контейнерным сборщиком или централизованный механизм ротации.
- Уровень `INFO` — нормальное значение для MVP. `DEBUG` не включать в production без проверки того, какие данные пишет код.
- Форматтер использует allowlist полей. Не добавлять сериализацию всех атрибутов `LogRecord`.

### 8.6. HTTP middleware и request ID

Файл `backend/app/core/middleware.py`:

```python
import logging
import time
import uuid

from fastapi import Request

from app.core.request_context import request_id_var


logger = logging.getLogger("app.http")


async def logging_middleware(request: Request, call_next):
    request_id = str(uuid.uuid4())
    context_token = request_id_var.set(request_id)
    started_at = time.perf_counter()

    try:
        response = await call_next(request)

        duration_ms = round(
            (time.perf_counter() - started_at) * 1000,
            2,
        )

        # Шаблон маршрута предпочтительнее URL с динамическими ID.
        route = request.scope.get("route")
        path = getattr(route, "path", request.url.path)
        status_code = response.status_code

        if status_code >= 500:
            log_method = logger.error
        elif status_code in (401, 403, 409, 429):
            log_method = logger.warning
        else:
            log_method = logger.info

        log_method(
            "HTTP request completed",
            extra={
                "event": "request_completed",
                "request_id": request_id,
                "method": request.method,
                "path": path,
                "status_code": status_code,
                "duration_ms": duration_ms,
            },
        )

        response.headers["X-Request-ID"] = request_id
        return response

    except Exception as exc:
        duration_ms = round(
            (time.perf_counter() - started_at) * 1000,
            2,
        )
        logger.error(
            "HTTP request failed",
            extra={
                "event": "request_failed",
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "duration_ms": duration_ms,
                "error_type": type(exc).__name__,
            },
        )
        raise

    finally:
        request_id_var.reset(context_token)
```

Правила middleware:

1. Генерировать request ID на backend, а не безусловно доверять произвольному входящему `X-Request-ID`.
2. Возвращать ID в ответе как `X-Request-ID`.
3. Логировать шаблон маршрута (`/forms/{form_id}`), а не полный URL с параметрами.
4. Не записывать query string, заголовки, cookie, тело запроса и тело ответа.
5. Не записывать `Idempotency-Key`, токен сессии, `Authorization` и `Origin`.
6. Всегда сбрасывать контекст в `finally`.
7. Не перехватывать и не подавлять исключение: обработку HTTP-ошибки выполняют FastAPI exception handlers.

Если используются собственные обработчики исключений, проверить, что request ID остаётся доступен на всём пути запроса и что ответ с ошибкой тоже получает `X-Request-ID`. При необходимости добавлять заголовок через общий exception handler. В частности, проверить поведение необработанного исключения и ответа 500 интеграционным тестом.

### 8.7. Подключение в `main.py`

В `backend/app/main.py` инициализировать логирование до регистрации маршрутов:

```python
from fastapi import FastAPI

from app.core.logging import setup_logging
from app.core.middleware import logging_middleware

setup_logging()

app = FastAPI(title="Forms API")
app.middleware("http")(logging_middleware)

# Сохранить существующие импорты и подключение routers:
# app.include_router(private_forms.router, prefix="/api/v1")
# app.include_router(public_forms.router, prefix="/api/v1")
# app.include_router(results.router, prefix="/api/v1")


@app.get("/healthz")
def healthcheck():
    return {"status": "ok"}
```

Это показывает место интеграции, а не замену всего `main.py`: существующее создание приложения, подключение БД и routers нужно сохранить.

### 8.8. Бизнес-события в сервисном слое

Бизнес-события писать в `services`, потому что именно там находятся правила и границы транзакций. Не дублировать одно и то же событие одновременно в endpoint и сервисе.

Пример для `backend/app/services/forms.py` (это вспомогательные функции; встроить вызовы в существующие сервисные методы):

```python
import logging

logger = logging.getLogger("app.forms")


def log_form_created(form_id: str) -> None:
    logger.info(
        "Form created",
        extra={"event": "form_created", "form_id": str(form_id)},
    )


def log_form_published(form_id: str) -> None:
    logger.info(
        "Form published",
        extra={"event": "form_published", "form_id": str(form_id)},
    )
```

Пример для `backend/app/services/submissions.py`:

```python
import logging

logger = logging.getLogger("app.submissions")


def log_submission_created(form_id: str, submission_id: str) -> None:
    logger.info(
        "Submission created",
        extra={
            "event": "submission_created",
            "form_id": str(form_id),
            "submission_id": str(submission_id),
        },
    )
```

В существующей функции создания формы вызвать `log_form_created(form.id)` только после успешного commit транзакции. Аналогично `form_published` писать только после успешной фиксации публикации. В функции отправки анкеты `submission_created` писать после commit, когда анкета и все ответы уже сохранены атомарно.

Рекомендуемый каталог событий:

| Событие | Где писать | Уровень | Когда |
| --- | --- | --- | --- |
| `request_completed` | middleware | INFO / WARNING / ERROR | Каждый завершённый HTTP-запрос |
| `request_failed` | middleware | ERROR | Необработанное исключение |
| `form_created` | forms service | INFO | После commit создания |
| `form_updated` | forms service | INFO | После commit изменения черновика |
| `form_published` | forms service | INFO | После commit публикации |
| `revision_conflict` | forms service | WARNING | Устаревшая revision |
| `form_already_published` | forms service | WARNING | Повторная публикация |
| `submission_created` | submissions service | INFO | После commit анкеты и ответов |
| `idempotency_replay` | submissions service | INFO | Возвращён результат уже выполненного запроса |
| `idempotency_conflict` | submissions service | WARNING | Один ключ повторно использован с другим телом |
| `authorization_failed` | слой авторизации | WARNING | Нет действующей сессии или доступ запрещён |
| `database_error` | граница DB/service | ERROR | Ошибка БД, если она обработана и классифицирована |

Для ожидаемых `401`, `403`, `404`, `409` и `422` не обязательно создавать отдельную запись из каждого слоя: HTTP middleware уже фиксирует итоговый статус. Отдельное бизнес-событие добавлять только если оно даёт полезный контекст, которого нет в HTTP-записи.

**Транзакционная дисциплина:** событие об успешном создании/изменении/публикации/отправке записывается только после успешного `commit`. Если commit завершился ошибкой, событие успеха не писать. При rollback можно записать безопасное событие отказа, не добавляя SQL, параметры, тело анкеты или текст исключения.

### 8.9. Ошибки и чувствительные данные

Запрещено записывать в Elasticsearch и локальные application logs:

- `Cookie`, `Set-Cookie`, session token и его hash;
- `Authorization`, access token, API key, пароли и секреты;
- тело любого запроса или ответа;
- ответы респондентов, включая `text_value`;
- содержимое вопросов и вариантов, если они могут содержать пользовательские данные;
- `Idempotency-Key` и хеш тела запроса;
- полные строки SQL с параметрами;
- полные query string и произвольные HTTP-заголовки.

Разрешено при обоснованной необходимости записывать UUID формы/анкеты, HTTP-метод, шаблон маршрута, статус, длительность, тип исключения и request ID. UUID не являются секретом, но не следует добавлять их без необходимости.

Не использовать `logger.exception()` или `exc_info=True` без проверки: traceback и текст исключения иногда содержат SQL-параметры, пользовательские значения или фрагменты входных данных. Для общего production-логирования безопаснее фиксировать `error_type`, `event` и `request_id`. Подробный traceback допустим только в контролируемой среде после проверки, что исключения не включают чувствительные данные.

Не логировать валидационную ошибку целиком через `str(exc)` или `exc.errors()` без фильтрации: в контексте Pydantic могут находиться входные значения. Достаточно `event=validation_error`, статуса и, если нужно, безопасного кода ошибки без значения поля.

### 8.10. Filebeat

Файл `filebeat/filebeat.yml`:

```yaml
filebeat.inputs:
  - type: filestream
    id: forms-api-json-logs
    enabled: true
    paths:
      - /var/log/forms-api/*.jsonl
    parsers:
      - ndjson:
          target: ""
          add_error_key: true
          overwrite_keys: true

output.elasticsearch:
  hosts:
    - "http://elasticsearch:9200"

setup.kibana:
  host: "http://kibana:5601"

setup.ilm.enabled: true

logging.level: info
```

Filebeat получает доступ к каталогу логов через общий Docker volume. Парсер `ndjson` разбирает каждую строку JSON в поля документа. `@timestamp` должен распознаваться как дата.

Для локальной конфигурации без Elasticsearch security этого достаточно. Для защищённой среды добавить аутентификацию и TLS для Elasticsearch и Kibana, хранить credentials в secrets/переменных окружения, а не в Git. При включённой security не оставлять `output.elasticsearch` без `username`/`password` или API key и не отключать проверку сертификатов в production.

Если Filebeat сообщает о проблемах с правами, проверить владельца/права каталога и запуск Filebeat с правом чтения. Не решать проблему выдачей всем пользователям прав на запись. Не монтировать Docker socket в Filebeat: для этой схемы он не нужен.

### 8.11. Docker Compose: локальная инфраструктура Elastic

Следующий фрагмент — локальный пример. Если backend уже описан в compose, сохранить его настройки и добавить общий volume `app-logs` в backend и Filebeat.

`.env.example`:

```dotenv
# Одна закреплённая версия для всех компонентов Elastic; не использовать latest.
STACK_VERSION=8.17.0
ELASTIC_PORT=9200
KIBANA_PORT=5601
LOG_LEVEL=INFO
APP_ENV=development
```

Пример сервисов Elastic в `docker-compose.yml`:

```yaml
services:
  elasticsearch:
    image: docker.elastic.co/elasticsearch/elasticsearch:${STACK_VERSION}
    container_name: forms-elasticsearch
    environment:
      - discovery.type=single-node
      - xpack.security.enabled=false
      - ES_JAVA_OPTS=-Xms1g -Xmx1g
    ports:
      - "127.0.0.1:${ELASTIC_PORT:-9200}:9200"
    volumes:
      - elasticsearch-data:/usr/share/elasticsearch/data
    healthcheck:
      test:
        ["CMD-SHELL", "curl -fsS http://localhost:9200/_cluster/health || exit 1"]
      interval: 10s
      timeout: 5s
      retries: 30
    networks:
      - logging

  kibana:
    image: docker.elastic.co/kibana/kibana:${STACK_VERSION}
    container_name: forms-kibana
    depends_on:
      elasticsearch:
        condition: service_healthy
    environment:
      - ELASTICSEARCH_HOSTS=http://elasticsearch:9200
    ports:
      - "127.0.0.1:${KIBANA_PORT:-5601}:5601"
    networks:
      - logging

  filebeat:
    image: docker.elastic.co/beats/filebeat:${STACK_VERSION}
    container_name: forms-filebeat
    user: root
    depends_on:
      elasticsearch:
        condition: service_healthy
    command: ["filebeat", "-e", "--strict.perms=false"]
    volumes:
      - ./filebeat/filebeat.yml:/usr/share/filebeat/filebeat.yml:ro
      - app-logs:/var/log/forms-api:ro
      - filebeat-data:/usr/share/filebeat/data
    networks:
      - logging

volumes:
  elasticsearch-data:
  app-logs:
  filebeat-data:

networks:
  logging:
    driver: bridge
```

Backend должен монтировать **тот же** volume `app-logs` в `LOG_DIR`:

```yaml
services:
  backend:
    # Сохранить существующие build, command, ports, environment,
    # depends_on и том SQLite из основного compose-файла.
    environment:
      LOG_DIR: /var/log/forms-api
      LOG_LEVEL: ${LOG_LEVEL:-INFO}
      APP_ENV: ${APP_ENV:-development}
    volumes:
      - app-logs:/var/log/forms-api

volumes:
  app-logs:
```

Если backend и Elastic-сервисы объявлены в одном compose-файле, объявить `app-logs` в секции `volumes` только один раз. Если они запускаются разными compose-проектами, потребуется явно настроить общий external volume или иной общий каталог; обычные именованные volumes разных проектов автоматически не совпадают.

**Безопасность локального compose:** `xpack.security.enabled=false` допустим только для локального учебного стенда. Порты опубликованы на `127.0.0.1`, а не на все сетевые интерфейсы. Не использовать эту конфигурацию на публичном сервере и не открывать порт 9200 в интернет.

Для production включить Elasticsearch security, TLS, отдельные учётные записи с минимальными правами, защищённое хранение секретов, сетевые ограничения, резервное копирование и контроль доступа к Kibana. Production-конфигурацию безопасности нельзя свести к добавлению пароля в этот локальный пример: сертификаты, роли и credentials должны быть выпущены и настроены для конкретного окружения.

### 8.12. `.gitignore`

Добавить:

```gitignore
.env
.env.*
!.env.example

# Локальные данные Elastic Stack
elasticsearch-data/
filebeat-data/

# Логи приложения
*.jsonl
logs/
```

Не коммитить `.env`, пароли, API keys, сертификаты и локальные данные Elasticsearch.

### 8.13. Запуск и первичная проверка

1. Создать `filebeat/filebeat.yml`.
2. Добавить конфигурацию логирования в `backend/app/core/`.
3. Подключить middleware и `setup_logging()` в существующем `main.py`.
4. Добавить `LOG_DIR=/var/log/forms-api` в окружение backend и смонтировать общий `app-logs`.
5. Добавить сервисы Elasticsearch, Kibana и Filebeat в Compose.
6. Скопировать `.env.example` в `.env` и проверить закреплённую версию Elastic Stack.
7. Запустить инфраструктуру:

```bash
docker compose up -d elasticsearch kibana filebeat
```

8. Запустить backend обычным способом проекта либо через его compose-сервис.
9. Проверить здоровье Elasticsearch:

```bash
curl http://localhost:9200/_cluster/health?pretty
```

10. Выполнить тестовый запрос к backend:

```bash
curl -i http://localhost:8000/healthz
```

11. Проверить файл логов внутри backend:

```bash
docker compose exec backend sh -c 'tail -n 5 /var/log/forms-api/app.jsonl'
```

12. Проверить Filebeat:

```bash
docker compose logs --tail=100 filebeat
```

13. Проверить индексы/дата-стримы:

```bash
curl http://localhost:9200/_cat/indices?v
curl http://localhost:9200/_data_stream?pretty
```

14. Открыть Kibana: `http://localhost:5601`.
15. В Discover создать data view для `filebeat-*` (либо для фактического имени data stream/index, появившегося после запуска Filebeat) и выбрать `@timestamp` как time field.
16. Найти событие `request_completed` и проверить `request_id`, `method`, `path`, `status_code`, `duration_ms`.

Имена индексов/дата-стримов зависят от версии и настроек Filebeat. Не считать `filebeat-*` гарантированным именем: сначала посмотреть реальные ресурсы в Elasticsearch.

### 8.14. Поиск в Kibana

Примеры фильтров KQL:

```text
event : "request_completed"
```

```text
level : "ERROR"
```

```text
status_code >= 500
```

```text
request_id : "c0b9f1d0-5d4c-4a64-a5d1-1b9e8d7f0a12"
```

```text
event : "submission_created" and environment : "development"
```

Полезные визуализации для MVP:

- количество HTTP-запросов по времени;
- количество ответов `4xx` и `5xx`;
- среднее и 95-й перцентиль `duration_ms`;
- число `form_created`, `form_published`, `submission_created`;
- распределение событий по `level`;
- таблица последних ошибок с `request_id`, `event`, `path`, `status_code`.

Для percentile/average убедиться, что `duration_ms` имеет числовой тип в mapping. Если поле случайно проиндексировано как `keyword`, исправлять mapping для нового индекса/дата-стрима, а не пытаться поменять тип существующего поля на месте.

### 8.15. Хранение, ротация и отказоустойчивость

- Локальная ротация Python-файла ограничивает объём исходных логов.
- Filebeat хранит registry в `filebeat-data`; этот volume нужен для корректного продолжения чтения после перезапуска.
- Elasticsearch хранит уже доставленные документы независимо от локальной ротации.
- Настроить ILM (Index Lifecycle Management) или data stream lifecycle с конечным сроком хранения. Для учебного стенда можно начать, например, с 7–14 дней, затем уточнить срок по требованиям проекта и доступному диску.
- Следить за диском Docker volumes: Elasticsearch может остановить индексацию при достижении disk watermarks.
- Проверять логи Filebeat на ошибки доставки и права доступа.
- При недоступности Elasticsearch Filebeat должен повторять отправку; локальные файлы не удалять вручную, пока не проверено, что события доставлены.
- Ротация файлов и Filebeat должны быть протестированы вместе: проверить, что записи не теряются при переходе `app.jsonl` в резервный файл.
- Для production нужны мониторинг ошибок Filebeat, резервное копирование Elasticsearch snapshots и проверенная процедура восстановления.
- Один Elasticsearch node не обеспечивает отказоустойчивость и не должен считаться резервной копией.

### 8.16. Тестирование

Добавить проверки:

1. `setup_logging()` создаёт каталог и пишет валидный JSON в файл.
2. Запись содержит `@timestamp`, `level`, `logger`, `message`, `service`, `environment`.
3. `request_id` автоматически добавляется к записям внутри HTTP-запроса.
4. Два параллельных запроса получают разные request ID.
5. Middleware возвращает `X-Request-ID`.
6. Middleware записывает статус и длительность запроса.
7. Бизнес-события создания формы и анкеты появляются только после успешного commit.
8. После rollback событие успешного создания не появляется.
9. В JSON нет cookie, токенов, `Authorization`, тела запроса, текста ответов и `Idempotency-Key`.
10. Filebeat разбирает JSON Lines, а Elasticsearch получает поля правильных типов.

Пример unit-теста форматтера (путь и фикстуры адаптировать к тестовой конфигурации):

```python
import json
import logging

from app.core.logging import JsonFormatter


def test_json_formatter_emits_expected_fields():
    record = logging.LogRecord(
        name="app.http",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="HTTP request completed",
        args=(),
        exc_info=None,
    )
    record.event = "request_completed"
    record.request_id = "test-request-id"
    record.status_code = 200

    payload = json.loads(JsonFormatter().format(record))

    assert payload["event"] == "request_completed"
    assert payload["request_id"] == "test-request-id"
    assert payload["status_code"] == 200
    assert payload["service"] == "forms-api"
    assert "@timestamp" in payload
```

Пример проверки middleware через существующий FastAPI `TestClient`:

```python
def test_healthcheck_has_request_id(client):
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.headers.get("X-Request-ID")
```

`client` здесь — существующая тестовая fixture проекта. Не создавать отдельное приложение с другой конфигурацией middleware, если тестируется реальный `app`.

### 8.17. Критерии готовности логирования

Интеграция считается завершённой, когда:

- backend продолжает работать при остановленном Elasticsearch;
- каждый HTTP-запрос получает `X-Request-ID`;
- HTTP-события содержат метод, шаблон пути, статус и длительность;
- бизнес-события отражают только успешно зафиксированные транзакции;
- все application logs имеют валидный JSON Lines формат;
- Filebeat читает общий volume и доставляет документы;
- Kibana позволяет найти событие по `request_id`;
- настроено конечное хранение логов;
- секреты, cookie и содержимое анкет отсутствуют в логах;
- локальные Elasticsearch/Kibana порты недоступны извне машины;
- версии Elasticsearch, Kibana и Filebeat совпадают и закреплены;
- тесты проверяют request ID, JSON-формат и отсутствие чувствительных полей.

### 8.18. Что не входит в текущий MVP

- Отдельный кластер Elasticsearch и репликация.
- Отдельный logging API или отправка логов из бизнес-сервисов напрямую в Elasticsearch.
- Distributed tracing и OpenTelemetry.
- Prometheus/Grafana для метрик.
- Автоматическое оповещение по Slack/email.
- Централизованный аудит действий пользователей с отдельной политикой неизменяемости.
- Хранение ответов респондентов в Elasticsearch.

Метрики и трассировка могут быть добавлены позже. Логи не заменяют метрики: `duration_ms` в событиях позволяет строить простые графики, но для надёжного мониторинга latency, throughput и saturation со временем следует добавить отдельную систему метрик.


## 8. Архитектура централизованного логирования

### 8.1. Назначение

Для backend вводится централизованная система сбора, хранения и анализа структурированных логов на базе Elasticsearch. Система должна обеспечивать наблюдаемость HTTP-запросов и ключевых бизнес-операций, помогать расследовать ошибки и связывать события, относящиеся к одному запросу.

Логирование является инфраструктурной подсистемой. Оно не участвует в бизнес-транзакциях создания форм, публикации и отправки анкет и не должно влиять на доступность основных функций приложения.

### 8.2. Архитектурная схема

Подсистема состоит из пяти логических компонентов:

1. **Backend / FastAPI** — источник событий. Формирует HTTP-события и бизнес-события, добавляет контекст запроса и передаёт записи в локальный канал логирования.
2. **Локальный сбор логов** — принимает структурированные записи от backend и временно сохраняет их в файловом хранилище контейнера или общего тома. Этот слой отделяет приложение от доступности Elasticsearch.
3. **Filebeat** — агент доставки. Отслеживает появление новых записей в локальном хранилище, разбирает структурированный формат и передаёт события в Elasticsearch. Хранит состояние чтения, чтобы корректно продолжать сбор после перезапуска.
4. **Elasticsearch** — централизованное хранилище и поисковый движок. Принимает события, индексирует их и предоставляет поиск, фильтрацию и агрегации.
5. **Kibana** — интерфейс наблюдения. Используется для поиска событий, анализа ошибок, изучения длительности запросов и построения обзорных панелей.

Поток данных:

- FastAPI формирует событие.
- Событие записывается в локальный канал логирования.
- Filebeat обнаруживает новую запись и передаёт её в Elasticsearch.
- Elasticsearch индексирует документ.
- Kibana отображает документ и позволяет анализировать его вместе с другими событиями.

Backend не отправляет каждый лог напрямую в Elasticsearch и не ожидает подтверждения индексации для завершения HTTP-запроса.

### 8.3. Границы ответственности

**Backend отвечает за:**
- определение значимых HTTP- и бизнес-событий;
- формирование единой структуры лог-записи;
- назначение идентификатора запроса;
- передачу безопасного контекста события;
- выбор уровня важности события;
- исключение чувствительных данных из логов.

**Filebeat отвечает за:**
- чтение локального потока логов;
- разбор структурированных записей;
- доставку событий в Elasticsearch;
- продолжение чтения с сохранённой позиции после перезапуска;
- сообщение о проблемах чтения и доставки.

**Elasticsearch отвечает за:**
- индексацию событий;
- хранение и поиск;
- фильтрацию по полям;
- агрегацию событий по времени, уровню, типу события и другим атрибутам;
- применение политики жизненного цикла и срока хранения данных.

**Kibana отвечает за:**
- просмотр и поиск событий;
- фильтрацию по request ID и бизнес-событиям;
- анализ ошибок и производительности запросов;
- визуализацию распределения статусов, длительности и количества событий.

### 8.4. Типы событий

Система должна различать два основных класса событий.

**Технические события HTTP:**
- завершение HTTP-запроса;
- HTTP-запрос, завершившийся необработанной ошибкой;
- статус ответа;
- длительность обработки;
- HTTP-метод и шаблон маршрута.

Такие события формируются на уровне HTTP middleware и охватывают запросы независимо от конкретного endpoint.

**Бизнес-события:**
- создание формы;
- изменение черновика;
- публикация формы;
- конфликт ревизии или состояния формы;
- успешное сохранение анкеты;
- повторная обработка идемпотентного запроса;
- конфликт идемпотентности;
- отказ в авторизации, если он требует отдельного бизнес-контекста.

Бизнес-события формируются в сервисном слое, где находятся правила предметной области и границы транзакций. Событие об успешной операции отражает только результат, подтверждённый успешным commit транзакции.

### 8.5. Единая структура события

Все события должны иметь общие атрибуты:

| Атрибут | Назначение |
| --- | --- |
| Время события | Момент возникновения события в UTC |
| Уровень | Важность: DEBUG, INFO, WARNING, ERROR или CRITICAL |
| Источник | Имя компонента или logger, сформировавшего событие |
| Сообщение | Краткое описание события для человека |
| Имя события | Стабильный машинный идентификатор, например `form_published` |
| Сервис | Идентификатор backend-сервиса |
| Окружение | Среда выполнения: development, test или production |
| Request ID | Идентификатор HTTP-запроса для корреляции событий |
| HTTP-метод | Метод запроса, если событие связано с HTTP |
| Маршрут | Шаблон маршрута без query string и пользовательских параметров |
| HTTP-статус | Итоговый код ответа, если применимо |
| Длительность | Время обработки HTTP-запроса в миллисекундах, если применимо |
| Идентификатор формы | Контекст формы, если он необходим для расследования |
| Идентификатор анкеты | Контекст анкеты, если он необходим для расследования |
| Тип ошибки | Класс или безопасная категория ошибки без чувствительного текста |

Машинное имя события должно оставаться стабильным, чтобы поиск и панели Kibana не зависели от формулировки человекочитаемого сообщения.

### 8.6. Корреляция событий

Каждому входящему HTTP-запросу backend назначает уникальный Request ID. Он сохраняется в контексте выполнения запроса и автоматически добавляется к техническим и бизнес-событиям, сформированным во время обработки этого запроса.

Request ID также возвращается клиенту в HTTP-заголовке ответа. Это позволяет сопоставить обращение пользователя с событиями backend и найти полную цепочку обработки в Kibana.

Идентификатор генерируется сервером. Произвольное значение из входящего запроса не должно без проверки становиться доверенным идентификатором корреляции.

События, возникающие вне HTTP-запроса, могут не иметь Request ID.

### 8.7. Уровни логирования

- **DEBUG** — диагностические сведения для разработки; не предназначены для постоянного использования в production.
- **INFO** — штатные HTTP-запросы и успешно завершённые бизнес-операции.
- **WARNING** — ожидаемые отказы, конфликты состояния, ограничения частоты запросов и другие необычные, но контролируемые ситуации.
- **ERROR** — ошибки обработки запроса или инфраструктуры, влияющие на отдельную операцию.
- **CRITICAL** — критические ситуации, угрожающие работоспособности приложения или подсистемы.

Уровень события должен отражать его смысл, а не только HTTP-статус. Например, ожидаемый конфликт ревизии не обязательно является системной ошибкой.

### 8.8. Безопасность и состав логируемых данных

Логи не являются хранилищем пользовательских данных и не должны содержать содержимое анкет.

Запрещено передавать в подсистему логирования:
- cookie и значения session token;
- заголовок Authorization, access token, API key и пароли;
- тела HTTP-запросов и ответов;
- текстовые ответы респондентов и другие значения ответов;
- содержимое вопросов и вариантов, если оно может включать пользовательские данные;
- Idempotency-Key и хеши тел запросов;
- SQL-параметры и полные запросы с пользовательскими значениями;
- query string и произвольные HTTP-заголовки;
- полный текст исключений, если он может содержать SQL-параметры или пользовательские данные.

Допускаются только минимально необходимые технические атрибуты и идентификаторы сущностей. Наличие идентификатора формы или анкеты в событии должно быть обосновано задачей расследования.

Для Elasticsearch и Kibana в production необходимы аутентификация, разграничение прав, защищённое соединение и безопасное хранение учётных данных. Доступ к интерфейсу Kibana и поиску логов должен быть ограничен уполномоченными участниками проекта.

### 8.9. Хранение и доставка

Локальный канал логирования служит промежуточным буфером между backend и Filebeat. Он позволяет приложению продолжать работу при временной недоступности Elasticsearch.

Filebeat хранит позицию чтения и после перезапуска продолжает обработку с последнего известного состояния. Для этого состояние агента должно сохраняться на постоянном томе.

В Elasticsearch задаётся ограниченный срок хранения логов. Политика хранения должна учитывать объём событий, доступный дисковый ресурс и назначение окружения. По истечении срока документы удаляются согласно политике жизненного цикла.

Ротация локальных файлов, состояние Filebeat и срок хранения Elasticsearch — разные механизмы, которые должны быть согласованы. Нельзя удалять локальные файлы до того, как агент получил возможность их обработать. Необходимо контролировать свободное место и ошибки доставки.

### 8.10. Развёртывание и окружения

Для локальной разработки и демонстрации компоненты могут запускаться в одном Docker Compose окружении. Backend, Filebeat, Elasticsearch и Kibana остаются отдельными сервисами с разными зонами ответственности.

Для MVP допустим один узел Elasticsearch в режиме single-node. Такая конфигурация предназначена для разработки и демонстрации и не обеспечивает отказоустойчивость.

В production необходимо отдельно предусмотреть:
- включённую защиту Elasticsearch;
- TLS для сетевого взаимодействия;
- учётные записи и роли с минимально необходимыми правами;
- ограничение сетевого доступа к Elasticsearch и Kibana;
- безопасное хранение секретов;
- резервное копирование и восстановление данных;
- контроль дискового пространства и состояния доставки;
- согласованные версии компонентов Elastic Stack.

Версии Elasticsearch, Kibana и Filebeat должны быть совместимы и управляться как единый набор.

### 8.11. Поиск и наблюдение в Kibana

Основные сценарии анализа:

- найти все события одного HTTP-запроса по Request ID;
- найти ошибки backend за выбранный период;
- изучить запросы с HTTP-статусами 4xx и 5xx;
- определить наиболее медленные маршруты;
- проследить последовательность создания и публикации формы;
- найти события успешной отправки анкет;
- оценить частоту конфликтов ревизий и идемпотентности.

Для обзорной панели MVP достаточно отображать:
- количество запросов во времени;
- распределение HTTP-статусов;
- количество ошибок по уровням;
- среднюю и 95-ю перцентиль длительности запросов;
- количество ключевых бизнес-событий;
- последние ошибки с Request ID и безопасным контекстом.

Логи описывают отдельные события. Они не заменяют полноценные метрики производительности и распределённую трассировку.

### 8.12. Отказоустойчивость и ограничения

Недоступность Elasticsearch не должна приводить к отказу API или откату бизнес-транзакций. Доставка выполняется независимо от обработки пользовательского запроса.

При сбое Elasticsearch Filebeat должен сохранять возможность повторной доставки. При сбое Filebeat локальные записи должны оставаться доступными для последующего чтения, пока их не удалит согласованная политика ротации.

Для MVP допускается отсутствие гарантии абсолютной доставки при одновременной потере локального тома или исчерпании диска. Эти ограничения должны быть известны и учитываться при эксплуатации.

Один узел Elasticsearch не обеспечивает высокую доступность. Локальные файлы и Elasticsearch не заменяют резервное копирование. Для production требуются отдельные процедуры мониторинга, резервирования и восстановления.

### 8.13. Проверки готовности подсистемы

Подсистема считается интегрированной, когда:
- HTTP-запросы и ключевые бизнес-операции создают структурированные события;
- события одного запроса связаны общим Request ID;
- бизнес-события успеха появляются только после успешной фиксации транзакции;
- Filebeat доставляет события в Elasticsearch;
- Kibana позволяет искать события по Request ID, уровню и имени события;
- временная недоступность Elasticsearch не останавливает backend;
- состояние Filebeat сохраняется между перезапусками;
- срок хранения логов ограничен и документирован;
- чувствительные данные и содержимое анкет отсутствуют в логах;
- доступ к Elasticsearch и Kibana ограничен согласно окружению.

### 8.14. Что не входит в текущую архитектуру MVP

В текущую подсистему не входят отдельный logging API, отправка логов из бизнес-сервисов напрямую в Elasticsearch, Kafka или другая очередь, кластер Elasticsearch с репликацией, OpenTelemetry tracing, Prometheus/Grafana metrics и автоматические уведомления.

Эти компоненты могут быть добавлены при появлении соответствующих требований, но не нужны для базовой централизованной системы логирования одного backend-процесса.
