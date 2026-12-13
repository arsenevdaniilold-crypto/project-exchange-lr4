# Система обмена учебными проектами

ЛР4, вариант 38. TASK-001 добавляет локальный каркас модульного монолита на Django 5.2 LTS. Сценарий и связь с ЛР3 описаны в [спецификации](specs/001-start-page/spec.md).

## Локальный запуск в PowerShell

Из корня репозитория, с Python 3.12:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DJANGO_SECRET_KEY = (& .\.venv\Scripts\python.exe -c "from secrets import token_urlsafe; print(token_urlsafe(48))")
$env:DJANGO_DEBUG = "1"
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py test web
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Откройте `http://127.0.0.1:8000/`. Стартовая страница показывает заголовок «Система обмена учебными проектами». В этом объёме для запуска не требуется база данных. Сервер предназначен для локальной проверки.
