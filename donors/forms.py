from copy import deepcopy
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
    donated_on = forms.DateField(
        label="Donation date", required=False,
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    kind = forms.ChoiceField(
        label="Donation type", required=False, choices=[("", "Unspecified"), *DonationType.choices],
    )

    def __init__(self, *args, metric, value, record=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.metric = metric
        self.fields[metric] = deepcopy(DonationForm.base_fields[metric])
        if value is not None:
            self.initial[metric] = display_value(metric, value)
        if record:
            del self.fields["kind"]
            if record.source_key:
                del self.fields["donated_on"]
            else:
                self.initial["donated_on"] = record.donated_on
                self.fields["donated_on"].help_text = "Changing the date moves every measurement on this donation."
        else:
            self.fields["donated_on"].help_text = "Add the date of your donation to plot this value in the chart."
        self.order_fields([metric, "donated_on", "kind"])

    def clean(self):
        values = super().clean()
        text = values.get("bleed_time")
        if text:
            minutes, seconds = map(int, text.split(":"))
            values["bleed_time"] = minutes * 60 + seconds
        elif "bleed_time" in values:
            values["bleed_time"] = None
        if "kind" in values:
            if values["kind"] and not values.get("donated_on"):
                self.add_error("donated_on", "Enter the date of the donation.")
            elif values.get("donated_on") and self.metric in values and values[self.metric] is None:
                self.add_error(self.metric, "Enter a value to save a dated reading.")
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
    scopes = forms.MultipleChoiceField(choices=[*SCOPES.items(), ("capture", "Import CBS dashboard cards")], widget=forms.CheckboxSelectMultiple)


class PreferencesForm(forms.Form):
    timezone = forms.ChoiceField(
        choices=[(name, name.replace("_", " ")) for name in sorted(available_timezones())],
        label="Time zone",
    )
