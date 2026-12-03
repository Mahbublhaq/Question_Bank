"""Admin-controlled responsibilities: teacher -> subjects, operator -> classes."""
from sqlalchemy import delete, select

from app.models import CLASS_ORDER, OperatorClass, Subject, TeacherSubject


def parse_classes(text):
    """'KG, 1-6, 8' -> (['KG','1',...,'6','8'], None). Returns (classes, error)."""
    out = []
    for tok in (text or "").replace("،", ",").replace(";", ",").split(","):
        tok = tok.strip().upper()
        if not tok:
            continue
        parts = [p.strip() for p in tok.replace("–", "-").split("-")]
        if len(parts) == 1 and parts[0] in CLASS_ORDER:
            out.append(parts[0])
        elif len(parts) == 2 and parts[0] in CLASS_ORDER and parts[1] in CLASS_ORDER:
            a, b = CLASS_ORDER.index(parts[0]), CLASS_ORDER.index(parts[1])
            if a > b:
                return [], f"'{tok}' ঠিক নয় (ছোট শ্রেণি আগে লিখুন)।"
            out.extend(CLASS_ORDER[a:b + 1])
        else:
            return [], f"'{tok}' বোঝা যায়নি। যেমন লিখুন: KG, 1-6, 8"
    return sorted(set(out), key=CLASS_ORDER.index), None


def teacher_subject_ids(session, user_id):
    return set(session.execute(select(TeacherSubject.subject_id).where(TeacherSubject.user_id == user_id)).scalars())


def allowed_subject_ids(session, user):
    """None = no restriction (every role except teacher); otherwise the set of subject ids."""
    return teacher_subject_ids(session, user.id) if user.role == "teacher" else None


def operator_classes(session, user_id):
    return set(session.execute(select(OperatorClass.class_name).where(OperatorClass.user_id == user_id)).scalars())


def can_access_class(session, user, class_name):
    """Operators only work on their assigned classes; admins/head teacher see all."""
    if user.role == "operator":
        return class_name in operator_classes(session, user.id)
    return user.role in ("super_admin", "admin", "head_teacher")


def set_teacher_subjects(session, user_id, subject_ids):
    valid = set(session.execute(select(Subject.id).where(Subject.id.in_(list(subject_ids) or [0]))).scalars())
    session.execute(delete(TeacherSubject).where(TeacherSubject.user_id == user_id))
    for sid in sorted(valid):
        session.add(TeacherSubject(user_id=user_id, subject_id=sid))
    return len(valid)


def set_operator_classes(session, user_id, classes):
    session.execute(delete(OperatorClass).where(OperatorClass.user_id == user_id))
    for c in classes:
        session.add(OperatorClass(user_id=user_id, class_name=c))
    return len(classes)
