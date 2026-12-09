from datetime import date
from zoneinfo import available_timezones

from django import forms
from django.contrib.auth.forms import UserCreationForm

from .data import METRICS, SCOPES, display_value
from .models import DonationType


class RegisterForm(UserCreationForm):
    code = forms.CharField(max_length=128, label="Invitation code", widget=forms.PasswordInput)


class DonationForm(forms.Form):
    donated_on = forms.DateField(label="Donation date", widget=forms.DateInput(attrs={"type": "date"}))
    kind = forms.ChoiceField(choices=DonationType.choices, label="Donation type")
    hemoglobin = forms.IntegerField(label="Hemoglobin (g/L)", required=False, min_value=1, max_value=32767)
    bleed_time = forms.RegexField(
        label="Bleed time (minutes:seconds)", required=False,
        regex=r"^\d{1,4}:[0-5]\d$", error_messages={"invalid": "Use minutes:seconds, such as 8:30."},
    )
    collection_volume = forms.IntegerField(label="Collection volume (mL)", required=False, min_value=0, max_value=32767)

    def clean_bleed_time(self):
        text = self.cleaned_data["bleed_time"]
        if not text:
            return None
        minutes, seconds = map(int, text.split(":"))
        return minutes * 60 + seconds


class MetricForm(forms.Form):
    def __init__(self, *args, metric, manual=None, **kwargs):
        super().__init__(*args, **kwargs)
        field = DonationForm.base_fields[metric]
        import copy

        self.fields[metric] = copy.deepcopy(field)
        if manual is not None:
            self.initial[metric] = display_value(metric, manual)

    def clean(self):
        values = super().clean()
        text = values.get("bleed_time")
        if text:
            minutes, seconds = map(int, text.split(":"))
            values["bleed_time"] = minutes * 60 + seconds
        elif "bleed_time" in values:
            values["bleed_time"] = None
        return values


class NextDateForm(forms.Form):
    next_date = forms.DateField(required=False, label="Next date", widget=forms.DateInput(attrs={"type": "date"}))


class DashboardImportForm(forms.Form):
    dashboard_text = forms.CharField(
        label="CBS dashboard text", max_length=50000, widget=forms.Textarea(attrs={"rows": 9}),
        help_text="Copy the visible metric and eligibility cards from your signed-in CBS dashboard. Paste text only.",
    )


class TokenForm(forms.Form):
    name = forms.CharField(max_length=80)
    scopes = forms.MultipleChoiceField(choices=list(SCOPES.items()), widget=forms.CheckboxSelectMultiple)


class PreferencesForm(forms.Form):
    timezone = forms.ChoiceField(
        choices=[(name, name.replace("_", " ")) for name in sorted(available_timezones())],
        label="Time zone",
    )
