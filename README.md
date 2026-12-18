# Система обмена учебными проектами

ЛР4, вариант 38. Приложение на Django 5.2 LTS для загрузки, модерации и оценки студенческих работ. Преподаватель управляет классом, студент отправляет документ, модератор принимает решение. Автор видит результат в кабинете.

## Материалы для защиты

- [Сценарий TASK-001 → TASK-003](specs/001-start-page/spec.md), [план до разработки](specs/001-start-page/plan.md) и [шаги T001–T004](specs/001-start-page/tasks.md).
- [Журнал каркаса](.ai-log/TASK-001.md), [проверка шаблона](.ai-log/TASK-003.md) и [решения по ревью PostgreSQL](.ai-log/TASK-002.md).
- [Расширенный сценарий](specs/002-project-workflow/plan.md), [программа испытаний](docs/Приёмка.md), [результаты стенда](docs/Стенд.md) и [инструкции по ролям](docs/guide/).

Для показа истории выполните `git show db292db:specs/001-start-page/plan.md`, затем `git log --graph --oneline --all --grep=TASK-00[13]`. До первого коммита реализации в истории уже есть план.

Для проверки стартовой страницы запустите приложение с локальной статикой. В отдельном терминале с Node.js, Playwright и Edge выполните `node ops/check-start.cjs`. Сценарий проверяет HTTP 200, русский заголовок, видимость текста, ширину документа, источник ресурсов и лимит 300 КБ. Результат записывается в [протокол](docs/start-page-check.json). Функции кабинета и полный набор тестов требуют настроенной БД. Локальные ключи и данные для входа в поставку не входят.

## Локальный запуск в PowerShell

Из корня репозитория, с Python 3.12:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DJANGO_SECRET_KEY = (& .\.venv\Scripts\python.exe -c "from secrets import token_urlsafe; print(token_urlsafe(48))")
$env:DJANGO_DEBUG = "0"
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py test web.tests.ScaffoldTests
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

Для запуска приложения создайте роль `lr4_runtime` отдельной командой после миграций. Выберите стойкий пароль и сохраните его локально:

```powershell
$env:LR4_RUNTIME_DB_PASSWORD = (& .\.venv\Scripts\python.exe -c "from secrets import token_urlsafe; print(token_urlsafe(36))")
.\.venv\Scripts\python.exe manage.py provision_runtime_db
$env:POSTGRES_USER = "lr4_runtime"
$env:POSTGRES_PASSWORD = $env:LR4_RUNTIME_DB_PASSWORD
```

Для миграций и тестов используйте отдельный PowerShell с реквизитами владельца БД. После миграции, создающей таблицы, повторите `provision_runtime_db` из сессии владельца с сохранённым паролем роли.

С уже применёнными миграциями и настроенной ролью проверьте реальные права отдельного подключения:

```powershell
$env:TEST_RUNTIME_DB = "1"
.\.venv\Scripts\python.exe -m unittest config.db.test_runtime_role modules.projects.test_runtime_acl
Remove-Item Env:TEST_RUNTIME_DB
```

## Локальное S3-хранилище

В том же PowerShell задайте свои реквизиты. Сохраняйте их для повторных запусков с тем же томом.

```powershell
$env:S3_ACCESS_KEY = "lr4-local"
$env:S3_SECRET_KEY = (& .\.venv\Scripts\python.exe -c "from secrets import token_urlsafe; print(token_urlsafe(36))")
$env:S3_BUCKET = "lr4-projects"
$env:S3_PORT = "58333"
$env:S3_ENDPOINT = "http://127.0.0.1:$env:S3_PORT"
docker compose -f compose.storage.yaml up -d
Test-NetConnection 127.0.0.1 -Port $env:S3_PORT
```

Дождитесь `TcpTestSucceeded: True`. Для проверки выполните `$env:TEST_LOCAL_S3 = "1"`, затем `.\.venv\Scripts\python.exe -m unittest integrations.storage.test_s3`.
## Локальный каталог для регистрации

Задайте собственные локальные пароли `LR4_LDAP_ADMIN_PASSWORD` и `LR4_LDAP_PASSWORD`. Запустите контейнер, создайте синтетические записи и разрешите приложению только чтение:

```powershell
docker compose -f compose.directory.yaml up -d
.\.venv\Scripts\python.exe -m integrations.directory.seed_local
Get-Content -Raw integrations/directory/local_reader.ldif | docker compose -f compose.directory.yaml exec -T directory ldapmodify -Q -Y EXTERNAL -H ldapi:///
$env:LR4_LDAP_URL = "ldap://127.0.0.1:53890"
$env:LR4_LDAP_BASE = "dc=lr4,dc=test"
$env:LR4_LDAP_BIND_DN = "cn=reader,dc=lr4,dc=test"
$env:LR4_LDAP_GUID_ATTRIBUTE = "entryUUID"
$env:LR4_LDAP_DEPARTMENT_ATTRIBUTE = "ou"
$env:LR4_LDAP_GROUP_CLASS = "groupOfNames"
$env:TEST_LOCAL_LDAP = "1"
.\.venv\Scripts\python.exe -m unittest integrations.directory.test_ldap
```

Для внешнего AD используйте LDAPS, сертификат доверенного центра и сервисную учётную запись для чтения. По умолчанию адаптер запрашивает `objectGUID`, `department` и класс `group`.
## Ссылки в почтовой очереди

Укажите адрес приложения в `LR4_PUBLIC_ORIGIN`, например `http://127.0.0.1:8000`. Для писем подтверждения нужен постоянный ключ:

```powershell
$env:LR4_MAIL_KEY = (& .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
```

Сохраните ключ локально и используйте его при повторных запусках приложения и почтового обработчика. В репозиторий ключ не добавляется.
## Локальная доставка почты

```powershell
docker compose -f compose.mail.yaml up -d
$env:LR4_SMTP_HOST = "127.0.0.1"
$env:LR4_SMTP_PORT = "51025"
$env:LR4_SMTP_MODE = "plain"
$env:LR4_SMTP_FROM = "system@lr4.test"
$env:LR4_SCHEDULER_ENABLED = "1"
.\.venv\Scripts\python.exe manage.py run_scheduler
```

Mailpit принимает тестовые письма на [127.0.0.1:58025](http://127.0.0.1:58025). Приложение и планировщик используют один ключ `LR4_MAIL_KEY` и одну базу. Для проверки одного текущего интервала добавьте `--once`. Внешний сервер использует `starttls` или `tls`.
