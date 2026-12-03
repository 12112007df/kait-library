#!/usr/bin/env python3
"""М08: HTTP-характеризация исходного списка должников на временной SQLite-БД.

Запуск из корня проекта: python practice/m08/verify_debtors.py
Требования: Python 3.9+, PHP 8 с PDO SQLite. Никакие рабочие данные не меняются.
Результаты сохраняются в practice/m08/test-results.json и characterization.md.
"""
import argparse
import contextlib
import datetime as dt
import hashlib
import http.cookiejar
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

BASELINE = "3d3335b28de7e65937a43e66c7ee06423b9685dd"
ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def opener():
    return urllib.request.build_opener(NoRedirect(), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def http(client, url, data=None):
    form = urllib.parse.urlencode(data).encode() if data is not None else None
    request = urllib.request.Request(url, data=form)
    try:
        with client.open(request, timeout=8) as resp:
            return resp.status, resp.read().decode("utf-8"), resp.headers.get("Location", "")
    except urllib.error.HTTPError as resp:
        return resp.code, resp.read().decode("utf-8"), resp.headers.get("Location", "")


def schema_sql():
    schema = (ROOT / "database/schema.sql").read_text(encoding="utf-8")
    schema = re.sub(r"^SET NAMES .*?;\s*", "", schema, flags=re.M)
    schema = re.sub(r"INT AUTO_INCREMENT PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT", schema)
    schema = re.sub(r"ENUM\([^)]*\)", "TEXT", schema)
    return re.sub(r"\) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;", ");", schema)


def fixture(path, today, category, loans):
    """Пересоздаёт только одноразовую БД. loans: (смещение срока, закрыта ли выдача)."""
    if path.exists():
        path.unlink()
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(schema_sql())
        password = hashlib.md5(b"m08-fixture-password").hexdigest()
        for uid, name, email, role, cat in [
            (1, "Тестовый библиотекарь", "librarian@example.invalid", "librarian", "staff"),
            (2, "Тестовый читатель", "reader@example.invalid", "reader", category),
            (3, "Тестовый администратор", "admin@example.invalid", "admin", "staff"),
        ]:
            db.execute("INSERT INTO users (id,full_name,email,password,role,category,group_name,created_at) VALUES (?,?,?,?,?,?,?,?)",
                       (uid, name, email, password, role, cat, "TEST", today.isoformat()))
        for i, (offset, closed) in enumerate(loans, 1):
            db.execute("INSERT INTO books (id,title,author,created_at) VALUES (?,?,?,?)",
                       (i, f"Учебная книга {i}", "Учебный автор", today.isoformat()))
            db.execute("INSERT INTO copies (id,book_id,inventory_number,status) VALUES (?,?,?,?)",
                       (i, i, f"INV-M08-{i}", "available" if closed else "issued"))
            db.execute("INSERT INTO loans (id,copy_id,user_id,librarian_id,issued_at,due_at,returned_at) VALUES (?,?,?,?,?,?,?)",
                       (i, i, 2, 1, (today-dt.timedelta(days=30)).isoformat(),
                        (today+dt.timedelta(days=offset)).isoformat(), today.isoformat() if closed else None))
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def snapshot(path):
    with sqlite3.connect(path) as db:
        return "\n".join(db.iterdump())


def check_case(base, db, today, spec):
    tid, description, category, loans, role, expected = spec
    fixture(db, today, category, loans)
    before = snapshot(db)
    client = opener()
    if role != "guest":
        status, _, location = http(client, base+"?page=login", {"email":role+"@example.invalid","password":"m08-fixture-password"})
        if status != 302 or "page=catalog" not in location:
            raise RuntimeError(f"{tid}: login failed: {status} {location}")
    status, body, location = http(client, base+"?page=debtors")
    count = len(re.findall(r"<td>INV-M08-\d+</td>", body))
    cards = body.count('class="card debtor"')
    fines = [int(x) for x in re.findall(r"Итого штраф: (\d+) руб\.",body)]
    actual = [status, cards, count, sum(fines)]
    unchanged = before == snapshot(db)
    if status == 200:
        expected_empty = expected[1] == 0
        markup_ok = ("Должников нет." in body) == expected_empty and "<h1>Должники</h1>" in body
    elif status == 403:
        markup_ok = "Доступ запрещён" in body
    else:
        markup_ok = status == 302 and "page=login" in location
    return dict(id=tid,description=description,category=category,loans=loans,role=role,
                expected=expected,actual=actual,unchanged=unchanged,html_ok=markup_ok,
                passed=actual==expected and unchanged and markup_ok)


def report_md(results):
    lines = ["# М08. Характеризационные проверки списка должников", "",
             "Срез исходного кода: "+BASELINE+".",
             "Дата PHP (Europe/Moscow): "+results["date"]+".",
             "Окружение: "+results["php"]+"; "+results["db_mode"]+".",
             "Использованы синтетические записи и одноразовая БД на основе database/schema.sql; "
             "исходные таблицы и рабочая БД не менялись.", "",
             "Для каждого случая: заново создать БД; выполнить вход указанной ролью (кроме гостя); "
             "вызвать GET /index.php?page=debtors; проверить HTTP-статус, число карточек и строк, "
             "итоговые штрафы, текст страницы и SQL-снимки до/после. Даты сроков заданы относительно "
             "начала текущего дня PHP; закрытые выдачи имеют returned_at. Восстановление — удалить "
             "одноразовую БД и создать новую из схемы. Снимки сравниваются полностью через iterdump().", "",
             "Формат ожидаемого и фактического результата: HTTP / карточки / строки / штраф, руб.", "",
             "| № | Исходные данные и ветвь | Ожидаемо по коду | Фактически | БД без изменений | Итог |",
             "|---|---|---|---|---|---|"]
    for row in results["cases"]:
        fmt=lambda a:" / ".join(map(str,a))
        lines.append("| {} | {} | {} | {} | {} | {} |".format(row["id"],row["description"],
                     fmt(row["expected"]),fmt(row["actual"]),"да" if row["unchanged"] else "нет",
                     "PASS" if row["passed"] else "FAIL"))
    lines += ["",f"Результат: {results['passed']}/{len(results['cases'])} проверок пройдено.",
              "", "## Расхождения", "",
              "README.md и config/config.php устанавливают 10 руб./день. В ReportService::debtors() "
              "на строке 26 применяется литерал 15, поэтому фактические штрафы для трёх дней равны 45 руб., "
              "а не 30 руб. Это расхождение подтверждается обычным тестом T1, а не исправляется в М08: "
              "характеризационные тесты фиксируют исходное поведение перед М09.",
              "Преподаватель с просрочкой попадает в отчёт, хотя штраф равен нулю. "
              "Срок, равный текущей дате, не считается просрочкой.",
              "", "Ограничения: тестовый SQLite не воспроизводит все особенности MySQL/MariaDB. "
              "Проверка касается HTML-страницы; CSV вне границ сценария. "
              "Браузерный UI и личный компьютер студента не тестировались.",
              "", "Повтор: python practice/m08/verify_debtors.py. "
              "Машиночитаемые результаты — test-results.json.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge", action="store_true", help="Явно использовать тестовый Python/SQLite адаптер, если PHP PDO SQLite недоступен.")
    args = parser.parse_args()
    php = shutil.which("php")
    if not php:
        raise SystemExit("PHP не найден")
    version = subprocess.check_output([php,"-r","echo PHP_VERSION;"],text=True)
    date = subprocess.check_output([php,"-r","date_default_timezone_set('Europe/Moscow'); echo date('Y-m-d');"],text=True)
    today = dt.date.fromisoformat(date)
    drivers = subprocess.check_output([php,"-r","echo implode(',',PDO::getAvailableDrivers());"],text=True)
    if "sqlite" not in drivers.split(",") and not args.bridge:
        raise SystemExit("Нет PDO SQLite; установите расширение php-sqlite3 или явно выберите --bridge.")
    cases = [
        ("T1","Студент, открытая выдача: срок −3 дня","student",[(-3,False)],"librarian",[200,1,1,45]),
        ("T2","Студент, срок сегодня (граница)","student",[(0,False)],"librarian",[200,0,0,0]),
        ("T3","Преподаватель, срок −3 дня","teacher",[(-3,False)],"librarian",[200,1,1,0]),
        ("T4","Студент, срок −3 дня, выдача закрыта","student",[(-3,True)],"librarian",[200,0,0,0]),
        ("T5","Студент, две выдачи: −3 и −1 день","student",[(-3,False),(-1,False)],"librarian",[200,1,2,60]),
        ("T6","Студент, срок +1 день","student",[(1,False)],"librarian",[200,0,0,0]),
        ("T7","Вошедший читатель, попытка открыть отчёт","student",[(-3,False)],"reader",[403,0,0,0]),
        ("T8","Гость, попытка открыть отчёт","student",[(-3,False)],"guest",[302,0,0,0]),
        ("T9","Администратор, просроченная выдача студента","student",[(-1,False)],"admin",[200,1,1,15]),
        ("T10","Сотрудник, открытая выдача: срок −2 дня","staff",[(-2,False)],"librarian",[200,1,1,0]),
    ]
    with tempfile.TemporaryDirectory(prefix="m08-") as work:
        work = Path(work)
        for folder in ("config","src","public","templates"):
            shutil.copytree(ROOT/folder,work/folder)
        db = work/"m08.sqlite"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port = sock.getsockname()[1]
        (work/".env").write_text(f"DB_DRIVER=sqlite\nDB_NAME={db.as_posix()}\nAPP_URL=http://127.0.0.1:{port}\nAPP_DEBUG=false\n",encoding="utf-8")
        fixture(db,today,"student",[])
        cmd = [php]
        env = os.environ.copy()
        if args.bridge:
            env.update(M08_DB=str(db), M08_PYTHON=shutil.which("python3") or shutil.which("python"))
            cmd += ["-d","auto_prepend_file="+str(OUT/"sqlite-bridge.php")]
        sessions=work/"sessions"
        sessions.mkdir()
        cmd += ["-d","session.save_path="+str(sessions),"-S",f"127.0.0.1:{port}","-t",str(work/"public")]
        with (work/"server.log").open("w+",encoding="utf-8") as log:
            server = subprocess.Popen(cmd,cwd=work,env=env,stdout=log,stderr=log)
            try:
                base=f"http://127.0.0.1:{port}/index.php"
                for _ in range(80):
                    try:
                        with socket.create_connection(("127.0.0.1",port),timeout=.2):
                            break
                    except OSError:
                        time.sleep(.1)
                else:
                    raise RuntimeError("PHP server startup failed")
                results=[check_case(base,db,today,spec) for spec in cases]
            except Exception:
                log.seek(0)
                print(log.read())
                raise
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
    record={"baseline":BASELINE,"date":date,"php":"PHP "+version,
            "db_mode":"SQLite "+sqlite3.sqlite_version+" через тестовый адаптер Python (PDO SQLite отсутствует)" if args.bridge else "SQLite через штатный Database/PDO",
            "source_sha1":hashlib.sha1(b"blob "+str((ROOT/"src/ReportService.php").stat().st_size).encode()+b"\0"+(ROOT/"src/ReportService.php").read_bytes()).hexdigest(),
            "passed":sum(x["passed"] for x in results),"cases":results}
    (OUT/"test-results.json").write_text(json.dumps(record,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (OUT/"characterization.md").write_text(report_md(record),encoding="utf-8")
    print(f"{record['passed']}/{len(results)} PASS; {record['php']}; {record['db_mode']}; {date}")
    if record["passed"] != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
