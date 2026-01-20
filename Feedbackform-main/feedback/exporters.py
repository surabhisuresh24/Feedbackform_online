# feedback/exporters.py
import csv
import json
import urllib.request
import urllib.error
from pathlib import Path

from django.conf import settings

# ====== CONFIG: adjust limits here ======
MAX_FACULTY = 10
MAX_MENTOR = 2
MAX_COORDINATOR = 1
# =======================================


def _ensure_dir(file_path):
    p = Path(file_path)
    p.parent.mkdir(parents=True, exist_ok=True)


def _s(v):
    return "" if v is None else str(v)


def _get_attr(obj, names, default=""):
    for n in names:
        if hasattr(obj, n):
            val = getattr(obj, n)
            return default if val is None else val
    return default


def _format_dt(dt):
    if not dt:
        return ""
    try:
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return _s(dt)


def _answer_to_text(ans, qtype):
    if not ans:
        return ""

    if qtype == "RATING":
        return _s(ans.rating_value)

    if qtype == "TEXT":
        return _s(ans.text_value)

    if qtype == "YESNO":
        if ans.yesno_value is None:
            return ""
        return "Yes" if ans.yesno_value else "No"

    if qtype in ("SINGLE_CHOICE", "DROPDOWN"):
        return _s(ans.single_choice_value)

    if qtype == "MULTI_CHOICE":
        return ", ".join(ans.multi_choice_value or [])

    return _s(ans.text_value)


def _build_grouped_row(form_obj, submission):
    # ---- Base fields ----
    form_slug = _get_attr(form_obj, ["slug"], "")
    course = _get_attr(form_obj, ["course_name", "course", "course_title", "title"], "")
    batch = _get_attr(form_obj, ["batch", "batch_name"], "")
    submitted_at = _get_attr(submission, ["submitted_at", "created_at"], None)

    student_name = _get_attr(submission, ["student_name"], "")
    student_phone = _get_attr(submission, ["student_phone"], "")
    student_email = _get_attr(submission, ["student_email"], "")

    base_headers = [
        "Form Slug", "Course", "Batch",
        "Submitted At",
        "Student Name", "Student Phone", "Student Email",
    ]

    base_row = [
        _s(form_slug),
        _s(course),
        _s(batch),
        _format_dt(submitted_at),
        _s(student_name),
        _s(student_phone),
        _s(student_email),
    ]

    # ---- Answers (fast lookup) ----
    answers = list(submission.answers.select_related("question", "person").all())
    ans_map = {(a.question_id, a.person_id): a for a in answers}

    def _role_block(role: str, max_people: int):
        people = list(
            form_obj.people.filter(role=role, is_active=True).order_by("order", "id")
        )[:max_people]

        questions = list(form_obj.questions.filter(target_role=role).order_by("order", "id"))
        rating_q = next((q for q in questions if q.qtype == "RATING"), None)
        text_q = next((q for q in questions if q.qtype == "TEXT"), None)

        role_title = role.title()
        headers, values = [], []

        # Always output fixed slot columns
        for i in range(1, max_people + 1):
            headers += [f"{role_title}{i} Name", f"{role_title}{i} Rating", f"{role_title}{i} Feedback"]

            if i <= len(people):
                p = people[i - 1]
                rating_val = ""
                feedback_val = ""

                if rating_q:
                    a = ans_map.get((rating_q.id, p.id))
                    rating_val = _answer_to_text(a, "RATING")

                if text_q:
                    a = ans_map.get((text_q.id, p.id))
                    feedback_val = _answer_to_text(a, "TEXT")

                values += [_s(p.name), rating_val, feedback_val]
            else:
                values += ["", "", ""]

        return headers, values

    grouped_headers, grouped_values = [], []

    # Faculty slots
    h, v = _role_block("FACULTY", MAX_FACULTY)
    grouped_headers += h
    grouped_values += v

    # Mentor slots
    h, v = _role_block("MENTOR", MAX_MENTOR)
    grouped_headers += h
    grouped_values += v

    # Coordinator slots
    h, v = _role_block("COORDINATOR", MAX_COORDINATOR)
    grouped_headers += h
    grouped_values += v

    # ---- Extra questions as columns ----
    extra_qs = list(form_obj.questions.filter(target_role="NONE").order_by("order", "id"))
    extra_headers, extra_values = [], []

    for q in extra_qs:
        q_label = _get_attr(q, ["text", "label", "question_text"], f"Q{q.id}")
        extra_headers.append(_s(q_label))
        a = ans_map.get((q.id, None))
        extra_values.append(_answer_to_text(a, q.qtype))

    headers = base_headers + grouped_headers + extra_headers
    row = base_row + grouped_values + extra_values
    return headers, row


def _append_to_csv(headers, row):
    csv_path = getattr(settings, "EXPORT_CSV_PATH", None)
    if not csv_path:
        return

    csv_path = Path(csv_path)
    _ensure_dir(csv_path)

    file_exists = csv_path.exists()
    with csv_path.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if not file_exists:
            w.writerow(headers)
        w.writerow(row)


def _push_to_sheet(headers, row):
    if not getattr(settings, "PUSH_TO_GOOGLE_SHEET", False):
        return

    webhook = getattr(settings, "GOOGLE_SHEET_WEBHOOK_URL", "").strip()
    if not webhook:
        print("❌ GOOGLE_SHEET_WEBHOOK_URL missing")
        return

    sheet_id = getattr(settings, "GOOGLE_SHEET_ID", "").strip()
    if not sheet_id:
        print("❌ GOOGLE_SHEET_ID missing in settings.py")
        return

    payload = {
        "sheet_id": sheet_id,
        "sheet_name": getattr(settings, "GOOGLE_SHEET_TAB_NAME", "Sheet1"),
        "headers": headers,
        "row": row,
    }

    secret = getattr(settings, "GOOGLE_SHEET_WEBHOOK_SECRET", "").strip()
    if secret:
        payload["secret"] = secret

    data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        webhook,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read()
            # Debug (optional)
            # print("✅ Sheet push OK:", body)
    except urllib.error.HTTPError as e:
        try:
            body = e.read()
        except Exception:
            body = b""
        print("❌ Sheet push HTTPError:", e.code, body)
    except Exception as e:
        print("❌ Sheet push error:", e)


def export_submission(form_obj, submission):
    headers, row = _build_grouped_row(form_obj, submission)
    _append_to_csv(headers, row)
    _push_to_sheet(headers, row)
