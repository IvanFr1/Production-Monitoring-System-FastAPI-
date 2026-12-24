# Production Monitoring System

Система мониторинга и управления производственными процессами
литья пластмасс под давлением.

Проект предназначен для сбора данных с производственного оборудования,
контроля состояния термопластавтоматов (ТПА), управления пресс-формами
и анализа производственных показателей.

## Основные возможности

- Мониторинг состояния ТПА в реальном времени.
- Асинхронный опрос контроллеров MegaD-2561.
- Расчёт фактического времени цикла.
- Контроль количества смыканий.
- Управление термопластавтоматами.
- Управление пресс-формами.
- Управление загрузчиками сырья.
- Авторизация пользователей и разграничение прав доступа.
- Обновление Dashboard через WebSocket.

## Технологический стек

| Технология | Назначение |
|---|---|
| Python 3.12+ | Основной язык разработки |
| FastAPI | Backend |
| Uvicorn | ASGI-сервер |
| SQLAlchemy 2.0 | ORM |
| PostgreSQL | База данных |
| Asyncpg | Асинхронный драйвер PostgreSQL |
| Alembic | Управление миграциями |
| HTTPX | Асинхронные HTTP-запросы |
| Asyncio | Конкурентный опрос оборудования |
| WebSocket | Обновление данных в реальном времени |
| Jinja2 | HTML-шаблоны |
| uv | Управление зависимостями |
| uv_build | Сборка Python-пакета |

## Требования

- Python 3.12+
- PostgreSQL 14+
- Git
- uv

Проверка установленного окружения:

```bash
python3 --version
psql --version
git --version
uv --version
```

## Установка

### 1. Клонирование репозитория

```bash
git clone https://github.com/IvanFr1/Production-Monitoring-System-FastAPI-.git
cd Production-Monitoring-System-FastAPI-
```

### 2. Установка uv

Linux / macOS:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

```bash
source "$HOME/.local/bin/env"
```

### 3. Установка зависимостей

```bash
uv sync --locked
```

Команда создаёт виртуальное окружение `.venv`,
устанавливает зависимости из `uv.lock`
и устанавливает приложение в editable-режиме.

### 4. Активация виртуального окружения

Linux / macOS:

```bash
source .venv/bin/activate
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

При использовании `uv run` ручная активация необязательна.

## Структура проекта

```text
.
├── alembic/
│   ├── versions/
│   ├── env.py
│   └── script.py.mako
├── docs/
│   └── architecture.md
├── src/
│   └── app/
│       ├── middlewares/
│       ├── models/
│       ├── services/
│       ├── static/
│       ├── templates/
│       ├── utils/
│       ├── views/
│       ├── __init__.py
│       ├── config.py
│       ├── database.py
│       └── main.py
├── .gitignore
├── .dockerignore
├── alembic.ini
├── check_ports.py
├── compose.yaml
├── Dockerfile
├── pyproject.toml
├── uv.lock
└── Readme.md
```

## Архитектура

Проект использует структуру src layout.

Целевая архитектура — модульный монолит с разделением
по предметным областям и независимым процессом
мониторинга производственного оборудования.

Подробное описание архитектуры:

[Документация проекта](docs/architecture.md)

## Настройка PostgreSQL

### 1. Подключение к PostgreSQL

```bash
sudo -u postgres psql
```

### 2. Создание пользователя

```sql
CREATE USER production_user;
```

Установка пароля в интерактивном режиме:

```text
\password production_user
```

### 3. Создание базы данных

```sql
CREATE DATABASE production_menshen
    OWNER production_user
    ENCODING 'UTF8';
```

### 4. Настройка пользователя

```sql
ALTER ROLE production_user SET client_encoding TO 'utf8';

ALTER ROLE production_user
SET default_transaction_isolation TO 'read committed';

