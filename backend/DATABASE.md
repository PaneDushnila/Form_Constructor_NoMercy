# База данных backend

Хранилище MVP — SQLite через SQLAlchemy 2.x и Alembic. Документ описывает физическую схему, ограничения, связи, транзакционные границы и эксплуатацию БД. HTTP-контракты находятся в [`API.md`](API.md), общая архитектура — в [`../ARCHITECTURE.md`](../ARCHITECTURE.md).

## 1. Подключение и жизненный цикл

Приложение и Alembic получают URL из `DATABASE_URL`; если переменная не задана, используется `sqlite:///./app.db`. Команды выполняются из `backend`:

```bash
alembic upgrade head
alembic current
alembic check
alembic downgrade -1
```

`Base` находится в [`app/db/base.py`](app/db/base.py), а все модели импортируются через [`app/db/models/__init__.py`](app/db/models/__init__.py). Это необходимо, чтобы Alembic видел полную `Base.metadata`.

Основная фабрика engine — [`create_db_engine`](app/db/session.py). Для каждого SQLite-соединения включаются:

```sql
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA busy_timeout = 5000;
```

- `foreign_keys=ON` делает составные FK и `ON DELETE` рабочими;
- `WAL` уменьшает конфликт чтения и записи в одном процессе;
- `busy_timeout` даёт короткому конкурентному writer время завершиться.

`SessionLocal` создаёт короткоживущие сессии. `get_session()` только выдаёт и закрывает сессию, не делает commit. HTTP dependency [`get_db`](app/db/dependencies.py) откатывает сессию при исключении и коммитит её после успешного endpoint. Сервисы вызываются в текущей request-транзакции; отдельные операции, которым нужна сериализация записи, явно начинают `BEGIN IMMEDIATE`.

## 2. ER-модель

```mermaid
erDiagram
    AUTHORS ||--o{ FORMS : owns
    FORMS ||--o{ FORM_VERSIONS : snapshots
    FORM_VERSIONS ||--o{ QUESTIONS : contains
    FORMS ||--o{ QUESTIONS : legacy_draft
    QUESTIONS ||--o{ QUESTION_OPTIONS : offers
    FORM_VERSIONS ||--o{ SUBMISSIONS : receives
    SUBMISSIONS ||--o{ ANSWERS : contains
    QUESTIONS ||--o{ ANSWERS : answered_by
    ANSWERS ||--o{ ANSWER_OPTIONS : selects
    QUESTION_OPTIONS ||--o{ ANSWER_OPTIONS : selected_as
    FORMS ||--o{ SUBMISSION_IDEMPOTENCY : scopes
    SUBMISSIONS ||--o| SUBMISSION_IDEMPOTENCY : resolves
```

UUID и даты хранятся как `TEXT`. UUID генерируются приложением через `new_uuid()`, даты — через `utc_now()` в UTC-формате `YYYY-MM-DDTHH:MM:SS.ffffffZ`. Фиксированная длина даты позволяет использовать лексикографическую сортировку.

## 3. Таблицы и ограничения

### 3.1. `authors`

Модель: [`app/db/models/authors.py`](app/db/models/authors.py).

| Колонка | Тип | NULL | Ограничения и смысл |
| --- | --- | --- | --- |
| `id` | `VARCHAR(36)` | нет | PK, UUID автора. |
| `session_token_hash` | `VARCHAR(64)` | нет | UQ, SHA-256 cookie-токена; raw-токен не хранится. |
| `session_expires_at` | `VARCHAR(27)` | нет | Срок анонимной сессии в UTC. |
| `created_at` | `VARCHAR(27)` | нет | Время создания. |

Удаление автора не является API-операцией и ограничено зависимыми формами через `RESTRICT`.

### 3.2. `forms`

Модель: [`app/db/models/forms.py`](app/db/models/forms.py).

| Колонка | Тип | NULL | Ограничения и смысл |
| --- | --- | --- | --- |
| `id` | `VARCHAR(36)` | нет | PK. |
| `owner_id` | `VARCHAR(36)` | нет | FK → `authors.id`, `RESTRICT`. |
| `title` | `TEXT` | нет | Название; длина и непустота при публикации контролируются API. |
| `description` | `TEXT` | нет | Пустая строка допустима. |
| `status` | `VARCHAR(9)` | нет | Только `draft` или `published`; архив определяется `archived_at`, чтобы сохранить совместимость старых данных. |
| `collection_status` | `VARCHAR(6)` | нет | `open` или `closed`; архивирование автоматически устанавливает `closed`. |
| `revision` | `INTEGER` | нет | Целое значение `>= 1`; optimistic locking API. |
| `slug` | `VARCHAR(128)` | да | UQ; `NULL` у черновика. |
| `created_at` | `VARCHAR(27)` | нет | Время создания. |
| `updated_at` | `VARCHAR(27)` | нет | Время последнего изменения. |
| `published_at` | `VARCHAR(27)` | да | Время первой публикации; `NULL` у черновика. |
| `archived_at` | `VARCHAR(27)` | да | Время архивирования; архивная форма недоступна публично, результаты не удаляются. |

