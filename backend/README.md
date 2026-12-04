# Backend

Backend конструктора форм состоит из FastAPI API, сервисного слоя бизнес-правил и SQLite/SQLAlchemy хранилища с миграциями Alembic.

## Документация

- [API: маршруты, контракты, сессии, ошибки, лимиты и транзакции](API.md)
- [База данных: схема, ограничения, индексы, миграции и эксплуатация](DATABASE.md)
- [Результаты аудита и оставшиеся ограничения](AUDIT.md)
- [Общая архитектура MVP](../ARCHITECTURE.md)

Документы разделены намеренно: `API.md` описывает внешний HTTP-контракт и его реализацию, а `DATABASE.md` — физическую схему и правила сохранения данных. Если меняется контракт, обновляйте API-документ; если меняется модель или миграция, обновляйте документ БД и добавляйте миграцию.

## Быстрый запуск

Команды выполняются из каталога `backend`:

```bash
python -m pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --no-access-log
```

Проверить API можно на `http://127.0.0.1:8000`; Swagger UI находится на `/docs`, OpenAPI JSON — на `/openapi.json`, healthcheck — на `/healthz`.

Путь к БД задаётся через `DATABASE_URL`:

```bash
DATABASE_URL=sqlite:///./local.db alembic upgrade head
```

Для development по умолчанию разрешены `http://localhost:5173` и `http://127.0.0.1:5173`. Для production задайте `APP_ORIGINS` точным списком, включите `APP_ENV=production` и используйте HTTPS.

## Тесты и проверки

Из корня репозитория:

```bash
python -m pip install -r backend/requirements-dev.txt
python -m pytest
```

Для статической проверки:

```bash
ruff check backend/app backend/tests backend/migrations
ruff format --check backend/app backend/tests backend/migrations
cd backend && alembic check
```

Тестовые фикстуры создают отдельную временную SQLite-БД и применяют миграции Alembic. Локальный `backend/app.db` в тестах не используется.

## Карта кода

| Каталог/файл | Назначение |
| --- | --- |
| [`app/main.py`](app/main.py) | FastAPI-приложение, middleware, структурированные логи и healthcheck. |
| [`app/api/`](app/api/) | HTTP-маршруты, rate limit, Origin-проверка и error handlers. |
| [`app/schemas/`](app/schemas/) | Pydantic-контракты запросов и ответов. |
| [`app/services/`](app/services/) | Бизнес-валидация и SQL-операции форм, ответов и результатов. |
| [`app/db/`](app/db/) | Engine, сессии, зависимости и ORM-модели. |
| [`migrations/`](migrations/) | Версионируемые изменения схемы БД. |
| [`tests/`](tests/) | Интеграционные тесты API, БД и миграций. |

Транзакцией HTTP-запроса владеет `app.db.dependencies.get_db`: успешный endpoint коммитится, исключение откатывается. Публичная отправка анкеты дополнительно использует `BEGIN IMMEDIATE` для сериализации idempotency-ключа в SQLite.

## Авторизация и профиль

Сервис поддерживает два режима:

- anonymous browser mode — форма создаётся без регистрации и привязывается к HttpOnly cookie этого браузера;
- username account — регистрация, вход, logout, профиль и отзыв серверных сессий.

Регистрация из браузера с anonymous cookie преобразует текущего anonymous-владельца в аккаунт, поэтому формы не теряются. Account-сессии хранятся в `author_sessions`, cookie содержит только случайный токен, а в БД — его SHA-256-хеш.

Основные маршруты:

- `POST /api/v1/auth/register` и `POST /api/v1/auth/login`;
- `POST /api/v1/auth/logout`;
- `GET /api/v1/auth/me`;
- `PATCH /api/v1/auth/profile`;
- `POST /api/v1/auth/password`;
- `GET /api/v1/auth/sessions`;
- `DELETE /api/v1/auth/sessions/{session_id}`;
- `POST /api/v1/auth/sessions/revoke-all`.

Пароли хешируются PBKDF2-HMAC-SHA256 с индивидуальной солью. Смена пароля отзывает все остальные сессии, а logout и явный отзыв записывают `revoked_at` на сервере.

Подробный контракт и правила ошибок описаны в [`API.md`](API.md), физическая схема — в [`DATABASE.md`](DATABASE.md).

## Жизненный цикл форм

Опубликованные версии неизменяемы. Для редактирования опубликованной формы создаётся draft следующей версии (`POST /forms/{id}/versions/draft`), затем она сохраняется и публикуется отдельным version-aware маршрутом. Ответы хранят `form_version_id`, поэтому старые результаты не меняются и доступны через `/forms/{id}/versions/{version_id}/...`.

Порядок и условные переходы вопросов сохраняются в `flow` каждой версии. Правила срабатывают по выбранному варианту или оценке, а сервер проверяет обязательные вопросы только на пройденном пути. Граф и его ограничения описаны в [`API.md`](API.md).

Автор также может закрыть/повторно открыть сбор (`/close`, `/reopen` или `PATCH /collection`), архивировать/восстановить форму и безвозвратно удалить форму со всеми связанными результатами (`DELETE /forms/{id}`). Архив скрывает публичную форму, но не удаляет результаты.

## Границы MVP

Текущая реализация не включает полноценные аккаунты и восстановление доступа, logout/отзыв сессий, фоновую очистку истёкших idempotency-записей, межпроцессный rate limiter, резервное копирование и миграцию на PostgreSQL. Эти ограничения и критерии перехода описаны в `API.md`, `DATABASE.md` и `ARCHITECTURE.md`.
