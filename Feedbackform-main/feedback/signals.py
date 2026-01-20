from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import FeedbackForm, FeedbackQuestion


def _ensure_question(form, text, qtype, target_role, order, required):
    FeedbackQuestion.objects.get_or_create(
        form=form,
        text=text,
        qtype=qtype,
        target_role=target_role,
        defaults={
            "order": order,
            "required": required,
        },
    )


@receiver(post_save, sender=FeedbackForm)
def create_default_questions(sender, instance: FeedbackForm, created, **kwargs):
    if not created:
        return

    # ✅ Faculty per person
    _ensure_question(instance, "Faculty rating", "RATING", "FACULTY", 10, True)
    _ensure_question(instance, "Faculty feedback", "TEXT", "FACULTY", 11, False)

    # ✅ Mentor per person
    _ensure_question(instance, "Mentor rating", "RATING", "MENTOR", 20, True)
    _ensure_question(instance, "Mentor feedback", "TEXT", "MENTOR", 21, False)

    # ✅ Coordinator per person
    _ensure_question(instance, "Coordinator rating", "RATING", "COORDINATOR", 30, True)
    _ensure_question(instance, "Coordinator feedback", "TEXT", "COORDINATOR", 31, False)

    # ❌ No target_role="NONE" questions created here
