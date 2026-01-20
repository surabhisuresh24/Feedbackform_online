# feedback/views.py
from django import forms
from django.shortcuts import get_object_or_404, render, redirect
from django.db import transaction
from django.core.paginator import Paginator

from .exporters import export_submission
from .models import (
    FeedbackForm,
    FeedbackSubmission,
    FeedbackAnswer,
    FeedbackQuestion,
    FeedbackFormPerson,
)
from .forms import StudentIdentityForm, build_role_page_form, build_extra_questions_form


def home_view(request):
    return render(request, "feedback/home.html")


def _session_key(slug: str) -> str:
    return f"feedback_wizard_{slug}"


def _get_wizard_data(request, slug):
    return request.session.get(_session_key(slug), {"identity": {}, "answers": {}})


def _set_wizard_data(request, slug, data):
    request.session[_session_key(slug)] = data
    request.session.modified = True


def start_view(request, slug):
    """
    Step-0: identity (mandatory)
    """
    form_obj = get_object_or_404(FeedbackForm, slug=slug, is_active=True)
    data = _get_wizard_data(request, slug)

    if request.method == "POST":
        form = StudentIdentityForm(request.POST)
        if form.is_valid():
            data["identity"] = form.cleaned_data
            _set_wizard_data(request, slug, data)
            return redirect("feedback_faculty", slug=slug)
    else:
        form = StudentIdentityForm(initial=data.get("identity", {}))

    return render(request, "feedback/step_start.html", {"form_obj": form_obj, "form": form})


def faculty_view(request, slug):
    """
    Step-1: Faculty (max 10 per page)
    """
    form_obj = get_object_or_404(FeedbackForm, slug=slug, is_active=True)
    data = _get_wizard_data(request, slug)

    if not data.get("identity"):
        return redirect("feedback_start", slug=slug)

    faculty = list(form_obj.people.filter(role="FACULTY", is_active=True).order_by("order", "id"))
    paginator = Paginator(faculty, 10)
    page_obj = paginator.get_page(request.GET.get("page") or 1)

    faculty_questions = list(form_obj.questions.filter(target_role="FACULTY").order_by("order", "id"))
    FacultyFormClass = build_role_page_form(faculty_questions, page_obj.object_list)

    if request.method == "POST":
        form = FacultyFormClass(request.POST)
        if form.is_valid():
            for k, v in form.cleaned_data.items():
                data["answers"][k] = v
            _set_wizard_data(request, slug, data)

            if page_obj.has_next():
                return redirect(f"{request.path}?page={page_obj.next_page_number()}")
            return redirect("feedback_staff", slug=slug)
    else:
        initial = {k: data["answers"].get(k) for k in FacultyFormClass.base_fields.keys()}
        form = FacultyFormClass(initial=initial)

    rating_q = next((q for q in faculty_questions if q.qtype == "RATING"), None)
    text_q = next((q for q in faculty_questions if q.qtype == "TEXT"), None)

    rows = []
    for person in page_obj.object_list:
        rows.append(
            {
                "person": person,
                "rating_field": form[f"q_{rating_q.id}_p_{person.id}"] if rating_q else None,
                "text_field": form[f"q_{text_q.id}_p_{person.id}"] if text_q else None,
            }
        )

    return render(
        request,
        "feedback/step_faculty.html",
        {
            "form_obj": form_obj,
            "form": form,
            "page_obj": page_obj,
            "rows": rows,
        },
    )


def staff_view(request, slug):
    """
    Step-2: Mentor + Coordinator in one page
    """
    form_obj = get_object_or_404(FeedbackForm, slug=slug, is_active=True)
    data = _get_wizard_data(request, slug)

    if not data.get("identity"):
        return redirect("feedback_start", slug=slug)

    mentors = list(form_obj.people.filter(role="MENTOR", is_active=True).order_by("order", "id"))
    coordinators = list(form_obj.people.filter(role="COORDINATOR", is_active=True).order_by("order", "id"))

    mentor_questions = list(form_obj.questions.filter(target_role="MENTOR").order_by("order", "id"))
    coordinator_questions = list(form_obj.questions.filter(target_role="COORDINATOR").order_by("order", "id"))

    MentorFormClass = build_role_page_form(mentor_questions, mentors)
    CoordFormClass = build_role_page_form(coordinator_questions, coordinators)

    combined_fields = {}
    combined_fields.update(MentorFormClass.base_fields)
    combined_fields.update(CoordFormClass.base_fields)
    StaffFormClass = type("StaffForm", (forms.Form,), combined_fields)

    if request.method == "POST":
        form = StaffFormClass(request.POST)
        if form.is_valid():
            for k, v in form.cleaned_data.items():
                data["answers"][k] = v
            _set_wizard_data(request, slug, data)
            return redirect("feedback_extra", slug=slug)
    else:
        initial = {k: data["answers"].get(k) for k in StaffFormClass.base_fields.keys()}
        form = StaffFormClass(initial=initial)

    mentor_rating_q = next((q for q in mentor_questions if q.qtype == "RATING"), None)
    mentor_text_q = next((q for q in mentor_questions if q.qtype == "TEXT"), None)

    mentor_rows = []
    for p in mentors:
        mentor_rows.append(
            {
                "person": p,
                "rating_field": form[f"q_{mentor_rating_q.id}_p_{p.id}"] if mentor_rating_q else None,
                "text_field": form[f"q_{mentor_text_q.id}_p_{p.id}"] if mentor_text_q else None,
            }
        )

    coord_rating_q = next((q for q in coordinator_questions if q.qtype == "RATING"), None)
    coord_text_q = next((q for q in coordinator_questions if q.qtype == "TEXT"), None)

    coordinator_rows = []
    for p in coordinators:
        coordinator_rows.append(
            {
                "person": p,
                "rating_field": form[f"q_{coord_rating_q.id}_p_{p.id}"] if coord_rating_q else None,
                "text_field": form[f"q_{coord_text_q.id}_p_{p.id}"] if coord_text_q else None,
            }
        )

    return render(
        request,
        "feedback/step_staff.html",
        {
            "form_obj": form_obj,
            "form": form,
            "mentor_rows": mentor_rows,
            "coordinator_rows": coordinator_rows,
        },
    )


