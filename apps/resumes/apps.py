from django.apps import AppConfig


class ResumesConfig(AppConfig):
    name = "apps.resumes"
    label = "resumes"

    def ready(self):
        from . import signals  # noqa: F401
