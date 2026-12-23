from django.db import models
from apps.core.models.address_model import AddressModel
from apps.core.constants.default_values import Gender, BLOOD_GROUP_CHOICES

class PatientProfile(AddressModel):
    patient = models.OneToOneField(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='patient_profile'
    )
    blood_group = models.CharField(
        max_length=3,
        choices=BLOOD_GROUP_CHOICES,
        null=True,
        blank=True
    )
    allergies = models.TextField(blank=True, null=True)
    chronic_conditions=models.TextField(blank=True, null=True)
    medications = models.TextField(blank=True, null=True)
    emergency_contacts = models.TextField(blank=True, null=True)
    dob = models.DateField(blank=True, null=True)
    gender = models.IntegerField(
        choices=[(gender.value, gender.name) for gender in Gender],
        null=True,
        blank=True
    )
    profile_picture = models.ImageField(
        upload_to='static/images/profile_pictures/',
        blank=True,
        null=True,
        max_length=500,
    )
    phone_number = models.CharField(max_length=15, blank=True, null=True)
    height_cm = models.PositiveIntegerField(blank=True, null=True)
    weight_kg = models.PositiveIntegerField(blank=True, null=True)

    class Meta:
        db_table = 'patients'

    @property
    def profile_picture_url(self):
        if not self.profile_picture:
            return ""
        image_name = self.profile_picture.name
        if image_name.startswith(("http://", "https://")):
            return image_name
        return self.profile_picture.url

    def __str__(self):
        return f"Profile of {self.patient.get_full_name()} | Email: {self.patient.email} | Active: {self.patient.is_active}"
