# Только для локального стенда. Создаёт новую БД, существующие не перезаписывает.
param([Parameter(Mandatory)][string]$Python, [Parameter(Mandatory)][string]$DemoLogins)
$ErrorActionPreference = 'Stop'
if ($env:POSTGRES_HOST -ne '127.0.0.1' -or $env:POSTGRES_PORT -ne '55432' -or $env:POSTGRES_DB -ne 'lr4') {
    throw 'Expected local lr4 database'
}
$container = 'shitselov-lr4-postgres'
$id = Get-Date -Format yyyyMMddHHmmss
$db = "drill_$id"
$file = "/tmp/$db.dump"
function Invoke-DatabaseTool {
    docker exec -u postgres $container @args
    if ($LASTEXITCODE) { throw "Database operation failed: $($args[0])" }
}
Invoke-DatabaseTool pg_dump -U lr4 -Fc -f $file lr4
Invoke-DatabaseTool pg_restore --list $file | Out-Null
$watch = [Diagnostics.Stopwatch]::StartNew()
Invoke-DatabaseTool createdb -U lr4 -T template0 $db
Invoke-DatabaseTool pg_restore -U lr4 --exit-on-error --single-transaction -d $db $file
$original = $env:POSTGRES_DB
try {
    $env:POSTGRES_DB = $db
    $env:DRILL_LOGINS = $DemoLogins
    $code = @'
import os
from pathlib import Path
from django.test import Client
from django.db import connection
from modules.projects.models import Project
assert connection.settings_dict["NAME"].startswith("drill_")
lines = Path(os.environ["DRILL_LOGINS"]).read_text(encoding="utf-8-sig").splitlines()
_, email, password = next(row.split(" | ") for row in lines if " | student01@lr4.test | " in row)
client = Client(HTTP_HOST="127.0.0.1")
response = client.post("/login/", {"email": email, "password": password}, secure=True)
assert response.status_code == 302 and response.url == "/cabinet/"
assert client.get("/cabinet/", secure=True).status_code == 200
project = Project.objects.get(author__email=email, file_name="sample.docx", status="approved", title="Пробная публикация ГР-38")
path = f"/projects/{project.pk}/"
assert client.get(path, secure=True).status_code == 200
download = client.get(path + "download/", secure=True)
assert download.status_code == 200
assert b"".join(download.streaming_content) == Path("common/fixtures/sample.docx").read_bytes()
print("Login, cabinet, project and S3 file OK", project.pk, project.rating)
'@
    & $Python manage.py shell -c $code
    if ($LASTEXITCODE) {throw 'Restored application check failed'}
    Write-Output "Database $db, dump $file, elapsed $($watch.Elapsed.TotalSeconds) seconds"
} finally {
    $env:POSTGRES_DB = $original
    Remove-Item Env:DRILL_LOGINS
}
