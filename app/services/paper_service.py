"""Question paper logic: snapshots, sections, numbering, marks."""
import json

from sqlalchemy import select

from app.models import (EDITABLE_PAPER, SECTION_ORDER, SECTION_TITLES, OperatorClass, Paper, PaperItem, PaperNote,
                        Submission, User)

_BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
LETTERS = list("কখগঘঙচছজঝঞটঠডঢণতথদধন")
OPT_LABEL = {"A": "ক", "B": "খ", "C": "গ", "D": "ঘ"}


def bn(value):
    """12.5 -> '১২.৫'"""
    if isinstance(value, float):
        value = f"{value:g}"
    return str(value).translate(_BN)


def label_for(qtype, index):
    """MCQ and creative questions are numbered ১) ২) ...; the others use ক) খ) গ) ... (as in the sketch)."""
    if qtype in ("mcq", "creative") or index >= len(LETTERS):
        return f"{bn(index + 1)})"
    return f"{LETTERS[index]})"


def build_sections(items):
    """Groups items by type in the fixed order and adds numbers and the marks formula."""
    out, no = [], 0
    for key in SECTION_ORDER:
        rows = sorted((i for i in items if i.qtype == key), key=lambda i: (i.position, i.id))
        if not rows:
            continue
        no += 1
        marks = [r.marks for r in rows]
        total = sum(marks)
        formula = f"{bn(len(rows))}×{bn(marks[0])}={bn(total)}" if len(set(marks)) == 1 else f"মোট = {bn(total)}"
        out.append({"key": key, "title": SECTION_TITLES[key], "no": f"{bn(no)}।", "total": total, "formula": formula,
                    "rows": [{"item": r, "label": label_for(key, n), "json": item_json(r),
                              "options": [{"label": OPT_LABEL.get(o["label"], o["label"]), "text": o["text"]} for o in r.option_list]}
                             for n, r in enumerate(rows)]})
    return out


def paper_total(items):
    return sum(i.marks for i in items)


def item_json(item):
    """What the editor needs on the client."""
    opts = {o["label"]: o["text"] for o in item.option_list}
    return {"id": item.id, "qid": item.source_question_id, "qtype": item.qtype, "content": item.content, "stimulus": item.stimulus,
            "answer": item.answer, "marks": item.marks, "options": {k: opts.get(k, "") for k in "ABCD"}}


def _next_position(paper):
    return max((i.position for i in paper.items), default=0) + 1


def add_from_question(paper, q):
    """Independent copy of a bank question. Returns (item, error)."""
    if q.is_deleted:
        return None, "প্রশ্নটি মুছে ফেলা হয়েছে।"
    if any(i.source_question_id == q.id for i in paper.items):
        return None, "প্রশ্নটি আগেই পেজে আছে।"
    if q.qtype not in SECTION_ORDER:
        return None, "এই ধরনের প্রশ্ন পেজে বসানো যায় না।"
    item = PaperItem(paper_id=paper.id, position=_next_position(paper), qtype=q.qtype, source_question_id=q.id,
                     source_teacher_id=q.teacher_id, source_teacher_name=q.teacher_name, source_teacher_code=q.teacher_code,
                     content=q.content, answer=q.answer, marks=q.marks,
                     options=json.dumps([{"label": o.label, "text": o.text, "is_correct": o.is_correct} for o in q.options],
                                        ensure_ascii=False))
    paper.items.append(item)
    return item, None


def add_from_submission(paper, sub):
    """Uses the frozen copy taken when the teacher submitted."""
    if any(i.source_submission_id == sub.id or i.source_question_id == sub.question_id for i in paper.items):
        return None
    snap = json.loads(sub.snapshot) if sub.snapshot else None
    if not snap:
        item, _ = add_from_question(paper, sub.question)
        if item:
            item.source_submission_id = sub.id
        return item
    item = PaperItem(paper_id=paper.id, position=_next_position(paper), qtype=snap["qtype"],
                     source_question_id=sub.question_id, source_submission_id=sub.id, source_teacher_id=sub.teacher_id,
                     source_teacher_name=sub.teacher_name, source_teacher_code=sub.teacher_code,
                     content=snap["content"], answer=snap.get("answer", ""), marks=snap["marks"],
                     options=json.dumps(snap.get("options", []), ensure_ascii=False))
    paper.items.append(item)
    return item


