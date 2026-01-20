# feedback/admin.py
import csv
from django.contrib import admin, messages
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.urls import path, reverse

from .models import (
    FeedbackForm,
    FeedbackFormPerson,
    FeedbackQuestion,
    FeedbackSubmission,
    FeedbackAnswer,
)

# ====== CSV GROUPED CONFIG (same style as exporters) ======
MAX_FACULTY = 10
MAX_MENTOR = 2
MAX_COORDINATOR = 1
# =========================================================


def _s(v):
    return "" if v is None else str(v)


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


def _build_grouped_headers_for_form(form_obj):
    """
    Build ONLY headers (for per-form grouped download).
    This depends on the questions available in that form.
    """
    base_headers = [
        "Form Slug", "Course", "Batch",
        "Submitted At",
        "Student Name", "Student Phone", "Student Email",
    ]

    grouped_headers = []

    def role_headers(role, max_people):
        role_title = role.title()
        headers = []
        for i in range(1, max_people + 1):
            headers += [
                f"{role_title}{i} Name",
                f"{role_title}{i} Rating",
                f"{role_title}{i} Feedback",
            ]
        return headers

    grouped_headers += role_headers("FACULTY", MAX_FACULTY)
    grouped_headers += role_headers("MENTOR", MAX_MENTOR)
    grouped_headers += role_headers("COORDINATOR", MAX_COORDINATOR)

    # Extra questions
    extra_qs = list(form_obj.questions.filter(target_role="NONE").order_by("order", "id"))
    extra_headers = [q.text for q in extra_qs]

    return base_headers + grouped_headers + extra_headers


def _build_grouped_row_for_form(form_obj, submission):
    """
    One row per submission in grouped format.
    """
    base_row = [
        form_obj.slug,
        form_obj.course_name,
        form_obj.batch,
        _format_dt(submission.submitted_at),
        submission.student_name,
        submission.student_phone,
        submission.student_email,
    ]

    answers = list(submission.answers.select_related("question", "person").all())
    ans_map = {(a.question_id, a.person_id): a for a in answers}

    def role_values(role, max_people):
        people = list(
            form_obj.people.filter(role=role, is_active=True).order_by("order", "id")
        )[:max_people]

        questions = list(form_obj.questions.filter(target_role=role).order_by("order", "id"))
        rating_q = next((q for q in questions if q.qtype == "RATING"), None)
        text_q = next((q for q in questions if q.qtype == "TEXT"), None)

        values = []

        for slot in range(1, max_people + 1):
            if slot <= len(people):
                p = people[slot - 1]
                rating_val = ""
                feedback_val = ""

                if rating_q:
                    rating_val = _answer_to_text(ans_map.get((rating_q.id, p.id)), "RATING")
                if text_q:
                    feedback_val = _answer_to_text(ans_map.get((text_q.id, p.id)), "TEXT")

                values += [_s(p.name), rating_val, feedback_val]
            else:
                values += ["", "", ""]

        return values

    grouped_values = []
    grouped_values += role_values("FACULTY", MAX_FACULTY)
    grouped_values += role_values("MENTOR", MAX_MENTOR)
    grouped_values += role_values("COORDINATOR", MAX_COORDINATOR)

    # Extra questions values
    extra_qs = list(form_obj.questions.filter(target_role="NONE").order_by("order", "id"))
    extra_values = []
    for q in extra_qs:
        a = ans_map.get((q.id, None))
        extra_values.append(_answer_to_text(a, q.qtype))

    return base_row + grouped_values + extra_values


# -------------------------
# FeedbackForm admin
# -------------------------
class FeedbackFormPersonInline(admin.TabularInline):
    model = FeedbackFormPerson
    extra = 1
    fields = ("name", "role", "is_active", "order")
    ordering = ("role", "order", "id")


class FeedbackQuestionInline(admin.TabularInline):
    model = FeedbackQuestion
    extra = 1
    fields = ("order", "text", "qtype", "required", "options_text", "target_role")
    ordering = ("order", "id")


@admin.register(FeedbackForm)
class FeedbackFormAdmin(admin.ModelAdmin):
    list_display = ("slug", "course_name", "batch", "is_active", "created_at")
    search_fields = ("slug", "course_name", "batch")
    prepopulated_fields = {"slug": ("course_name", "batch")}
    inlines = [FeedbackFormPersonInline, FeedbackQuestionInline]