`ck_forms_publication_state` не допускает рассогласованные состояния:

- `draft` → `slug IS NULL` и `published_at IS NULL`;
- `published` → `slug IS NOT NULL` и `published_at IS NOT NULL`.

База не проверяет полноту содержимого формы: наличие вопросов, непустые заголовки и варианты остаются бизнес-правилами сервиса.

### 3.3. `form_versions`

Каждая публикация получает строку в `form_versions`. Версия со `state=published` не редактируется; до публикации следующей версии существует не более одного рабочего draft, содержащего копию вопросов и вариантов.

| Колонка | Тип | NULL | Ограничения и смысл |
| --- | --- | --- | --- |
| `id` | `VARCHAR(36)` | нет | PK версии. |
| `form_id` | `VARCHAR(36)` | нет | FK → `forms.id`, `RESTRICT`. |
| `version_number` | `INTEGER` | нет | Номер публикации, уникален внутри формы. |
| `state` | `VARCHAR(9)` | нет | `draft` или `published`. |
| `title`, `description` | `TEXT` | нет | Неизменяемый snapshot метаданных версии. |
| `created_at`, `published_at` | `VARCHAR(27)` | `published_at` да | Времена создания и публикации. |

### 3.4. `questions`

Модель: [`app/db/models/forms.py`](app/db/models/forms.py).

| Колонка | Тип | NULL | Ограничения и смысл |
| --- | --- | --- | --- |
| `id` | `VARCHAR(36)` | нет | PK; также участвует в UQ `(id, form_id)`. |
| `form_id` | `VARCHAR(36)` | нет | FK → `forms.id`, `RESTRICT`; сохраняется для защиты принадлежности. |
| `version_id` | `VARCHAR(36)` | да | FK → `form_versions.id`, `RESTRICT`; `NULL` только у legacy draft. |
| `type` | `VARCHAR(16)` | нет | `text`, `single_choice`, `multiple_choice`, `rating`. |
| `title` | `TEXT` | нет | Заголовок вопроса. |
| `required` | `INTEGER` | нет | Только `0` или `1`. |
| `position` | `INTEGER` | нет | Целое `>= 0`, уникально внутри `version_id`; для legacy draft — внутри `form_id`. |
| `rating_min` | `INTEGER` | да | Только для `rating`, целое `>= 0`. |
| `rating_max` | `INTEGER` | да | Только для `rating`, целое `<= 10`. |

Для `rating` одновременно выполняется `0 <= rating_min < rating_max <= 10`. Для остальных типов обе границы должны быть `NULL`. Это ограничение усилено миграцией [`0002_strengthen_rating_bounds.py`](migrations/versions/0002_strengthen_rating_bounds.py); оно теперь совпадает с Pydantic/API-контрактом.

### 3.5. `question_options`

Модель: [`app/db/models/forms.py`](app/db/models/forms.py).

| Колонка | Тип | NULL | Ограничения и смысл |
| --- | --- | --- | --- |
| `id` | `VARCHAR(36)` | нет | PK; также UQ `(id, question_id)`. |
| `question_id` | `VARCHAR(36)` | нет | FK → `questions.id`, `CASCADE`. |
| `label` | `TEXT` | нет | Подпись варианта; длина и непустота при публикации проверяются сервисом. |
| `position` | `INTEGER` | нет | Целое `>= 0`, UQ внутри вопроса. |

Варианты черновика удаляются вместе с вопросом на уровне БД. ORM дополнительно использует `delete-orphan`.

### 3.6. `submissions`

Модель: [`app/db/models/responses.py`](app/db/models/responses.py).

| Колонка | Тип | NULL | Ограничения и смысл |
| --- | --- | --- | --- |
| `id` | `VARCHAR(36)` | нет | PK; также UQ `(id, form_id)`. |
| `form_id` | `VARCHAR(36)` | нет | FK → `forms.id`, `RESTRICT`. |
| `form_version_id` | `VARCHAR(36)` | да | FK → `form_versions.id`, `RESTRICT`; версия, по которой отвечал респондент. |
| `submitted_at` | `VARCHAR(27)` | нет | UTC-время отправки. |

Анкета создаётся только публичным сервисом для открытой опубликованной версии формы. Историческая версия и её вопросы не меняются при следующей публикации; физическое удаление формы выполняется только авторским `DELETE` и удаляет весь граф результатов.

### 3.7. `answers`

Модель: [`app/db/models/responses.py`](app/db/models/responses.py).

