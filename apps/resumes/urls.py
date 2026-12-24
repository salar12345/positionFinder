from django.urls import path

from . import views

app_name = "resumes"
urlpatterns = [
    path("", views.profile_page, name="profile"),
    path("suggestions/", views.suggestions, name="suggestions"),
    path("resume/", views.resume_upload, name="resume_upload"),
    path("resume/status/", views.resume_status, name="resume_status"),
    path("resume/apply/", views.resume_apply, name="resume_apply"),
    path("resume/download/", views.resume_download, name="resume_download"),
    path("resume/delete/", views.resume_delete, name="resume_delete"),
]
