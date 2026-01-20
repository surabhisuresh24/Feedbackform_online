# feedback/forms.py
from django import forms
from .models import FeedbackQuestion


class StudentIdentityForm(forms.Form):
    student_name = forms.CharField(max_length=120, required=True, label="Student Name")
    student_phone = forms.CharField(max_length=20, required=True, label="Phone Number")
    student_email = forms.EmailField(required=True, label="Email")


def _parse_options(q: FeedbackQuestion):
    lines = (q.options_text or "").splitlines()
    return [x.strip() for x in lines if x.strip()]


def field_for_question(q: FeedbackQuestion):
    if q.qtype == "RATING":
        return forms.ChoiceField(
            required=q.required,
            choices=[(i, str(i)) for i in range(1, 6)],
            widget=forms.RadioSelect,
            label=q.text,
        )

    if q.qtype == "TEXT":
        return forms.CharField(
            required=q.required,
            widget=forms.Textarea(attrs={"rows": 3}),
            label=q.text,
        )

    if q.qtype == "YESNO":
        return forms.ChoiceField(
            required=q.required,
            choices=[("yes", "Yes"), ("no", "No")],
            widget=forms.RadioSelect,
            label=q.text,
        )

    if q.qtype in ("SINGLE_CHOICE", "DROPDOWN"):
        opts = _parse_options(q)
        choices = [(o, o) for o in opts]
        widget = forms.RadioSelect if q.qtype == "SINGLE_CHOICE" else forms.Select
        return forms.ChoiceField(required=q.required, choices=choices, widget=widget, label=q.text)

    if q.qtype == "MULTI_CHOICE":
        opts = _parse_options(q)
        choices = [(o, o) for o in opts]
        return forms.MultipleChoiceField(
            required=q.required,
            choices=choices,
            widget=forms.CheckboxSelectMultiple,
            label=q.text,
        )

    return forms.CharField(required=q.required, label=q.text)


def build_role_page_form(role_questions, people):
    """
    Build a form that contains fields for each question repeated for each person in `people`.
    Field key pattern: q_<questionId>_p_<personId>
    """
    fields = {}
    for q in role_questions:
        for p in people:
            key = f"q_{q.id}_p_{p.id}"
            f = field_for_question(q)
            # We will show person name in template, so label can be question text only
            f.label = q.text
            fields[key] = f

    return type("RolePageForm", (forms.Form,), fields)


def build_extra_questions_form(extra_questions):
    """
    Build a form for general questions (target_role NONE).
    Field key: q_<questionId>
    """
    fields = {}
    for q in extra_questions:
        fields[f"q_{q.id}"] = field_for_question(q)
    return type("ExtraQuestionsForm", (forms.Form,), fields)