| Колонка | Тип | NULL | Ограничения и смысл |
| --- | --- | --- | --- |
| `id` | `VARCHAR(36)` | нет | PK; также UQ `(id, question_id)`. |
| `submission_id` | `VARCHAR(36)` | нет | Составной FK с `form_id` → `submissions(id, form_id)`. |
| `form_id` | `VARCHAR(36)` | нет | Дублируется для защиты принадлежности форме. |
| `form_version_id` | `VARCHAR(36)` | да | FK → `form_versions.id`; дублирует версию анкеты для быстрых выборок. |
| `question_id` | `VARCHAR(36)` | нет | Составной FK с `form_id` → `questions(id, form_id)`. |
| `text_value` | `TEXT` | да | Текстовое значение. |
| `rating_value` | `INTEGER` | да | Целое значение рейтинга. |

`ck_answers_single_value` запрещает одновременно `text_value` и `rating_value`; `ck_answers_rating_integer` защищает тип числа. Для choice-ответа оба значения `NULL`, выбранные варианты находятся в `answer_options`. Тип вопроса, обязательность и диапазон рейтинга проверяются сервисом, поскольку `CHECK` не может безопасно вывести их из другой таблицы.

`UQ(submission_id, question_id)` допускает не более одного ответа на вопрос в одной анкете.

### 3.8. `answer_options`

Модель: [`app/db/models/responses.py`](app/db/models/responses.py).

| Колонка | Тип | NULL | Ограничения и смысл |
| --- | --- | --- | --- |
| `answer_id` | `VARCHAR(36)` | нет | Часть PK; составной FK → `answers(id, question_id)`. |
| `question_id` | `VARCHAR(36)` | нет | Составная часть обеих связей. |
| `option_id` | `VARCHAR(36)` | нет | Часть PK; составной FK → `question_options(id, question_id)`. |

Составные FK не позволяют выбрать вариант другого вопроса или формы. `RESTRICT` защищает уже сохранённую историю при попытке удалить вариант.

### 3.9. `submission_idempotency`

Модель: [`app/db/models/responses.py`](app/db/models/responses.py).

| Колонка | Тип | NULL | Ограничения и смысл |
| --- | --- | --- | --- |
| `form_id` | `VARCHAR(36)` | нет | Часть PK и FK → `forms.id`. |
| `idempotency_key` | `VARCHAR(128)` | нет | Часть PK; приходит из HTTP-заголовка. |
| `request_hash` | `VARCHAR(64)` | нет | SHA-256 канонизированного тела. |
| `submission_id` | `VARCHAR(36)` | да | Составной FK с `form_id` → `submissions(id, form_id)`. |
| `response_status` | `INTEGER` | нет | Сохранённый статус результата, сейчас `201`. |
| `created_at` | `VARCHAR(27)` | нет | Начало TTL в UTC. |

PK `(form_id, idempotency_key)` ограничивает ключ формой. `UQ(submission_id, form_id)` не даёт нескольким ключам привязаться к одной анкете. При штатной обработке резервирование ключа, анкета, ответы и заполнение `submission_id` находятся в одной транзакции.

TTL записи — 24 часа; запрос удаляет только просроченный одноимённый ключ. Фоновая массовая очистка в MVP не реализована, но есть индекс `created_at` для будущего job.

## 4. Внешние ключи и границы валидации

SQLite требует, чтобы составной FK ссылался на PK или точный `UNIQUE`. Поэтому в родительских таблицах есть дополнительные уникальности:

- `questions(id, form_id)`;
- `question_options(id, question_id)`;
- `submissions(id, form_id)`;
- `answers(id, question_id)`.

### Проверяет БД

- существование автора, формы, вопроса, варианта и анкеты;
- уникальность PK, позиций, slug и idempotency-ключей;
- допустимые локальные значения `status`, `type`, `required`, `revision`, позиций и рейтинговых границ;
- согласованность `draft/published`;
- несовместимость `text_value` и `rating_value`;
- принадлежность ответа форме/вопросу и варианта вопросу;
- запрет удаления данных, на которые ссылаются ответы.

### Проверяет API/service layer

- владелец формы и optimistic `revision`;
- публикация только готовой формы;
- невозможность изменения опубликованной версии; создание и публикация следующей версии; закрытие/повторное открытие и архивирование;
- соответствие значения типу вопроса;
- обязательные вопросы;
- непустой текст и уникальные варианты после `trim`;
- ровно один вариант у `single_choice`;
- диапазон конкретного ответа;
- публикация только опубликованной формы для результатов;
- hash и повторное использование `Idempotency-Key`.

Эти правила требуют чтения нескольких строк или текущего состояния и не должны подменяться одиночными SQL `CHECK`.

## 5. Индексы

