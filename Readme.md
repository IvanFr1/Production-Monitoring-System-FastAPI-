# Production Monitoring Service

Веб-приложение для мониторинга производства (ТПА, загрузчики, пресс-формы)  
Стек: **FastAPI + SQLAlchemy (async) + PostgreSQL + Alembic + Jinja2**

---

## 🖥 Требования

- Python 3.11+
- PostgreSQL 14+
- Git

Проверка версий:

```bash
python --version
psql --version
git --version

📥 Клонирование репозитория


git clone https://github.com/IvanFr1/Production_monitoring.git
cd Production_service

🐍 Виртуальное окружение
Linux / macOS
python -m venv venv
source venv/bin/activate

📦 Установка зависимостей
pip install --upgrade pip
pip install -r requirements.txt


🗄 Настройка базы данных PostgreSQL

1️⃣ Войти под postgres:

psql -U postgres

2️⃣ Создать базу данных

CREATE DATABASE production_menshen;

3️⃣ Создать пользователя и дать права

CREATE USER production_user WITH PASSWORD 'strong_password';
ALTER ROLE production_user SET client_encoding TO 'utf8';
ALTER ROLE production_user SET default_transaction_isolation TO 'read committed';
ALTER ROLE production_user SET timezone TO 'UTC';
GRANT ALL PRIVILEGES ON DATABASE production_menshen TO production_user;

4️⃣ Выйти из psql

\q


⚙ Настройка подключения к БД
В файле Production_monitoring/database.py укажи строку подключения:

DATABASE_URL = "postgresql+asyncpg://production_user:strong_password@localhost:5432/production_menshen"

🧬 Миграции базы данных (Alembic)
Применить все миграции:

alembic upgrade head
Проверить текущую версию:

alembic current

🚀 Запуск приложения
Локально:
uvicorn Production_monitoring.main:app --reload
С доступом из сети:
uvicorn Production_monitoring.main:app --reload --host 0.0.0.0 --port 8000

🌐 Доступ к приложению
Локально: http://127.0.0.1:8000

В сети: http://<IP_КОМПЬЮТЕРА>:8000
Пример: http://192.168.0.105:8000

🛠 Полезные команды

Остановить сервер: Ctrl + C

Проверить установленные пакеты: pip freeze

⚠️ Проблемы

Ошибка 500 при длинных данных → ограничить длину полей в формах

Не открывается с телефона → проверить --host 0.0.0.0, сеть и брандмауэр