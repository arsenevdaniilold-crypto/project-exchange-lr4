# Система обмена учебными проектами

ЛР4, вариант 38. TASK-001 добавляет локальный каркас модульного монолита на Django 5.2 LTS. Сценарий и связь с ЛР3 описаны в [спецификации](specs/001-start-page/spec.md).

## Локальный запуск в PowerShell

Из корня репозитория, с Python 3.12:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DJANGO_SECRET_KEY = (& .\.venv\Scripts\python.exe -c "from secrets import token_urlsafe; print(token_urlsafe(48))")
$env:DJANGO_DEBUG = "0"
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py test web
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --insecure
```

Откройте `http://127.0.0.1:8000/`. Сервер предназначен для локальной проверки.

## PostgreSQL и миграции

Для работы с данными задайте параметры подключения в том же PowerShell и запустите PostgreSQL через Docker Compose:

```powershell
$env:POSTGRES_DB = "lr4"
$env:POSTGRES_USER = "lr4"
$env:POSTGRES_PASSWORD = (& .\.venv\Scripts\python.exe -c "from secrets import token_urlsafe; print(token_urlsafe(36))")
$env:POSTGRES_HOST = "127.0.0.1"
$env:POSTGRES_PORT = "55432"
docker compose up -d --wait db
.\.venv\Scripts\python.exe manage.py migrate
```

Для повторных запусков с существующим томом используйте тот же пароль роли PostgreSQL. Храните локальные значения вне Git. Команда миграции создаёт схемы `accounts`, `access_control`, `classes`, `projects`, `moderation`, `notifications`, `reports` и `audit`.