# ----------------------------------------
# Submission report-style admin (CUSTOM UI)
# ----------------------------------------
@admin.register(FeedbackSubmission)
class FeedbackSubmissionAdmin(admin.ModelAdmin):
    """
    Admin -> FeedbackSubmission shows list of FORMS.
    Clicking a form shows submissions + answers.
    Also supports GROUPED CSV export + delete.
    """

    change_list_template = "admin/feedback/submission_forms_list.html"

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "form/<int:form_id>/",
                self.admin_site.admin_view(self.form_responses_view),
                name="feedback_form_responses_from_submissions",
            ),
            path(
                "form/<int:form_id>/csv/",
                self.admin_site.admin_view(self.form_responses_csv),
                name="feedback_form_responses_csv",
            ),
            path(
                "csv/all/",
                self.admin_site.admin_view(self.all_forms_csv),
                name="feedback_all_forms_csv",
            ),
            path(
                "form/<int:form_id>/delete/<int:submission_id>/",
                self.admin_site.admin_view(self.delete_single_submission),
                name="feedback_delete_single_submission",
            ),
            path(
                "form/<int:form_id>/delete-selected/",
                self.admin_site.admin_view(self.delete_selected_submissions),
                name="feedback_delete_selected_submissions",
            ),
            path(
                "form/<int:form_id>/delete-all/",
                self.admin_site.admin_view(self.delete_all_submissions_for_form),
                name="feedback_delete_all_submissions_for_form",
            ),
            path(
                "delete-all/",
                self.admin_site.admin_view(self.delete_all_submissions_all_forms),
                name="feedback_delete_all_submissions_all_forms",
            ),
        ]
        return custom_urls + urls

    # 1) Forms list page
    def changelist_view(self, request, extra_context=None):
        forms = FeedbackForm.objects.all().order_by("-created_at")

        data = []
        for f in forms:
            view_url = reverse("admin:feedback_form_responses_from_submissions", args=[f.id])
            csv_url = reverse("admin:feedback_form_responses_csv", args=[f.id])
            delete_all_url = reverse("admin:feedback_delete_all_submissions_for_form", args=[f.id])
            count = FeedbackSubmission.objects.filter(form=f).count()

            data.append({
                "form": f,
                "count": count,
                "view_url": view_url,
                "csv_url": csv_url,
                "delete_all_url": delete_all_url,
            })

        context = {
            **self.admin_site.each_context(request),
            **(extra_context or {}),
            "title": "Feedback Submissions (Select Form)",
            "forms_data": data,
            "all_csv_url": reverse("admin:feedback_all_forms_csv"),
            "delete_all_global_url": reverse("admin:feedback_delete_all_submissions_all_forms"),
        }
        return TemplateResponse(request, self.change_list_template, context)

    # 2) Form responses page (UI)
    def form_responses_view(self, request, form_id):
        form_obj = get_object_or_404(FeedbackForm, id=form_id)

        submissions = (
            FeedbackSubmission.objects.filter(form=form_obj)
            .prefetch_related("answers__question", "answers__person")
            .order_by("-submitted_at")
        )

        report = []
        for sub in submissions:
            rows = []
            for ans in sub.answers.all():
                if ans.person:
                    item = f"{ans.person.name} ({ans.person.role}) - {ans.question.text}"
                else:
                    item = ans.question.text

                rating = ans.rating_value if ans.rating_value is not None else ""

                remarks = ""
                if ans.text_value:
                    remarks = ans.text_value
                elif ans.single_choice_value:
                    remarks = ans.single_choice_value
                elif ans.multi_choice_value:
                    remarks = ", ".join(ans.multi_choice_value)
                elif ans.yesno_value is not None:
                    remarks = "Yes" if ans.yesno_value else "No"

                rows.append({"item": item, "rating": rating, "remarks": remarks})

            delete_url = reverse("admin:feedback_delete_single_submission", args=[form_obj.id, sub.id])

            report.append({
                "submission": sub,
                "rows": rows,
                "delete_url": delete_url,
            })

        context = dict(
            self.admin_site.each_context(request),
            title=f"Responses - {form_obj.slug}",
            form_obj=form_obj,
            report=report,
            back_url=reverse("admin:feedback_feedbacksubmission_changelist"),
            csv_url=reverse("admin:feedback_form_responses_csv", args=[form_obj.id]),
            delete_selected_url=reverse("admin:feedback_delete_selected_submissions", args=[form_obj.id]),
            delete_all_url=reverse("admin:feedback_delete_all_submissions_for_form", args=[form_obj.id]),
        )
        return TemplateResponse(request, "admin/feedback/form_responses.html", context)

    # ✅ CSV: One form (GROUPED FORMAT)
    def form_responses_csv(self, request, form_id):
        form_obj = get_object_or_404(FeedbackForm, id=form_id)

        submissions = (
            FeedbackSubmission.objects.filter(form=form_obj)
            .prefetch_related("answers__question", "answers__person")
            .order_by("submitted_at")
        )

        response = HttpResponse(content_type="text/csv")
        filename = f"{form_obj.slug}_responses_GROUPED.csv"
        response["Content-Disposition"] = f'attachment; filename="{filename}"'

        writer = csv.writer(response)

        headers = _build_grouped_headers_for_form(form_obj)
        writer.writerow(headers)

        for sub in submissions:
            row = _build_grouped_row_for_form(form_obj, sub)
            writer.writerow(row)

        return response

    # ✅ CSV: All forms (GROUPED FORMAT PER ROW)
    def all_forms_csv(self, request):
        """
        Download ALL submissions across ALL forms.
        Because different forms can have different extra questions,
        we create a UNION header set:
          - base fields
          - fixed role slot columns
          - extra question columns unioned across all forms
        Missing columns for a submission -> blank
        """
        all_forms = list(FeedbackForm.objects.all().order_by("slug"))
        all_extra_questions = []
        # Keep order stable: form slug order then question order
        for f in all_forms:
            qs = list(f.questions.filter(target_role="NONE").order_by("order", "id"))
            for q in qs:
                if q.text not in all_extra_questions:
                    all_extra_questions.append(q.text)

        base_headers = [
            "Form Slug", "Course", "Batch",
            "Submitted At",
            "Student Name", "Student Phone", "Student Email",
        ]

        def role_headers(role, max_people):
            role_title = role.title()
            headers = []
            for i in range(1, max_people + 1):
                headers += [
                    f"{role_title}{i} Name",
                    f"{role_title}{i} Rating",
                    f"{role_title}{i} Feedback",
                ]
            return headers

        grouped_headers = []
        grouped_headers += role_headers("FACULTY", MAX_FACULTY)
        grouped_headers += role_headers("MENTOR", MAX_MENTOR)
        grouped_headers += role_headers("COORDINATOR", MAX_COORDINATOR)

        headers = base_headers + grouped_headers + all_extra_questions

        submissions = (
            FeedbackSubmission.objects.all()
            .select_related("form")
            .prefetch_related("answers__question", "answers__person")
            .order_by("form__slug", "submitted_at")
        )

        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="ALL_FORMS_feedback_responses_GROUPED.csv"'
        writer = csv.writer(response)
        writer.writerow(headers)

        for sub in submissions:
            f = sub.form

            # build per-form row in grouped style
            row = _build_grouped_row_for_form(f, sub)

            # Now row currently has:
            # base + fixed grouped + that form's extra columns ONLY
            # We must align it to the UNION headers across all forms.

            # Split the row into parts:
            base_len = len(base_headers)
            grouped_len = len(grouped_headers)
            base_part = row[:base_len]
            grouped_part = row[base_len:base_len + grouped_len]
            extra_part = row[base_len + grouped_len:]

            # Map current form's extra question headers to values
            current_extra_qs = list(f.questions.filter(target_role="NONE").order_by("order", "id"))
            current_extra_headers = [q.text for q in current_extra_qs]

            current_extra_map = {}
            for i, h in enumerate(current_extra_headers):
                current_extra_map[h] = extra_part[i] if i < len(extra_part) else ""

            # Fill union extra columns
            union_extra_values = [current_extra_map.get(h, "") for h in all_extra_questions]

            full_row = base_part + grouped_part + union_extra_values
            writer.writerow(full_row)

        return response

    # DELETE: single submission
    def delete_single_submission(self, request, form_id, submission_id):
        form_obj = get_object_or_404(FeedbackForm, id=form_id)
        sub = get_object_or_404(FeedbackSubmission, id=submission_id, form=form_obj)

        if request.method == "POST":
            sub.delete()
            messages.success(request, "Response deleted successfully.")
        else:
            messages.error(request, "Invalid request method for delete.")

        return HttpResponseRedirect(reverse("admin:feedback_form_responses_from_submissions", args=[form_obj.id]))

    # DELETE: selected submissions
    def delete_selected_submissions(self, request, form_id):
        form_obj = get_object_or_404(FeedbackForm, id=form_id)

        if request.method == "POST":
            ids = request.POST.getlist("submission_ids")
            qs = FeedbackSubmission.objects.filter(form=form_obj, id__in=ids)
            count = qs.count()
            qs.delete()
            messages.success(request, f"Deleted {count} selected response(s).")
        else:
            messages.error(request, "Invalid request method for bulk delete.")

        return HttpResponseRedirect(reverse("admin:feedback_form_responses_from_submissions", args=[form_obj.id]))

    # DELETE: all submissions for one form
    def delete_all_submissions_for_form(self, request, form_id):
        form_obj = get_object_or_404(FeedbackForm, id=form_id)

        if request.method == "POST":
            qs = FeedbackSubmission.objects.filter(form=form_obj)
            count = qs.count()
            qs.delete()
            messages.success(request, f"Deleted ALL {count} response(s) for form: {form_obj.slug}.")
        else:
            messages.error(request, "Invalid request method for delete all.")

        return HttpResponseRedirect(reverse("admin:feedback_feedbacksubmission_changelist"))

    # DELETE: all submissions for all forms
    def delete_all_submissions_all_forms(self, request):
        if request.method == "POST":
            count = FeedbackSubmission.objects.count()
            FeedbackSubmission.objects.all().delete()
            messages.success(request, f"Deleted ALL responses across ALL forms ({count}).")
        else:
            messages.error(request, "Invalid request method for delete all.")

        return HttpResponseRedirect(reverse("admin:feedback_feedbacksubmission_changelist"))


@admin.register(FeedbackAnswer)
class FeedbackAnswerAdmin(admin.ModelAdmin):
    list_display = ("submission", "question", "person", "rating_value")
    list_filter = ("question__form__slug",)
    search_fields = ("submission__student_name", "question__text", "person__name")
