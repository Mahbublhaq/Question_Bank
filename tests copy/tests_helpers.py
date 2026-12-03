from app.db import db_manager
from app.models import Chapter, Subject


def seed_subject(app, two=False):
    with app.app_context():
        with db_manager.session_scope("main") as s:
            sub = Subject(class_name="8", medium="bn", group_name="", name="Math", version="")
            s.add(sub); s.flush()
            ch = Chapter(subject_id=sub.id, number=1, name="Algebra"); s.add(ch); s.flush()
            ids = {"subject": str(sub.id), "chapter": str(ch.id)}
            if two:
                sub2 = Subject(class_name="9", medium="bn", group_name="", name="Physics", version="")
                s.add(sub2); s.flush()
                ch2 = Chapter(subject_id=sub2.id, number=1, name="Motion"); s.add(ch2); s.flush()
                ids["other_chapter"] = str(ch2.id)
    from tests.conftest import assign_all_subjects
    assign_all_subjects(app)
    return ids
