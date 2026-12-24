from django.db import models


class TimeStampedModel(models.Model):
    """Adds created_at / updated_at to every model that inherits it."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UserOwnedQuerySet(models.QuerySet):
    """QuerySet with `for_user()`. Subclasses set `user_path` (e.g. "user" or "search__user").

    Views must load user data through `for_user(request.user)` so one user can never
    read another user's resumes, profiles or searches.
    """

    user_path = "user"

    def for_user(self, user):
        return self.filter(**{self.user_path: user})
