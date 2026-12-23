from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.constants.default_values import BLOOD_GROUP_CHOICES, Gender
from apps.core.utilities.cloudinary_utils import cloudinary_upload_files


def validate_profile_picture_size(image):
    if image.size > 5 * 1024 * 1024:
        raise ValidationError("Profile photos must be 5 MB or smaller.")


class PatientProfileForm(forms.Form):
    first_name = forms.CharField(label="First name", max_length=55)
    middle_name = forms.CharField(label="Middle name", max_length=55, required=False)
    last_name = forms.CharField(label="Last name", max_length=55)
    dob = forms.DateField(
        label="Date of birth",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    gender = forms.TypedChoiceField(
        label="Gender",
        choices=[("", "Prefer not to say")]
        + [(gender.value, gender.name.title()) for gender in Gender],
        coerce=int,
        empty_value=None,
        required=False,
    )
    blood_group = forms.ChoiceField(
        label="Blood group",
        choices=[("", "Select blood group")] + BLOOD_GROUP_CHOICES,
        required=False,
    )
    phone_number = forms.CharField(label="Phone number", max_length=15, required=False)
    allergies = forms.CharField(label="Allergies", max_length=2000, required=False)
    chronic_conditions = forms.CharField(
        label="Chronic conditions",
        max_length=2000,
        required=False,
    )
    medications = forms.CharField(label="Current medications", max_length=2000, required=False)
    emergency_contacts = forms.CharField(
        label="Emergency contact(s)",
        max_length=2000,
        required=False,
        help_text="Include each contact's name and phone number.",
    )
    height_cm = forms.IntegerField(label="Height (cm)", min_value=1, max_value=300, required=False)
    weight_kg = forms.IntegerField(label="Weight (kg)", min_value=1, max_value=500, required=False)
    house_number = forms.CharField(label="House / flat", max_length=100, required=False)
    street = forms.CharField(label="Street / area", max_length=255, required=False)
    city = forms.CharField(label="City", max_length=100, required=False)
    state = forms.CharField(label="State", max_length=100, required=False)
    pin_code = forms.CharField(label="Postal code", max_length=20, required=False)
    country = forms.CharField(label="Country", max_length=100, required=False)
    profile_picture = forms.ImageField(
        label="Profile photo",
        required=False,
        validators=[validate_profile_picture_size],
        help_text="Optional image, up to 5 MB.",
    )
    remove_profile_picture = forms.BooleanField(
        label="Remove profile photo",
        required=False,
        widget=forms.HiddenInput(),
    )

    def __init__(self, *args, instance, **kwargs):
        self.instance = instance
        initial = {
            "first_name": instance.patient.first_name,
            "middle_name": instance.patient.middle_name or "",
            "last_name": instance.patient.last_name,
            "dob": instance.dob,
            "gender": instance.gender,
            "blood_group": instance.blood_group or "",
            "phone_number": instance.phone_number or "",
            "allergies": instance.allergies or "",
            "chronic_conditions": instance.chronic_conditions or "",
            "medications": instance.medications or "",
            "emergency_contacts": instance.emergency_contacts or "",
            "height_cm": instance.height_cm,
            "weight_kg": instance.weight_kg,
            "house_number": instance.house_number or "",
            "street": instance.street or "",
            "city": instance.city or "",
            "state": instance.state or "",
            "pin_code": instance.pin_code or "",
            "country": instance.country or "",
        }
        kwargs.setdefault("initial", initial)
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "cx-input"
        autocomplete = {
            "first_name": "given-name",
            "middle_name": "additional-name",
            "last_name": "family-name",
            "dob": "on",
            "gender": "sex",
            "blood_group": "off",
            "phone_number": "tel",
            "allergies": "off",
            "chronic_conditions": "off",
            "medications": "off",
            "emergency_contacts": "off",
            "height_cm": "off",
            "weight_kg": "off",
            "house_number": "address-line1",
            "street": "address-line2",
            "city": "address-level2",
            "state": "address-level1",
            "pin_code": "postal-code",
            "country": "country-name",
            "profile_picture": "off",
        }
        for field_name, token in autocomplete.items():
            self.fields[field_name].widget.attrs["autocomplete"] = token
        self.fields["profile_picture"].widget.attrs["accept"] = "image/*"

    def clean_dob(self):
        dob = self.cleaned_data.get("dob")
        if dob and dob > timezone.localdate():
            raise ValidationError("Date of birth cannot be in the future.")
        return dob

    def save(self):
        if not self.is_valid():
            raise ValueError("Cannot save an invalid patient profile form.")

        data = self.cleaned_data
        profile_picture_url = None
        if data["profile_picture"]:
            uploaded_urls = cloudinary_upload_files(
                [data["profile_picture"]],
                folder_name="patients/profile_pictures",
            )
            if not uploaded_urls or not uploaded_urls[0]:
                raise ValidationError("The profile photo could not be uploaded.")
            profile_picture_url = uploaded_urls[0]

        user = self.instance.patient
        with transaction.atomic():
            user.first_name = data["first_name"]
            user.middle_name = data["middle_name"] or None
            user.last_name = data["last_name"]
            user.save()

            for field in (
                "dob",
                "gender",
                "blood_group",
                "phone_number",
                "allergies",
                "chronic_conditions",
                "medications",
                "emergency_contacts",
                "height_cm",
                "weight_kg",
                "house_number",
                "street",
                "city",
                "state",
                "pin_code",
                "country",
            ):
                setattr(self.instance, field, data[field])
            if profile_picture_url:
                self.instance.profile_picture = profile_picture_url
            elif data["remove_profile_picture"]:
                self.instance.profile_picture = None
            self.instance.save()
        return self.instance
