from datetime import timedelta

from django import forms
from django.utils import timezone

from .models import Branch, Shipment, ShipmentStatus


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
