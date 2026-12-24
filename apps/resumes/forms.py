import re

from django import forms

from .models import Profile


def split_list(value: str) -> list[str]:
    """'python, django\\nAWS' → ['python', 'django', 'AWS']"""
    return [part.strip() for part in re.split(r"[,\n;]", value or "") if part.strip()]


class ProfileForm(forms.ModelForm):
    titles_text = forms.CharField(
        label="Job titles",
        required=False,
        help_text="Comma-separated, e.g. Backend Engineer, Python Developer",
        widget=forms.TextInput(attrs={"placeholder": "Backend Engineer, Python Developer"}),
    )
    skills_text = forms.CharField(
        label="Skills",
        required=False,
        help_text="Comma-separated, e.g. python, django, postgresql, aws",
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "python, django, postgresql"}),
    )

    class Meta:
        model = Profile
        fields = ["description", "years_experience", "seniority", "location", "remote_preference"]
        labels = {
            "description": "Description",
            "years_experience": "Years of experience",
            "remote_preference": "Remote preference",
        }
        widgets = {
            "description": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": "Describe your experience and the job you're looking for…",
                }
            ),
            "years_experience": forms.NumberInput(attrs={"step": "0.5", "min": 0, "max": 60}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.fields["titles_text"].initial = ", ".join(self.instance.titles)
            self.fields["skills_text"].initial = ", ".join(self.instance.skills)
        self.fields["description"].help_text = ""

    def clean_years_experience(self):
        years = self.cleaned_data.get("years_experience")
        if years is not None and not 0 <= years <= 60:
            raise forms.ValidationError("Enter a number between 0 and 60.")
        return years

    def profile_fields(self) -> dict:
        data = {name: self.cleaned_data[name] for name in self.Meta.fields}
        data["titles"] = split_list(self.cleaned_data["titles_text"])
        data["skills"] = split_list(self.cleaned_data["skills_text"])
        return data


class ResumeUploadForm(forms.Form):
    file = forms.FileField(
        label="Upload your CV (optional)",
        help_text="PDF or DOCX, up to 5 MB.",
        widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.docx"}),
    )
