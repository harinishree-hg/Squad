from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Branch, Driver, Shipment, ShipmentStatus


class LoginForm(forms.Form):
    username = forms.CharField(max_length=150)
    password = forms.CharField(widget=forms.PasswordInput)


class ShipmentForm(forms.ModelForm):
    remarks = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Update note (optional)"}),
    )

    class Meta:
        model = Shipment
        fields = [
            "sender_name",
            "receiver_name",
            "source_branch",
            "destination_branch",
            "description",
            "package_type",
            "package_weight",
            "shipment_date",
            "expected_delivery_date",
            "status",
            "current_location",
        ]
        widgets = {
            "shipment_date": forms.DateInput(attrs={"type": "date"}),
            "expected_delivery_date": forms.DateInput(attrs={"type": "date"}),
            "package_weight": forms.NumberInput(attrs={"step": "0.01", "min": "0.01"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["source_branch"].queryset = Branch.objects.order_by("name")
        self.fields["destination_branch"].queryset = Branch.objects.order_by("name")
        if self.instance.pk:
            self.fields.pop("status")
            self.fields.pop("current_location")
            self.fields.pop("remarks")
        today = timezone.localdate()
        self.fields["shipment_date"].initial = self.instance.shipment_date or today
        self.fields["expected_delivery_date"].initial = (
            self.instance.expected_delivery_date or today + timedelta(days=7)
        )

    def clean(self):
        cleaned_data = super().clean()
        if (
            cleaned_data.get("source_branch")
            and cleaned_data.get("source_branch") == cleaned_data.get("destination_branch")
        ):
            self.add_error("destination_branch", "Choose a different destination branch.")
        if (
            cleaned_data.get("shipment_date")
            and cleaned_data.get("expected_delivery_date")
            and cleaned_data["expected_delivery_date"] < cleaned_data["shipment_date"]
        ):
            self.add_error(
                "expected_delivery_date", "Delivery cannot be before the shipment date."
            )
        return cleaned_data


class BranchForm(forms.ModelForm):
    class Meta:
        model = Branch
        fields = ["name", "city", "code"]


class ShipmentStatusForm(forms.Form):
    status = forms.ChoiceField(choices=ShipmentStatus.choices)
    current_location = forms.CharField(max_length=120)
    remarks = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))


class DriverAccountForm(forms.Form):
    name = forms.CharField(max_length=120)
    phone = forms.RegexField(
        regex=r"^\+?[0-9][0-9\s().-]{5,30}$",
        max_length=32,
        error_messages={"invalid": "Enter a valid phone number."},
    )
    email = forms.EmailField()
    username = forms.CharField(max_length=150)
    password = forms.CharField(
        required=False,
        widget=forms.PasswordInput,
        strip=False,
        help_text="Set a password for the driver.",
    )
    is_active = forms.BooleanField(required=False, initial=True)

    def __init__(self, *args, driver=None, **kwargs):
        self.driver = driver
        super().__init__(*args, **kwargs)
        if driver:
            self.fields["name"].initial = driver.name
            self.fields["phone"].initial = driver.phone
            self.fields["email"].initial = driver.email
            self.fields["username"].initial = driver.user.username
            self.fields["is_active"].initial = driver.is_active
            self.fields["password"].help_text = "Leave blank to keep the current password."

    def clean_username(self):
        username = self.cleaned_data["username"]
        user_model = get_user_model()
        for validator in user_model._meta.get_field("username").validators:
            validator(username)
        users = user_model.objects.filter(username__iexact=username)
        if self.driver:
            users = users.exclude(pk=self.driver.user_id)
        if users.exists():
            raise ValidationError("That username is already in use.")
        return username

    def clean_password(self):
        password = self.cleaned_data.get("password", "")
        if not self.driver and not password:
            raise ValidationError("A password is required for a new driver.")
        if password:
            user_model = get_user_model()
            candidate = user_model(
                username=self.cleaned_data.get("username", ""),
                email=self.cleaned_data.get("email", ""),
            )
            validate_password(password, user=candidate)
        return password


class DriverAssignmentForm(forms.Form):
    driver = forms.ModelChoiceField(
        queryset=Driver.objects.none(),
        required=False,
        empty_label="Unassigned",
    )

    def __init__(self, *args, shipment, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["driver"].queryset = Driver.objects.filter(
            is_active=True, user__is_active=True
        ).order_by("name")
        self.fields["driver"].initial = shipment.driver_id


class GPSLocationForm(forms.Form):
    latitude = forms.DecimalField(
        max_digits=9, decimal_places=6, min_value=-90, max_value=90
    )
    longitude = forms.DecimalField(
        max_digits=9, decimal_places=6, min_value=-180, max_value=180
    )
    accuracy = forms.DecimalField(max_digits=9, decimal_places=2, min_value=0)
