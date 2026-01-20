# feedback/models.py
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils.text import slugify


class FeedbackForm(models.Model):
    course_name = models.CharField(max_length=200)
    batch = models.CharField(max_length=120)
    slug = models.SlugField(unique=True, max_length=120)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(f"{self.course_name}-{self.batch}")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.slug} ({self.course_name} - {self.batch})"


class FeedbackFormPerson(models.Model):
    ROLE_CHOICES = [
        ("FACULTY", "Faculty"),
        ("MENTOR", "Mentor"),
        ("COORDINATOR", "Coordinator"),
    ]
    form = models.ForeignKey(FeedbackForm, on_delete=models.CASCADE, related_name="people")
    name = models.CharField(max_length=120)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["role", "order", "id"]

    def __str__(self):
        return f"{self.name} ({self.role})"


class FeedbackQuestion(models.Model):
    QUESTION_TYPES = [
        ("RATING", "Rating (1-5)"),
        ("TEXT", "Text Area"),
        ("YESNO", "Yes/No"),
        ("SINGLE_CHOICE", "Single choice (Radio)"),
        ("MULTI_CHOICE", "Multi choice (Checkboxes)"),
        ("DROPDOWN", "Dropdown"),
    ]

    form = models.ForeignKey(FeedbackForm, on_delete=models.CASCADE, related_name="questions")
    text = models.CharField(max_length=500)
    qtype = models.CharField(max_length=30, choices=QUESTION_TYPES, default="RATING")
    required = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)
    target_role = models.CharField(
        max_length=20,
        choices=[("NONE", "None"), ("FACULTY", "Faculty"), ("MENTOR", "Mentor"), ("COORDINATOR", "Coordinator")],
        default="NONE",
    )
    options_text = models.TextField(blank=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.text


class FeedbackSubmission(models.Model):
    form = models.ForeignKey(FeedbackForm, on_delete=models.CASCADE, related_name="submissions")
    student_name = models.CharField(max_length=120)
    student_phone = models.CharField(max_length=20)
    student_email = models.EmailField()
    submitted_at = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    def __str__(self):
        # ✅ This fixes "Submission #1 - slug" and shows student too
        return f"{self.form.slug} | {self.student_name} | {self.submitted_at:%d-%m-%Y %I:%M %p}"


class FeedbackAnswer(models.Model):
    submission = models.ForeignKey(FeedbackSubmission, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(FeedbackQuestion, on_delete=models.CASCADE)
    person = models.ForeignKey(FeedbackFormPerson, null=True, blank=True, on_delete=models.SET_NULL)

    rating_value = models.IntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(5)])
    text_value = models.TextField(null=True, blank=True)
    yesno_value = models.BooleanField(null=True, blank=True)

    single_choice_value = models.CharField(max_length=200, blank=True)
    multi_choice_value = models.JSONField(null=True, blank=True)

    def __str__(self):
        return f"Answer for {self.submission_id}"
