"""Запуск через manage.py shell на отдельной восстановленной копии демонстрационной БД."""
import os
import re
from pathlib import Path
from statistics import median
from time import perf_counter

from django.db import connection, transaction
from django.test import Client
from modules.accounts.models import UserAccount
from modules.projects.models import Project


def run():
    db = connection.settings_dict
    if db["HOST"] != "127.0.0.1" or not re.fullmatch(r"drill_[0-9]{14}", db["NAME"]):
        raise RuntimeError("Требуется локальная копия drill_YYYYMMDDHHMMSS")
    lines = Path(os.environ["DRILL_LOGINS"]).read_text(encoding="utf-8-sig").splitlines()
    _, email, password = next(row.split(" | ") for row in lines if " | student01@lr4.test | " in row)
    student = UserAccount.objects.get(email=email)
    sample = Project.objects.filter(author=student, status="approved").first()
    client = Client(HTTP_HOST="127.0.0.1")
    if client.post("/login/", {"email": email, "password": password}, secure=True).status_code != 302:
        raise RuntimeError("Не удалось войти")
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL statement_timeout = '180s'")
        cursor.execute("""
            INSERT INTO accounts.user_account
              (id,email,full_name,status,pd_consent_at,registered_at,department_id)
            SELECT -i,'volume'||i||'@lr4.test','Студент '||i,'active',now(),now(),%s
            FROM generate_series(1,299) i
        """, [student.department_id])
        cursor.execute("""
            INSERT INTO projects.project
              (id,author_id,class_id,subject_id,title,topic,description,file_key,file_name,
               file_format,file_size,status,status_reason,rating,created_at,updated_at)
            SELECT 1000000+i,CASE WHEN i%%300=0 THEN %s ELSE -(i%%300) END,%s,%s,
              'Проект '||i,'Тема','Тест объёма','volume/'||i,'demo.docx','docx',1024,
              'approved','',5,now()-(i%%1095)*interval '1 day',now()
            FROM generate_series(1,%s) i
        """, [student.pk, sample.study_class_id, sample.subject_id, 550000 - Project.objects.count()])
        cursor.execute("""
            INSERT INTO projects.comment (id,project_id,author_id,body,is_grade_feedback,created_at)
            SELECT -i,1000000+i,%s,'Комментарий '||i,false,now() FROM generate_series(1,700) i
        """, [student.pk])
        cursor.execute("""
            INSERT INTO moderation.grade (id,project_id,author_id,value,kind,created_at)
            SELECT -i,1000000+i,%s,5,'teacher',now() FROM generate_series(1,700) i
        """, [UserAccount.objects.get(email="teacher@lr4.test").pk])
        cursor.execute("ANALYZE projects.project")
        cursor.execute("SELECT version()")
        print(cursor.fetchone()[0], Project.objects.count(), "projects")
    for path in ["/cabinet/", f"/projects/search/?subject={sample.subject_id}"]:
        times = []
        for _ in range(5):
            start = perf_counter()
            response = client.get(path, secure=True)
            times.append(round(perf_counter() - start, 4))
            if response.status_code != 200 or "Проект ".encode() not in response.content:
                raise RuntimeError(path)
        print(path, times, "median", median(times), "bytes", len(response.content))


with transaction.atomic():
    run()
    transaction.set_rollback(True)
print("After rollback", Project.objects.count())