ALTER ROLE production_user SET timezone TO 'UTC';
```

### 5. Выход из PostgreSQL

```text
\q
```

## Конфигурация приложения

В текущей версии параметры подключения находятся в:

- `src/app/database.py` — подключение приложения.
- `alembic.ini` — подключение Alembic.
- `src/app/config.py` — параметры конфигурации.

Формат строки подключения приложения:

```text
postgresql+asyncpg://USER:PASSWORD@HOST:PORT/DATABASE
```

Формат строки подключения Alembic:

```text
postgresql+psycopg2://USER:PASSWORD@HOST:PORT/DATABASE
```

Перед началом работы необходимо проверить параметры
подключения и убедиться, что используется нужная база данных.

Не добавляйте реальные пароли и секретные ключи в Git.

Централизованное управление настройками через
pydantic-settings запланировано в рамках рефакторинга.

## Миграции базы данных

Просмотр истории миграций:

```bash
uv run alembic history --verbose
```

Просмотр последней ревизии:

```bash
uv run alembic heads
```

Проверка текущей ревизии базы данных:

```bash
uv run alembic current
```

Применение миграций к настроенной базе данных:

```bash
uv run alembic upgrade head
```

Создание новой миграции:

```bash
uv run alembic revision --autogenerate -m "migration description"
```

Генерация SQL без применения миграций:

```bash
uv run alembic upgrade head --sql
```

Перед применением миграций к существующей базе данных
необходимо проверить текущую ревизию, содержимое миграций
и наличие резервной копии.

## Запуск приложения

### Режим разработки

```bash
uv run uvicorn app.main:app --reload
```

### Запуск в локальной сети

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Остановка приложения

Нажмите `Ctrl + C`.

В текущей реализации запуск приложения инициирует
фоновый опрос производственного оборудования.

До выделения мониторинга в отдельный процесс следует
использовать один экземпляр приложения для опроса
одного и того же оборудования.

## Доступ к приложению

| Ресурс | Адрес |
|---|---|
| Главная страница | http://127.0.0.1:8000 |
| Dashboard | http://127.0.0.1:8000/dashboard |
| Swagger UI | http://127.0.0.1:8000/docs |
| ReDoc | http://127.0.0.1:8000/redoc |
| OpenAPI | http://127.0.0.1:8000/openapi.json |

Доступность страниц зависит от настроек авторизации.

## Управление зависимостями

Добавление зависимости:

```bash
uv add package-name
```

Добавление зависимости для разработки:

```bash
uv add --dev package-name
```

Удаление зависимости:

```bash
uv remove package-name
```

Просмотр дерева зависимостей:

```bash
uv tree
```

Проверка совместимости зависимостей:

```bash
uv pip check
```

Синхронизация виртуального окружения:

```bash
uv sync --locked
```

## Сборка проекта

```bash
uv build
```

После сборки в директории `dist/` создаются:

- Wheel (`.whl`).
- Source distribution (`.tar.gz`).

## Docker

В репозитории подготовлена начальная конфигурация
Docker и Docker Compose для разработки.

Полноценная контейнеризация приложения запланирована
после завершения рефакторинга backend.

## План развития

- [x] Переход на uv.
- [x] Переход на src layout.
- [x] Восстановление истории миграций Alembic.
- [x] Асинхронный опрос ТПА.
- [x] Повышение точности измерения времени цикла.
- [ ] Централизованная конфигурация приложения.
- [ ] Структурированное логирование.
- [ ] Рефакторинг моделей SQLAlchemy.
- [ ] Разделение приложения на функциональные модули.
- [ ] Выделение мониторинга в отдельный процесс.
- [ ] Автоматическое тестирование.
- [ ] История эксплуатации пресс-форм.
- [ ] Учёт производственных циклов.
- [ ] Учёт простоев.
- [ ] Производственная аналитика и OEE.
- [ ] Управление техническим обслуживанием.
- [ ] Контейнеризация приложения.
- [ ] CI/CD.
- [ ] Разработка нового пользовательского интерфейса.