def add_selected(session, paper):
    """Adds every submission the operator selected for this exam + subject. Returns how many were added."""
    from app.models import Question
    subs = session.execute(select(Submission).join(Question, Submission.question_id == Question.id).where(
        Submission.exam_id == paper.exam_id, Submission.status == "selected",
        Question.subject_id == paper.subject_id).order_by(Submission.id)).scalars().all()
    return sum(1 for s in subs if add_from_submission(paper, s))


def get_or_create(session, exam, subject, user, final, school_name):
    owner = None if final else user.id
    paper = session.execute(select(Paper).where(
        Paper.exam_id == exam.id, Paper.subject_id == subject.id, Paper.is_final.is_(final),
        Paper.owner_id.is_(None) if final else Paper.owner_id == owner).order_by(Paper.version.desc())).scalars().first()
    created = False
    if not paper:
        paper = Paper(exam_id=exam.id, subject_id=subject.id, owner_id=owner, is_final=final, school_name=school_name,
                      title=exam.name, created_by_id=user.id, created_by_name=user.full_name)
        session.add(paper)
        session.flush()
        created = True
        if final:
            add_selected(session, paper)
    return paper, created


def clean_marks(value):
    try:
        marks = float(value)
    except (TypeError, ValueError):
        return None
    return marks if 0 <= marks <= 1000 else None


# ------------------------------------------------------------------ sending to the operator
def class_operators(session, class_name):
    """Active computer operators the admin gave this class to."""
    return session.execute(select(User).join(OperatorClass, OperatorClass.user_id == User.id).where(
        OperatorClass.class_name == class_name, User.role == "operator", User.is_active.is_(True))
        .order_by(User.full_name)).scalars().all()


def send_to_operator(session, paper, user):
    """Teacher -> operator. Returns an error message or None."""
    if paper.is_final or paper.owner_id != user.id:
        return "শুধু নিজের খসড়া প্রশ্নপত্র পাঠানো যায়।"
    if paper.status not in EDITABLE_PAPER:
        return "এই প্রশ্নপত্র আগেই পাঠানো হয়েছে।"
    if not paper.items:
        return "ফাঁকা প্রশ্নপত্র পাঠানো যায় না। আগে কিছু প্রশ্ন যোগ করুন।"
    operators = class_operators(session, paper.exam.class_name)
    if not operators:
        return f"শ্রেণি {paper.exam.class_name}-এর জন্য কোনো কম্পিউটার অপারেটর ঠিক করা নেই। Admin-কে জানান।"
    paper.status = "sent"
    session.add(PaperNote(paper_id=paper.id, author_id=user.id, author_name=user.full_name, kind="sent",
                          body=", ".join(o.full_name for o in operators)))
    return None


def return_to_teacher(session, paper, user, comment):
    paper.status = "returned"
    session.add(PaperNote(paper_id=paper.id, author_id=user.id, author_name=user.full_name, kind="return", body=comment))


def _copy(final, src):
    """Independent copy of a paper item into another paper (skips what is already there)."""
    for i in final.items:
        if (src.source_question_id and i.source_question_id == src.source_question_id) or \
                (not src.source_question_id and i.qtype == src.qtype and i.content == src.content):
            return None
    item = PaperItem(paper_id=final.id, position=_next_position(final), qtype=src.qtype,
                     source_question_id=src.source_question_id, source_submission_id=src.source_submission_id,
                     source_teacher_id=src.source_teacher_id,
                     source_teacher_name=src.source_teacher_name, source_teacher_code=src.source_teacher_code,
                     content=src.content, stimulus=src.stimulus, options=src.options, answer=src.answer,
                     marks=src.marks, is_custom=src.is_custom)
    final.items.append(item)
    return item


def copy_item(final, src):
    return _copy(final, src)


def import_paper(session, final, teacher_paper, user):
    """Copies every question of a teacher's paper into the final paper. Returns how many were new."""
    n = sum(1 for src in teacher_paper.items if _copy(final, src))
    teacher_paper.status = "used"
    session.add(PaperNote(paper_id=teacher_paper.id, author_id=user.id, author_name=user.full_name, kind="used",
                          body=f"{n}টি নতুন প্রশ্ন চূড়ান্ত প্রশ্নপত্রে নেওয়া হয়েছে"))
    return n