def extra_view(request, slug):
    """
    Step-3: Extra questions (ONLY questions added from backend with target_role="NONE")
    If no extra questions exist, it will auto-submit and go to thanks.
    """
    form_obj = get_object_or_404(FeedbackForm, slug=slug, is_active=True)
    data = _get_wizard_data(request, slug)

    if not data.get("identity"):
        return redirect("feedback_start", slug=slug)

    extra_questions = list(form_obj.questions.filter(target_role="NONE").order_by("order", "id"))

    # ✅ If no extra questions, finalize directly (no blank page)
    if not extra_questions:
        _final_save_submission(request, form_obj, data)
        request.session.pop(_session_key(slug), None)
        return redirect("feedback_thanks", slug=slug)

    ExtraFormClass = build_extra_questions_form(extra_questions)

    if request.method == "POST":
        form = ExtraFormClass(request.POST)
        if form.is_valid():
            for k, v in form.cleaned_data.items():
                data["answers"][k] = v
            _set_wizard_data(request, slug, data)

            _final_save_submission(request, form_obj, data)
            request.session.pop(_session_key(slug), None)
            return redirect("feedback_thanks", slug=slug)
    else:
        initial = {k: data["answers"].get(k) for k in ExtraFormClass.base_fields.keys()}
        form = ExtraFormClass(initial=initial)

    return render(request, "feedback/step_extra.html", {"form_obj": form_obj, "form": form})


def thanks_view(request, slug):
    form_obj = get_object_or_404(FeedbackForm, slug=slug)
    return render(request, "feedback/thanks.html", {"form_obj": form_obj})


@transaction.atomic
def _final_save_submission(request, form_obj, data: dict):
    """
    ✅ Safe save:
    - does NOT crash if a question was deleted/changed after wizard started
    - ensures question belongs to THIS form
    """
    identity = data.get("identity", {})
    answers = data.get("answers", {})

    submission = FeedbackSubmission.objects.create(
        form=form_obj,
        student_name=identity.get("student_name", ""),
        student_phone=identity.get("student_phone", ""),
        student_email=identity.get("student_email", ""),
        ip_address=_get_client_ip(request),
    )

    for key, value in answers.items():
        if not key.startswith("q_"):
            continue

        parts = key.split("_")
        if len(parts) < 2:
            continue

        try:
            question_id = int(parts[1])
        except Exception:
            continue

        person = None
        if "_p_" in key:
            try:
                person_id = int(parts[-1])
            except Exception:
                person_id = None

            if person_id:
                person = FeedbackFormPerson.objects.filter(id=person_id, form=form_obj).first()

        # ✅ prevent DoesNotExist + prevent cross-form mismatch
        q = FeedbackQuestion.objects.filter(id=question_id, form=form_obj).first()
        if not q:
            continue

        ans = FeedbackAnswer(submission=submission, question=q, person=person)

        try:
            if q.qtype == "RATING":
                ans.rating_value = int(value) if value not in (None, "") else None
            elif q.qtype == "TEXT":
                ans.text_value = value or ""
            elif q.qtype == "YESNO":
                ans.yesno_value = (value == "yes")
            elif q.qtype in ("SINGLE_CHOICE", "DROPDOWN"):
                ans.single_choice_value = value or ""
            elif q.qtype == "MULTI_CHOICE":
                ans.multi_choice_value = list(value) if value else []
            else:
                ans.text_value = str(value) if value is not None else ""

            ans.save()
        except Exception:
            # never crash whole submission for one bad answer
            continue

    # ✅ export after saving
    export_submission(form_obj, submission)


def _get_client_ip(request):
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")
