# feedback/urls.py
from django.urls import path
from .views import home_view, start_view, faculty_view, staff_view, extra_view, thanks_view

urlpatterns = [
    path("", home_view, name="home"),

    # Wizard
    path("<slug:slug>/start/", start_view, name="feedback_start"),
    path("<slug:slug>/faculty/", faculty_view, name="feedback_faculty"),
    path("<slug:slug>/staff/", staff_view, name="feedback_staff"),
    path("<slug:slug>/extra/", extra_view, name="feedback_extra"),
    path("<slug:slug>/thanks/", thanks_view, name="feedback_thanks"),

    # Optional: direct open goes to start
    path("<slug:slug>/", start_view, name="feedback_form"),
]
