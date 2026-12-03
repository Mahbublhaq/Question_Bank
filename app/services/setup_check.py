"""A short 'what is still missing' list for the admin, so nothing looks broken for no reason."""
from sqlalchemy import func, select

from app.models import Exam, OperatorClass, Question, Subject, TeacherSubject, User


def _n(session, stmt):
    return session.execute(stmt).scalar() or 0


def setup_checklist(session):
    subjects = _n(session, select(func.count()).select_from(Subject))
    teachers = _n(session, select(func.count()).select_from(User).where(User.role == "teacher", User.is_active.is_(True)))
    t_with = _n(session, select(func.count(func.distinct(TeacherSubject.user_id))))
    ops = _n(session, select(func.count()).select_from(User).where(User.role == "operator", User.is_active.is_(True)))
    o_with = _n(session, select(func.count(func.distinct(OperatorClass.user_id))))
    exams = _n(session, select(func.count()).select_from(Exam))
    return [
        {"done": subjects > 0, "text": "Curriculum: বিষয় যোগ করা (Import বা হাতে)" + ("" if subjects else " — এখনো কোনো বিষয় নেই"),
         "endpoint": "curriculum.index"},
        {"done": teachers > 0, "text": "শিক্ষকদের অ্যাকাউন্ট বানানো" + ("" if teachers else " — এখনো কোনো শিক্ষক নেই"),
         "endpoint": "admin.users"},
        {"done": teachers > 0 and t_with >= teachers,
         "text": f"প্রতিটি শিক্ষককে বিষয় দেওয়া ({min(t_with, teachers)}/{teachers}) — বিষয় না পেলে শিক্ষক পরীক্ষা বা প্রশ্নপত্র দেখতে পান না",
         "endpoint": "admin.users"},
        {"done": ops > 0 and o_with >= ops,
         "text": f"কম্পিউটার অপারেটর বানিয়ে শ্রেণি দেওয়া ({min(o_with, ops)}/{ops}) — শ্রেণি না পেলে প্রশ্নপত্র পাঠানো যায় না",
         "endpoint": "admin.users"},
        {"done": exams > 0, "text": "পরীক্ষা তৈরি করা (পরীক্ষা → + নতুন পরীক্ষা)" + ("" if exams else " — এখনো কোনো পরীক্ষা নেই"),
         "endpoint": "exams.index"},
    ]
