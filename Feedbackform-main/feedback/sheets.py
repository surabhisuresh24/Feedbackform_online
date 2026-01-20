from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple, Dict, Optional

import requests
from django.conf import settings

from .models import FeedbackSubmission, FeedbackAnswer


@dataclass
class SheetPayload:
    headers: List[str]
    row: List[str]


def _safe_str(v) -> str:
    if v is None:
        return ""
    return str(v)


def _answer_to_text(ans: FeedbackAnswer) -> Tuple[str, str]:
    """
    Returns (rating, feedback_text) where rating is usually rating_value,
    feedback_text is text/choice/yesno.
    """
    rating = _safe_str(ans.rating_value) if ans.rating_value is not None else ""

    # remarks/answer
    if ans.text_value:
        remarks = ans.text_value
    elif ans.single_choice_value:
        remarks = ans.single_choice_value
    elif ans.multi_choice_value:
        remarks = ", ".join(ans.multi_choice_value)
    elif ans.yesno_value is not None:
        remarks = "Yes" if ans.yesno_value else "No"
    else:
        remarks = ""

    return rating, remarks


def build_grouped_payload(submission: FeedbackSubmission) -> SheetPayload:
    """
    ONE submission -> ONE row.
    Creates columns like:
    Faculty1 Name, Faculty1 Rating, Faculty1 Feedback, Faculty2 Name, ...
    Mentor1..., Coordinator1..., plus NONE(target_role) questions columns.
    """

    form_obj = submission.form

    base_headers = [
        "Form Slug",
        "Course",
        "Batch",
        "Submitted At",
        "Student Name",
        "Student Phone",
        "Student Email",
    ]
    base_row = [
        form_obj.slug,
        form_obj.course_name,
        form_obj.batch,
        submission.submitted_at.strftime("%Y-%m-%d %H:%M:%S"),
        submission.student_name,
        submission.student_phone,
        submission.student_email,
    ]

    # Prefetch done in caller ideally, but safe anyway
    answers = list(submission.answers.select_related("question", "person").all())

    # --- Build lookup: (person_id, question_id) -> answer ---
    ans_map: Dict[Tuple[Optional[int], int], FeedbackAnswer] = {}
    for a in answers:
        ans_map[(a.person_id, a.question_id)] = a

    # Helper: find first RATING question + first TEXT question for a role
    def role_qids(role: str) -> Tuple[Optional[int], Optional[int]]:
        qset = form_obj.questions.filter(target_role=role).order_by("order", "id")
        rating_q = next((q for q in qset if q.qtype == "RATING"), None)
        text_q = next((q for q in qset if q.qtype == "TEXT"), None)
        return (rating_q.id if rating_q else None, text_q.id if text_q else None)

    # Build role columns
    role_order = [("FACULTY", "Faculty"), ("MENTOR", "Mentor"), ("COORDINATOR", "Coordinator")]
    role_headers: List[str] = []
    role_values: List[str] = []

    for role_code, role_label in role_order:
        people = list(form_obj.people.filter(role=role_code, is_active=True).order_by("order", "id"))
        rating_qid, text_qid = role_qids(role_code)

        for idx, p in enumerate(people, start=1):
            role_headers += [
                f"{role_label}{idx} Name",
                f"{role_label}{idx} Rating",
                f"{role_label}{idx} Feedback",
            ]

            # name
            role_values.append(p.name)

            # rating
            rating_val = ""
            if rating_qid:
                ans = ans_map.get((p.id, rating_qid))
                if ans and ans.rating_value is not None:
                    rating_val = str(ans.rating_value)
            role_values.append(rating_val)

            # feedback
            fb_val = ""
            if text_qid:
                ans = ans_map.get((p.id, text_qid))
                if ans:
                    _, fb_val = _answer_to_text(ans)
            role_values.append(fb_val)

    # --- Extra questions (target_role = NONE) as columns ---
    extra_headers: List[str] = []
    extra_values: List[str] = []

    extra_questions = list(form_obj.questions.filter(target_role="NONE").order_by("order", "id"))
    for q in extra_questions:
        extra_headers.append(q.text)

        ans = ans_map.get((None, q.id))  # person_id None
        if not ans:
            extra_values.append("")
            continue

        if q.qtype == "RATING":
            extra_values.append(_safe_str(ans.rating_value))
        else:
            _, txt = _answer_to_text(ans)
            extra_values.append(txt)

    headers = base_headers + role_headers + extra_headers
    row = base_row + role_values + extra_values

    return SheetPayload(headers=headers, row=row)


def push_submission_to_google_sheet(submission: FeedbackSubmission) -> bool:
    """
    Push ONE submission row to Google sheet.
    """
    if not getattr(settings, "PUSH_TO_GOOGLE_SHEET", False):
        return False

    url = getattr(settings, "GOOGLE_SHEET_WEBHOOK_URL", "").strip()
    if not url:
        return False

    payload = build_grouped_payload(submission)

    try:
        r = requests.post(
            url,
            json={"headers": payload.headers, "row": payload.row},
            timeout=10,
        )
        return r.status_code in (200, 201)
    except Exception:
        return False
