from apps.accounts.models.patientprofile_model import PatientProfile
from apps.core.services.util_services import full_name, age_from_dob
from apps.core.utilities.id_generator import shorten_public_id
from django.shortcuts import get_object_or_404

def all_patients():
    qs = PatientProfile.objects.filter(patient__is_active=True).values(
        'id',
        'patient__public_id',
        'patient__email',
        'phone_number',
        'blood_group',
        'allergies',
        'chronic_conditions',
        'gender',
        'dob',
        'profile_picture',
        'street',
        'city',
        'state',
        'pin_code',
        'patient__first_name',
        'patient__middle_name',
        'patient__last_name',
        'patient__last_login'
    )

    patients_list = list(qs)
    for q in patients_list:
        q['short_public_id'] = shorten_public_id(q.get('patient__public_id'))
        q['patient_name'] = full_name(
            q.pop('patient__first_name', ''),
            q.pop('patient__middle_name', ''),
            q.pop('patient__last_name', '')
        )

        q['last_login'] = q.pop('patient__last_login', None)

        dob = q.get('dob', None)
        q['age'] = age_from_dob(dob) if dob else None

    return patients_list


def get_patient(user_id):
    return get_object_or_404(PatientProfile, patient_id=user_id)
