import re
from datetime import date, timedelta

from django import forms

from .models import TravelBooking, TravelDestination

NAME_RE = re.compile(r"^[^\W\d_]+(?:[ .'\-][^\W\d_]+)*\.?$", re.UNICODE)  # letters in any language, spaces, . ' -
MAX_DAYS_AHEAD = 730


class DestinationChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.name}, {obj.country}"


class BookingForm(forms.ModelForm):
    destination = DestinationChoiceField(
        queryset=TravelDestination.objects.filter(is_active=True).order_by("name"),
        empty_label="Choose a destination",
    )
    consent = forms.BooleanField(
        label="I agree to be contacted about this booking by email or phone.",
        error_messages={"required": "Please tick this box so we can confirm your booking."},
    )
    website = forms.CharField(required=False, widget=forms.TextInput(attrs={
        "class": "hp", "tabindex": "-1", "autocomplete": "off", "aria-hidden": "true"}))  # honeypot

    class Meta:
        model = TravelBooking
        fields = ["full_name", "email", "phone", "destination", "travel_date", "travellers", "special_requests"]
        labels = {"full_name": "Full name", "travel_date": "Travel date", "travellers": "Number of travellers",
                  "special_requests": "Special requests (optional)", "phone": "Phone (optional)"}
        widgets = {
            "full_name": forms.TextInput(attrs={"autocomplete": "name", "maxlength": 120, "placeholder": "As on your passport"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "you@example.com"}),
            "phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "tel", "placeholder": "+1 555 010 2030"}),
            "travel_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "travellers": forms.NumberInput(attrs={"min": 1, "max": 20}),
            "special_requests": forms.Textarea(attrs={"rows": 3, "maxlength": 1000,
                                                      "placeholder": "Room type, dietary needs, celebrations…"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = date.today()
        self.fields["travel_date"].widget.attrs.update(
            min=today.isoformat(), max=(today + timedelta(days=MAX_DAYS_AHEAD)).isoformat())
        self.fields["travellers"].initial = 1

    def clean_full_name(self):
        name = " ".join(self.cleaned_data["full_name"].split())
        if len(name) < 2 or not NAME_RE.match(name):
            raise forms.ValidationError("Please enter your name using letters only.")
        return name

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_phone(self):
        phone = self.cleaned_data.get("phone", "").strip()
        if phone and not 7 <= len(re.sub(r"\D", "", phone)) <= 15:
            raise forms.ValidationError("Please enter a valid phone number, or leave it blank.")
        return phone

    def clean_travel_date(self):
        d = self.cleaned_data["travel_date"]
        today = date.today()
        if d < today:
            raise forms.ValidationError("Travel date can't be in the past.")
        if d > today + timedelta(days=MAX_DAYS_AHEAD):
            raise forms.ValidationError("We take bookings up to 2 years ahead.")
        return d


class SearchForm(forms.Form):
    q = forms.CharField(required=False, max_length=100, label="Where to?",
                        widget=forms.TextInput(attrs={"type": "search", "placeholder": "Try Bali, Paris, beach, Kerala…",
                                                      "autocomplete": "off", "list": "dest-names"}))
    region = forms.CharField(required=False, max_length=60)
    category = forms.ChoiceField(required=False, choices=[("", "Any type"), *TravelDestination.Category.choices])
    max_price = forms.DecimalField(required=False, min_value=0, max_digits=10, decimal_places=0)
    sort = forms.ChoiceField(required=False, choices=[
        ("", "Recommended"), ("price", "Price: low to high"), ("-price", "Price: high to low"), ("name", "Name A–Z")])


class FindBookingForm(forms.Form):
    reference = forms.CharField(max_length=20, label="Booking reference",
                                widget=forms.TextInput(attrs={"placeholder": "TB-XXXXXX", "autocomplete": "off",
                                                              "autocapitalize": "characters", "spellcheck": "false"}))
    email = forms.EmailField(label="Email used for the booking", widget=forms.EmailInput(attrs={"autocomplete": "email"}))


class StatusForm(forms.Form):
    status = forms.ChoiceField(choices=TravelBooking.Status.choices)
    note = forms.CharField(required=False, max_length=1000, label="Note (included in the customer email)",
                           widget=forms.Textarea(attrs={"rows": 2, "placeholder": "e.g. Hotel confirmed at Taj Malabar"}))
    notify = forms.BooleanField(required=False, initial=True, label="Email the customer about this change")

    def __init__(self, *args, allowed=None, **kwargs):
        super().__init__(*args, **kwargs)
        if allowed is not None:
            self.fields["status"].choices = [(v, label) for v, label in TravelBooking.Status.choices if v in allowed]


class NoteForm(forms.Form):
    text = forms.CharField(max_length=2000, label="Internal note",
                           widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Only staff can see this"}))
