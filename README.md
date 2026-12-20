# Обращение жителя — диспетчерская управляющей компании

[![CI/CD](https://github.com/<owner>/<repo>/actions/workflows/pipeline.yml/badge.svg)](https://github.com/<owner>/<repo>/actions/workflows/pipeline.yml)

Учебное приложение (РГЗ, вариант 9) по дисциплине «Разработка программных приложений»:
REST API для обработки обращений жителей — от регистрации до закрытия работ.
Стек: Python 3.12, FastAPI, SQLAlchemy 2.x, PostgreSQL 16, Docker, Docker Compose, GitHub Actions.

Аутентификация не реализована: роль и имя исполнителя передаются заголовками (учебная модель).

## Структура репозитория

| Путь | Содержимое |
|---|---|
| `docs/` | BPMN-диаграмма (`bpmn/process.bpmn`, `bpmn/process.png`), диаграмма состояний (`states/state_diagram.dot`, `.png`), таблица переходов `transitions.md`, `benchmark/` — вариант конвейера для замера времени |
| `app/` | Код приложения: модели, схемы, паттерн «Состояние», сервис, эндпоинты |
| `scripts/` | `create_schema.py` (создание схемы БД, запускает сервис `migrate`), `smoke_test.sh` (проверка после деплоя) |
| `tests/` | Тесты pytest на реальной PostgreSQL |
| `Dockerfile` | Двухэтапная сборка образа |
| `compose.yaml` | Окружение: `db`, `migrate`, `app` |
| `.github/workflows/pipeline.yml` | Конвейер CI/CD |

## Запуск в Docker Compose

```bash
POSTGRES_PASSWORD='<пароль>' docker compose up -d --build
curl http://localhost:8000/health        # {"status":"ok","db":"ok"}
# документация API: http://localhost:8000/docs
docker compose down -v                   # остановить и удалить данные
```

## Локальный запуск и тесты

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
export DB_HOST=localhost POSTGRES_PASSWORD='<пароль>'  # PostgreSQL 16 должен быть запущен
python -m scripts.create_schema
uvicorn app.main:app --reload
pytest
ruff check .
```

## Заголовки запроса

| Заголовок | Значение |
|---|---|
| `X-Role` | Код роли: `resident`, `dispatcher`, `master`, `contractor`, `system` |
| `X-Actor` | Имя исполнителя. Передаётся в процентной кодировке (`urllib.parse.quote`), так как HTTP-заголовки только ASCII |

## Эндпоинты (`/api/v1/appeals`)

| Метод и путь | Назначение | Успех |
|---|---|---|
| `POST /appeals` | Создать обращение (роль `resident`) | 201 |
| `GET /appeals/{id}` | Получить обращение | 200 |
| `GET /appeals` | Список: `status` (несколько), `created_from`, `created_to`, `category`, `priority`, `limit` (≤100), `offset`; сортировка по `created_at` убыв. | 200 `{items, total}` |
| `GET /appeals/{id}/actions` | Действия, доступные роли из `X-Role` в текущем состоянии | 200 |
| `POST /appeals/{id}/actions/{action}` | Выполнить действие; тело: `comment` и поля, которые нужны действию | 200 |
| `GET /appeals/{id}/history` | История действий по порядку | 200 |
| `GET /health` | Проверка БД (`SELECT 1`) | 200 / 503 |

Ошибки имеют единый формат `{"error": "<код>", "detail": "<описание>"}`:
404 — `not_found`; 403 — `forbidden`; 409 — `invalid_state`; 422 — `condition_not_met`, `invalid_data`, `validation_error`, `unknown_action`.

Пример: диспетчер назначает мастера и подрядчика.

```bash
curl -X POST "http://localhost:8000/api/v1/appeals/<id>/actions/assign" \
  -H "X-Role: dispatcher" -H "X-Actor: Petrova" -H "Content-Type: application/json" \
  -d '{"master": "Сидоров П.П.", "contractor": "ООО Ремстрой"}'
```

## Документы проекта

Диаграммы и таблица переходов генерируются из одного описания:

```bash
pip install matplotlib && python docs/tools/build_docs.py
```

Для PNG диаграммы состояний нужен Graphviz (`dot`). BPMN-файл открывается в bpmn.io или Camunda Modeler.
12