| Индекс | Колонки | Назначение |
| --- | --- | --- |
| `ix_forms_owner_updated_at_id` | `owner_id, updated_at DESC, id DESC` | Список форм владельца в API-порядке. |
| `ix_submissions_form_submitted_at_id` | `form_id, submitted_at DESC, id DESC` | Список анкет формы. |
| `ix_answers_question_id` | `question_id` | Агрегация ответов по вопросу. |
| `ix_answer_options_option_id` | `option_id` | Подсчёт выбранных вариантов. |
| `ix_submission_idempotency_created_at` | `created_at` | TTL-очистка ключей. |

Уникальные ограничения автоматически создают нужные SQLite-индексы для PK/UQ. Дополнительные индексы не должны добавляться без измерения запросов.

## 6. Транзакционные сценарии

### Сохранение черновика

1. Условный `UPDATE forms` проверяет владельца, `draft` и текущую ревизию.
2. Ревизия увеличивается, `updated_at` обновляется.
3. Старые вопросы удаляются, новые вопросы и варианты вставляются в той же транзакции.
4. При любой ошибке dependency делает rollback, поэтому не остаётся пустого промежуточного набора.

### Публикация

1. Форма и структура читаются в текущей транзакции.
2. Полнота и бизнес-правила проверяются до смены статуса.
3. Условный `UPDATE` с владельцем, `draft` и ревизией записывает slug, дату публикации и новую ревизию.
4. Ошибка конфликта или БД откатывает изменения.

### Отправка анкеты

1. Схема опубликованной формы читается и предварительно валидируется.
2. Для SQLite начинается `BEGIN IMMEDIATE`.
3. Схема читается повторно уже после получения writer lock.
4. Проверяется/резервируется ключ идемпотентности.
5. Вставляются `submissions`, `answers`, `answer_options`.
6. Идемпотентность связывается с новой анкетой.
7. `get_db` коммитит всё после успешного HTTP endpoint.

`BEGIN IMMEDIATE` нужен потому, что обычный read snapshot в WAL может стать устаревшим при двух параллельных writer-запросах с одним ключом. Если SQLite остаётся занятой после `busy_timeout`, API возвращает `503` с `Retry-After`, а не сохраняет частичную запись.

## 7. Миграции Alembic

Источником истины для уже применённой БД являются миграции, а не `Base.metadata.create_all()`.

### Текущая цепочка

1. `0001_initial_schema` — все таблицы, FK, CHECK, UQ и индексы.
2. `0002_strengthen_rating_bounds` — пересборка SQLite-таблицы `questions` и замена проверки рейтинга на `0 <= min < max <= 10`.
3. `0003_form_lifecycle_and_versions` — состояние сбора, архивирование, `form_versions`, привязка вопросов и ответов к версии, backfill существующих форм в v1 и индексы version-aware запросов.

Ограничения SQLite часто требуют `batch_alter_table(..., recreate="always")`; миграцию нужно проверять на копии данных. Не изменяйте уже применённый файл миграции — создавайте новую ревизию.

Проверка после изменения модели:

```bash
cd backend
alembic upgrade head
alembic check
```

Тесты используют именно Alembic, а не `create_all`, чтобы обнаруживать расхождения между миграциями и ORM:

```bash
cd ..
python -m pytest backend/tests/test_migrations.py backend/tests/test_form_constraints.py
```

## 8. Эксплуатационные ограничения

- SQLite рассчитана на один backend-процесс и умеренную конкуренцию записи.
- Файл БД, `-wal` и `-shm` должны находиться на постоянном локальном диске и не коммитятся в Git.
- `WAL` не заменяет короткие транзакции.
- При нескольких инстансах API, общей сетевой БД или высокой конкуренции следует перейти на PostgreSQL; `BEGIN IMMEDIATE` и in-memory rate limit не являются межсерверным решением.
- Для production нужны резервные копии через SQLite Backup API или внешний backup-процесс.
- Автоматический retention не реализован; авторский `DELETE /forms/{id}` является явной безвозвратной операцией и удаляет форму вместе со всеми версиями, анкетами, ответами, вариантами и idempotency-записями.

### Частые проблемы

**`no such table`** — приложение и Alembic используют разные `DATABASE_URL` либо миграции не применены:

```bash
DATABASE_URL=sqlite:///./local.db alembic upgrade head
```

**`database is locked`** — проверьте долгие транзакции, локальный диск и использование `create_db_engine`. Короткие конфликты покрывает `busy_timeout`; длительные превращаются в API `503`.

**Внешний ключ не срабатывает** — соединение, вероятно, создано не через `create_db_engine`, поэтому отсутствует `PRAGMA foreign_keys=ON`.

**`alembic check` показывает изменения** — проверьте импорт модели, URL, текущую ревизию и наличие новой миграции.
