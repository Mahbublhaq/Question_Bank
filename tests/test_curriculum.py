import io

from sqlalchemy import func, select

from app.db import db_manager
from app.models import Chapter, Subject, Topic
from tests.conftest import new_client

CSV = ("class,medium,group,subject,chapter_no,chapter,topic\n"
       "8,bn,,গণিত,1,বীজগণিত,সূত্র\n"
       "8,bn,,গণিত,1,বীজগণিত,উৎপাদক\n"
       "8,bn,,গণিত,2,জ্যামিতি,\n"
       "9,en,Science,Physics,1,Motion,\n")


def upload(client, text, name="c.csv"):
    return client.post("/curriculum/import", data={"_csrf": "tok", "file": (io.BytesIO(text.encode("utf-8")), name)},
                       content_type="multipart/form-data")


def counts(app):
    with app.app_context():
        s = db_manager.get_session("main")
        return tuple(s.execute(select(func.count()).select_from(m)).scalar() for m in (Subject, Chapter, Topic))


def test_import_and_reimport_has_no_duplicates(app):
    c = new_client(app, "adm", "admin")
    assert upload(c, CSV).status_code == 200
    assert counts(app) == (2, 3, 2)
    upload(c, CSV)
    assert counts(app) == (2, 3, 2)


def test_bad_file_imports_nothing(app):
    c = new_client(app, "adm", "admin")
    bad = CSV + "99,bn,,X,1,Y,\n"
    r = upload(c, bad)
    assert "ভুল পাওয়া গেছে" in r.get_data(as_text=True)
    assert counts(app) == (0, 0, 0)


def test_xlsx_import(app):
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active
    ws.append(["class", "medium", "subject", "chapter"]); ws.append([8, "en", "Math", "Algebra"])
    buf = io.BytesIO(); wb.save(buf)
    c = new_client(app, "adm", "admin")
    c.post("/curriculum/import", data={"_csrf": "tok", "file": (io.BytesIO(buf.getvalue()), "c.xlsx")},
           content_type="multipart/form-data")
    assert counts(app) == (1, 1, 0)


def test_teacher_cannot_import_but_can_view(app):
    c = new_client(app, "t1", "teacher")
    assert c.get("/curriculum/import").status_code == 403
    assert c.get("/curriculum/").status_code == 200


def test_export_contains_imported_data(app):
    c = new_client(app, "adm", "admin")
    upload(c, CSV)
    body = c.get("/curriculum/export.csv").get_data(as_text=True)
    assert "বীজগণিত" in body and "Physics" in body
