import logging

from django import forms

from .fields import FIELD_CHOICES
from .openalex import OpenAlexError, countries

logger = logging.getLogger(__name__)


def country_choices() -> list[tuple[str, str]]:
    try:
        return countries()
    except OpenAlexError:
        logger.warning("Could not load the country list from OpenAlex", exc_info=True)
        return []


class PhdSearchForm(forms.Form):
    fields = forms.MultipleChoiceField(
        choices=FIELD_CHOICES, widget=forms.CheckboxSelectMultiple, label="Fields"
    )
    country_code = forms.ChoiceField(label="Country")
    region = forms.CharField(
        required=False,
        max_length=150,
        label="Province / state",
        help_text="Optional. Leave empty for the whole country.",
        widget=forms.TextInput(attrs={"list": "region-options", "autocomplete": "off"}),
    )
    interests = forms.CharField(
        required=False,
        max_length=2000,
        label="Research interests",
        help_text="Optional: topics you want to work on. Your profile and CV are used too.",
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    student_name = forms.CharField(
        required=False, max_length=100, label="Your name (for email drafts)"
    )
    start_term = forms.CharField(
        required=False,
        max_length=50,
        label="Preferred start",
        widget=forms.TextInput(attrs={"placeholder": "e.g. Fall 2027"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = country_choices()
        self.country_names = dict(choices)
        if choices:
            self.fields["country_code"].choices = [("", "Choose a country…"), *choices]
        else:  # OpenAlex unreachable: let the user type the ISO code
            self.fields["country_code"] = forms.RegexField(
                regex=r"^[A-Za-z]{2}$",
                label="Country code (2 letters, e.g. DE)",
                max_length=2,
            )

    def search_data(self) -> dict:
        data = dict(self.cleaned_data)
        data["country_code"] = data["country_code"].upper()
        data["country_name"] = self.country_names.get(data["country_code"], "")
        return data
