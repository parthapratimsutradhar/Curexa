from django import forms
from django.db.models import Q

from apps.core.constants.default_values import Role
from apps.doctors.models import Department, DoctorProfile, Specialization


class DoctorProfileChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, doctor_profile):
        doctor_name = doctor_profile.doctor.get_full_name()
        specialization = doctor_profile.specialization
        if specialization:
            return f"{doctor_name} - {specialization.name}"
        return doctor_name


class DepartmentForm(forms.ModelForm):
    name = forms.CharField(
        max_length=100,
        strip=True,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "autocomplete": "off",
                "placeholder": "e.g. Cardiology",
            }
        ),
    )
    description = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 4,
                "placeholder": "Describe the care provided by this department",
            }
        ),
    )
    head = DoctorProfileChoiceField(
        queryset=DoctorProfile.objects.none(),
        required=False,
        empty_label="No department head",
        widget=forms.Select(
            attrs={
                "class": "form-select department-native-select",
                "aria-label": "Department head",
            }
        ),
        label="Department head (optional)",
    )

    class Meta:
        model = Department
        fields = ("name", "description", "head")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        eligible_doctors = DoctorProfile.objects.filter(
            doctor__role=Role.DOCTOR.value,
            doctor__is_active=True,
        ).select_related("doctor", "specialization")

        if self.instance.pk and self.instance.head_id:
            eligible_doctors = DoctorProfile.objects.filter(
                Q(doctor__role=Role.DOCTOR.value, doctor__is_active=True)
                | Q(pk=self.instance.head_id)
            ).select_related("doctor", "specialization")

        self.fields["head"].queryset = eligible_doctors.order_by(
            "doctor__first_name",
            "doctor__last_name",
        )

    @property
    def head_options(self):
        head_field = self.fields["head"]
        return [
            {
                "value": str(doctor.pk),
                "label": head_field.label_from_instance(doctor),
                "name": doctor.doctor.get_full_name(),
                "specialization": (
                    doctor.specialization.name if doctor.specialization else ""
                ),
            }
            for doctor in head_field.queryset
        ]

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        duplicates = Department.objects.filter(name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError(
                "A department with this name already exists."
            )
        return name


class SpecializationForm(forms.ModelForm):
    name = forms.CharField(
        max_length=100,
        strip=True,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "e.g. Interventional Cardiology",
            }
        ),
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.filter(is_active=True).order_by("name"),
        required=False,
        empty_label="No department",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    description = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 4,
                "placeholder": "Describe this specialization",
            }
        ),
    )

    class Meta:
        model = Specialization
        fields = ("name", "department", "description")

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        duplicates = Specialization.objects.filter(name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError(
                "A specialization with this name already exists."
            )
        return name
