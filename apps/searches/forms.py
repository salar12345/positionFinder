from django import forms

from .services import POSTED_WITHIN_CHOICES, enabled_sources


class SearchForm(forms.Form):
    remote_only = forms.BooleanField(required=False, label="Remote jobs only")
    posted_within_days = forms.TypedChoiceField(
        required=False,
        coerce=int,
        empty_value=None,
        label="Posted within",
        choices=[("", "Any time")]
        + [(d, f"Last {d} day{'s' if d > 1 else ''}") for d in POSTED_WITHIN_CHOICES],
    )
    sources = forms.MultipleChoiceField(
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Sources",
        help_text="Leave empty to search all sources.",
    )
    min_score = forms.IntegerField(
        required=False, min_value=0, max_value=100, initial=20, label="Minimum match (0–100)"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["sources"].choices = [(s.key, s.name) for s in enabled_sources()]
