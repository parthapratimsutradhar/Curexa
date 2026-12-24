from apps.docbook.models.appointment_model import Appointment
from apps.core.constants.default_values import AppointmentStatus, AppointmentType, Gender, DOCTOR_TIME_SLOTS, Role
from django.utils import timezone
from itertools import groupby
from operator import itemgetter
from apps.core.services.util_services import *
from apps.docbook.services.availability_services import *
from django.db.models import Subquery, Count, IntegerField, Q
from django.utils.timezone import localdate
from apps.orders.services.payment_service import create_razorpay_order
from apps.orders.services import invoice_services
from apps.accounts.services import patient_services
from apps.accounts.models.patientprofile_model import PatientProfile
from apps.doctors.models.doctorprofile_model import DoctorProfile
from apps.docbook.models.availability_model import Availability
from django.db import transaction
from django.core.exceptions import ValidationError
from datetime import datetime, timedelta
from decimal import Decimal

def active_appointments_count(doctor):
    return Appointment.objects.filter(
                doctor=doctor,
                appointment_status=AppointmentStatus.SCHEDULED.value,
                availability__is_available=True,
                availability__date=timezone.now().date(),
            ).count()

def todays_appointments_count_by_doctor(doctor):
    return Appointment.objects.filter(
        doctor=doctor,
        availability__is_available=True,
        availability__date=timezone.localdate(),
        is_active=True
    ).exclude(
        appointment_status=AppointmentStatus.CANCELLED.value
    ).count()
    
def todays_appointments_count_for_all_doctors():
    return Appointment.objects.filter(
        availability__is_available=True,
        availability__is_active=True,
        availability__date=timezone.now().date(),
        is_active=True
    ).exclude(
        appointment_status=AppointmentStatus.CANCELLED.value
    ).count()

def todays_emergency_appointments_count():
    return Appointment.objects.filter(
        appointment_type=AppointmentType.EMERGENCY.value,
        is_active=True,
        availability__date=timezone.now().date()
    ).count()

def get_doctor_grouped_appointments(
    requester=None,
    date=None,
    start_date=None,
    end_date=None,
    doctor_id=None,
    status=None,
    sort_by="start_time",
    order="asc",
):
    qs = Appointment.objects.filter(is_active=True)

    if requester is not None:
        if requester.role == Role.PATIENT.value:
            qs = qs.filter(patient__patient=requester)
        elif requester.role == Role.DOCTOR.value:
            qs = qs.filter(doctor__doctor=requester)

    # ----------------------------
    # DB LEVEL FILTERS
    # ----------------------------
    if doctor_id:
        qs = qs.filter(doctor_id=doctor_id)

    if status:
        qs = qs.filter(appointment_status=status)

    if date:
        qs = qs.filter(
            availability__date=date,
            availability__is_active=True
        )
    elif start_date and end_date:
        qs = qs.filter(
            availability__is_active=True,
            availability__date__range=(start_date, end_date)
        )

    qs = qs.values(
        # Doctor
        'doctor__id',
        'doctor__doctor__first_name',
        'doctor__doctor__middle_name',
        'doctor__doctor__last_name',
        'doctor__profile_picture',
        'doctor__specialization__department__name',

        # Patient
        'patient__id',
        'patient__patient__first_name',
        'patient__patient__middle_name',
        'patient__patient__last_name',
        'patient__dob',
        'patient__gender',
        'patient__patient__email',
        'patient__phone_number',
        'patient__chronic_conditions',
        'patient__allergies',

        # Appointment
        'appointment_type',
        'appointment_status',
        'notes',

        # Availability
        'availability__date',
        'availability__start_time',
        'availability__end_time',
    )

    appointments = list(qs)

    # ----------------------------
    # DATA TRANSFORMATION
    # ----------------------------
    for a in appointments:
        a['doctor_id'] = a.pop('doctor__id')
        a['doctor_name'] = full_name(
            a.pop('doctor__doctor__first_name', ''),
            a.pop('doctor__doctor__middle_name', ''),
            a.pop('doctor__doctor__last_name', '')
        )
        a['doctor_profile_picture'] = a.pop('doctor__profile_picture')
        a['doctor_department'] = a.pop('doctor__specialization__department__name')

        a['patient_id'] = a.pop('patient__id')
        a['patient_name'] = full_name(
            a.pop('patient__patient__first_name', ''),
            a.pop('patient__patient__middle_name', ''),
            a.pop('patient__patient__last_name', '')
        )
        a['patient_email'] = a.pop('patient__patient__email')
        a['patient_age'] = age_from_dob(a.pop('patient__dob'))
        a['patient_gender'] = enum_name(Gender, a.pop('patient__gender'))
        a['patient_mobile'] = a.pop('patient__phone_number')
        a['patient_allergies'] = a.pop('patient__allergies')
        a['chronic'] = a.pop('patient__chronic_conditions')

        a['appt_type'] = enum_name(AppointmentType, a.pop('appointment_type'))
        a['appt_status'] = enum_name(AppointmentStatus, a.pop('appointment_status'))
        a['appt_notes'] = a.pop('notes')

        a['date'] = a.pop('availability__date')
        a['start_time'] = a.pop('availability__start_time')
        a['end_time'] = a.pop('availability__end_time')

    # ----------------------------
    # SORTING (Python level)
    # ----------------------------
    reverse = order == "desc"
    appointments.sort(key=itemgetter(sort_by), reverse=reverse)

    # ----------------------------
    # GROUP BY DOCTOR
    # ----------------------------
    appointments.sort(key=itemgetter('doctor_id'))
    grouped = {}

    for doctor_id, appts in groupby(appointments, key=itemgetter('doctor_id')):
        appts = list(appts)
        grouped[doctor_id] = {
            "doctor_name": appts[0]['doctor_name'],
            "appointments": appts
        }

    return grouped


def get_all_appointment_types_status():
    types = [
        {'name': t.name, 'value': t.value}
        for t in AppointmentType
    ]
    statuses = [
        {'name': s.name, 'value': s.value}
        for s in AppointmentStatus
    ]
    return {
        'types': types,
        'statuses': statuses
    }


def todays_appointments_count_by_doctor_ref(doctor_ref):
    return Subquery(
        Appointment.objects.filter(
            doctor=doctor_ref,
            availability__date=localdate()
        )
        .values("doctor")
        .annotate(c=Count("id"))
        .values("c"),
        output_field=IntegerField()
    )


def active_appointments_count_by_doctor_ref(doctor_ref):
    return Subquery(
        Appointment.objects.filter(
            doctor=doctor_ref,
            availability__date=localdate(),
            appointment_status=AppointmentStatus.SCHEDULED.value
        )
        .values("doctor")
        .annotate(c=Count("id"))
        .values("c"),
        output_field=IntegerField()
    )


def get_doctor_today_appointments(doctor_id):
    qs = Appointment.objects.filter(doctor_id=doctor_id, is_active=True, availability__date=localdate())

    qs = qs.values(
        # Patient
        'patient__id',
        'patient__patient__first_name',
        'patient__patient__middle_name',
        'patient__patient__last_name',
        'patient__dob',
        'patient__gender',
        'patient__patient__email',
        'patient__phone_number',
        'patient__chronic_conditions',
        'patient__allergies',

        # Appointment
        'appointment_type',
        'appointment_status',
        'notes',

        # Availability
        'availability__date',
        'availability__start_time',
        'availability__end_time',
    )

    appointments = list(qs)

    # ----------------------------
    # DATA TRANSFORMATION
    # ----------------------------
    for a in appointments:
        a['patient_id'] = a.pop('patient__id')
        a['patient_name'] = full_name(
            a.pop('patient__patient__first_name', ''),
            a.pop('patient__patient__middle_name', ''),
            a.pop('patient__patient__last_name', '')
        )
        a['patient_email'] = a.pop('patient__patient__email')
        a['patient_age'] = age_from_dob(a.pop('patient__dob'))
        a['patient_gender'] = enum_name(Gender, a.pop('patient__gender'))
        a['patient_mobile'] = a.pop('patient__phone_number')
        a['patient_allergies'] = a.pop('patient__allergies')
        a['chronic'] = a.pop('patient__chronic_conditions')

        a['appt_type'] = enum_name(AppointmentType, a.pop('appointment_type'))
        a['appt_status'] = enum_name(AppointmentStatus, a.pop('appointment_status'))
        a['appt_notes'] = a.pop('notes')

        a['date'] = a.pop('availability__date')
        a['start_time'] = a.pop('availability__start_time')
        a['end_time'] = a.pop('availability__end_time')
        
    return appointments


def get_doctor_next_week_appointments(doctor=None):
    start_date, end_date = get_current_week_range()
    qs = Appointment.objects.filter(doctor=doctor, is_active=True, availability__is_active=True,
            availability__date__range=(start_date, end_date) )
    qs = qs.values(
        # Doctor
        'doctor__profile_picture',
        'doctor__specialization__department__name',
        
        # Patient
        'patient__id',
        'patient__patient__first_name',
        'patient__patient__middle_name',
        'patient__patient__last_name',
        'patient__dob',
        'patient__gender',
        'patient__patient__email',
        'patient__phone_number',
        'patient__chronic_conditions',
        'patient__allergies',

        # Appointment
        'appointment_type',
        'appointment_status',
        'notes',

        # Availability
        'availability__date',
        'availability__start_time',
        'availability__end_time',
    )

    appointments = list(qs)

    for a in appointments:
        a['doctor_profile_picture'] = a.pop('doctor__profile_picture')
        a['doctor_department'] = a.pop('doctor__specialization__department__name')

        a['patient_id'] = a.pop('patient__id')
        a['patient_name'] = full_name(
            a.pop('patient__patient__first_name', ''),
            a.pop('patient__patient__middle_name', ''),
            a.pop('patient__patient__last_name', '')
        )
        a['patient_email'] = a.pop('patient__patient__email')
        a['patient_age'] = age_from_dob(a.pop('patient__dob'))
        a['patient_gender'] = enum_name(Gender, a.pop('patient__gender'))
        a['patient_mobile'] = a.pop('patient__phone_number')
        a['patient_allergies'] = a.pop('patient__allergies')
        a['chronic'] = a.pop('patient__chronic_conditions')

        a['appt_type'] = enum_name(AppointmentType, a.pop('appointment_type'))
        a['appt_status'] = enum_name(AppointmentStatus, a.pop('appointment_status'))
        a['appt_notes'] = a.pop('notes')

        a['date'] = a.pop('availability__date')
        a['start_time'] = a.pop('availability__start_time')
        a['end_time'] = a.pop('availability__end_time')

    return appointments

def doctor_unique_patients_count(doctor_id):
    qs = Appointment.objects.filter(
        doctor_id=doctor_id,
        is_active=True
    )
    return qs.values_list('patient_id', flat=True).distinct().count()


def doctor_appointments_count_this_month(doctor_id):
    return Appointment.objects.filter(
        doctor_id=doctor_id,
        is_active=True,
        availability__date__range=get_current_month_range()
    ).count()


def doctor_completion_rate(doctor_id):
    data = Appointment.objects.filter(
        doctor_id=doctor_id,
        is_active=True
    ).aggregate(
        total=Count(
            'id',
            filter=~Q(appointment_status=AppointmentStatus.SCHEDULED.value)
        ),
        completed=Count(
            'id',
            filter=Q(appointment_status=AppointmentStatus.COMPLETED.value)
        )
    )

    if not data['total']:
        return 0

    return round((data['completed'] / data['total']) * 100, 2)

def doctor_total_appointments_count(doctor_id):
        return Appointment.objects.filter(
        doctor_id=doctor_id,
    ).count()
        
def doctor_total_completed_appointments_count(doctor_id):
        return Appointment.objects.filter(
        doctor_id=doctor_id,
        appointment_status = AppointmentStatus.COMPLETED.value
    ).count()


def get_admin_appointments(
    *,
    date=None,
    start_date=None,
    end_date=None,
    doctor_id=None,
    patient_id=None,
    status=None,
    search=None,
):
    qs = Appointment.objects.select_related(
        "availability",
        "doctor",
        "doctor__doctor",
        "doctor__specialization",
        "doctor__specialization__department",
        "patient",
        "patient__patient",
    ).filter(is_active=True)

    if date:
        qs = qs.filter(availability__date=date)
    if start_date and end_date:
        qs = qs.filter(availability__date__range=(start_date, end_date))
    if doctor_id:
        qs = qs.filter(doctor_id=doctor_id)
    if patient_id:
        qs = qs.filter(patient_id=patient_id)
    if status:
        qs = qs.filter(appointment_status=status)
    if search:
        qs = qs.filter(
            Q(patient__patient__first_name__icontains=search)
            | Q(patient__patient__last_name__icontains=search)
            | Q(patient__patient__email__icontains=search)
            | Q(doctor__doctor__first_name__icontains=search)
            | Q(doctor__doctor__last_name__icontains=search)
        )

    return qs.order_by("availability__date", "availability__start_time")


def appointment_display_data(appointments):
    data = []
    for appointment in appointments:
        patient_user = appointment.patient.patient
        doctor_user = appointment.doctor.doctor
        data.append({
            "id": appointment.id,
            "patient_id": appointment.patient_id,
            "patient_name": patient_user.get_full_name(),
            "patient_email": patient_user.email,
            "patient_mobile": appointment.patient.phone_number,
            "patient_age": age_from_dob(appointment.patient.dob),
            "patient_gender": enum_name(Gender, appointment.patient.gender, "N/A"),
            "patient_allergies": appointment.patient.allergies,
            "patient_conditions": appointment.patient.chronic_conditions,
            "doctor_id": appointment.doctor_id,
            "doctor_name": doctor_user.get_full_name(),
            "doctor_department": (
                appointment.doctor.specialization.department.name
                if appointment.doctor.specialization and appointment.doctor.specialization.department
                else ""
            ),
            "doctor_specialization": (
                appointment.doctor.specialization.name
                if appointment.doctor.specialization
                else ""
            ),
            "doctor_profile_picture": appointment.doctor.profile_picture,
            "date": appointment.availability.date,
            "start_time": appointment.availability.start_time,
            "end_time": appointment.availability.end_time,
            "appointment_type": appointment.appointment_type,
            "appointment_status": appointment.appointment_status,
            "appt_type": enum_name(AppointmentType, appointment.appointment_type, "APPOINTMENT"),
            "appt_status": enum_name(AppointmentStatus, appointment.appointment_status, "SCHEDULED"),
            "notes": appointment.notes,
            "base_fee": appointment.base_fee,
        })
    return data


def appointment_stats(appointments):
    total = len(appointments)
    return {
        "total": total,
        "completed": sum(1 for a in appointments if a.appointment_status == AppointmentStatus.COMPLETED.value),
        "upcoming": sum(1 for a in appointments if a.appointment_status in (AppointmentStatus.SCHEDULED.value, AppointmentStatus.CONFIRMED.value)),
        "cancelled": sum(1 for a in appointments if a.appointment_status == AppointmentStatus.CANCELLED.value),
    }


def patient_history_summary():
    patients = PatientProfile.objects.select_related("patient").filter(
        patient__is_active=True
    ).annotate(
        appointment_count=Count("fk_patient_appointment_patient_id")
    ).order_by("patient__first_name", "patient__last_name")

    data = []
    for patient in patients:
        data.append({
            "id": patient.id,
            "name": patient.patient.get_full_name(),
            "public_id": patient.patient.short_public_id,
            "email": patient.patient.email,
            "phone": patient.phone_number,
            "age": age_from_dob(patient.dob),
            "gender": enum_name(Gender, patient.gender, "N/A"),
            "blood_group": patient.blood_group or "-",
            "allergies": patient.allergies or "None",
            "conditions": patient.chronic_conditions or "-",
            "appointment_count": patient.appointment_count,
        })
    return data


def _parse_time(value):
    if hasattr(value, "hour"):
        return value
    return datetime.strptime(value, "%H:%M").time()


@transaction.atomic
def create_admin_appointment(*, patient_id, doctor_id, date, start_time, appointment_type, notes="", duration_minutes=30):
    doctor = DoctorProfile.objects.get(id=doctor_id)
    patient = PatientProfile.objects.get(id=patient_id)
    start = _parse_time(start_time)
    start_dt = datetime.combine(date, start)
    end = (start_dt + timedelta(minutes=int(duration_minutes or 30))).time()

    availability, _ = Availability.objects.select_for_update().get_or_create(
        doctor=doctor,
        date=date,
        start_time=start,
        defaults={
            "end_time": end,
            "is_available": True,
            "is_leave": False,
        }
    )

    if availability.is_leave or not availability.is_available:
        raise ValidationError("This doctor is not available for the selected slot.")

    if Appointment.objects.filter(availability=availability, is_active=True).exists():
        raise ValidationError("This slot is already booked.")

    appointment = Appointment.objects.create(
        patient=patient,
        doctor=doctor,
        availability=availability,
        appointment_type=int(appointment_type),
        appointment_status=AppointmentStatus.SCHEDULED.value,
        base_fee=doctor.consultation_fee or Decimal("0.00"),
        notes=notes,
    )
    availability.is_available = False
    availability.end_time = availability.end_time or end
    availability.save(update_fields=["is_available", "end_time", "updated_at"])
    return appointment


@transaction.atomic
def update_appointment_status(appointment_id, status_value):
    appointment = Appointment.objects.select_related("availability").select_for_update().get(id=appointment_id)
    appointment.appointment_status = int(status_value)
    appointment.save(update_fields=["appointment_status", "updated_at"])

    if appointment.appointment_status == AppointmentStatus.CANCELLED.value:
        appointment.availability.is_available = True
        appointment.availability.save(update_fields=["is_available", "updated_at"])

    return appointment


@transaction.atomic
def update_admin_appointment(*, appointment_id, appointment_type=None, notes=None, status_value=None):
    appointment = Appointment.objects.select_related("availability").select_for_update().get(id=appointment_id)

    if appointment_type is not None:
        appointment.appointment_type = int(appointment_type)
    if notes is not None:
        appointment.notes = notes
    if status_value is not None:
        appointment.appointment_status = int(status_value)

    appointment.save(update_fields=["appointment_type", "appointment_status", "notes", "updated_at"])

    if appointment.appointment_status == AppointmentStatus.CANCELLED.value:
        appointment.availability.is_available = True
        appointment.availability.save(update_fields=["is_available", "updated_at"])

    return appointment


@transaction.atomic
def delete_admin_appointment(appointment_id):
    appointment = Appointment.objects.select_related("availability").select_for_update().get(id=appointment_id)
    appointment.is_active = False
    appointment.appointment_status = AppointmentStatus.CANCELLED.value
    appointment.save(update_fields=["is_active", "appointment_status", "updated_at"])
    appointment.availability.is_available = True
    appointment.availability.save(update_fields=["is_available", "updated_at"])
    return appointment


def build_schedule_context(date=None, doctor_id=None):
    selected_date = date or localdate()
    week_start = selected_date - timedelta(days=selected_date.weekday())
    week_days = [week_start + timedelta(days=i) for i in range(7)]
    all_times = DOCTOR_TIME_SLOTS
    doctors = DoctorProfile.objects.select_related(
        "doctor", "specialization", "specialization__department"
    ).filter(doctor__is_active=True)

    if doctor_id:
        doctors = doctors.filter(id=doctor_id)

    doctors = list(doctors)
    appointments = get_admin_appointments(date=selected_date, doctor_id=doctor_id)

    schedule_lookup = {}
    for item in appointment_display_data(appointments):
        schedule_lookup.setdefault(item["doctor_id"], {})[item["start_time"]] = item

    # Doctors shown in "By Doctor"/"Grid" tabs always include every active doctor
    # so the admin can jump to any doctor's schedule from a single-doctor page.
    today_doctors = doctors
    today_lookup = schedule_lookup
    if doctor_id:
        today_doctors = list(DoctorProfile.objects.select_related(
            "doctor", "specialization", "specialization__department"
        ).filter(doctor__is_active=True))
        today_lookup = {}
        for item in appointment_display_data(get_admin_appointments(date=selected_date)):
            today_lookup.setdefault(item["doctor_id"], {})[item["start_time"]] = item

    weekly_counts = {}
    weekly_qs = get_admin_appointments(
        start_date=week_days[0],
        end_date=week_days[-1],
        doctor_id=doctor_id,
    )
    for day in week_days:
        weekly_counts[day] = {time_slot: {"count": 0} for time_slot in all_times}
    for appt in weekly_qs:
        weekly_counts.setdefault(appt.availability.date, {}).setdefault(
            appt.availability.start_time, {"count": 0}
        )["count"] += 1

    doctors_today = []
    for doctor in today_doctors:
        timeline = []
        for slot in all_times:
            appointment = today_lookup.get(doctor.id, {}).get(slot)
            timeline.append({
                "type": "appointment" if appointment else "free",
                "time": slot,
                "patient": appointment["patient_name"] if appointment else "",
                "badge": appointment["appt_status"].replace("_", " ").title() if appointment else "",
                "badge_class": "bg-primary",
            })
        doctors_today.append({
            "doctor": doctor,
            "timeline": timeline,
            "status": {
                "label": "Available" if any(t["type"] == "free" for t in timeline) else "Booked",
                "css": "success" if any(t["type"] == "free" for t in timeline) else "secondary",
            }
        })

    return {
        "today": localdate(),
        "selected_date": selected_date,
        "week_days": week_days,
        "all_times": all_times,
        "schedule_lookup": schedule_lookup,
        "weekly_schedule": weekly_counts,
        "doctors_today": doctors_today,
    }

def appointment_checkout(appointment):
    from decimal import Decimal

    base_fee = appointment.base_fee or Decimal("0.00")
    tax_amount = appointment.tax_amount or Decimal("0.00")

    # tax_rate is a percentage (e.g. 18.0 for 18%)
    # appointment.tax_amount is a monetary value, so we derive the rate
    if base_fee > 0:
        tax_rate = (tax_amount / base_fee * Decimal("100")).quantize(Decimal("0.01"))
    else:
        tax_rate = Decimal("0.00")

    invoice = invoice_services.create_invoice(
        patient=appointment.patient,
        appointment=appointment,
        subtotal=base_fee,
        tax_rate=tax_rate,
        discount_amount=appointment.discount_amount or Decimal("0.00"),
    )

    payment_payload = create_razorpay_order(invoice)
    return payment_payload

def is_doctor_available_today(doctor_id, date):
    """
    Returns True if the doctor is available on the given date, False otherwise.
    A doctor is considered unavailable if:
    - They are on leave (is_leave=True)
    - Or they have no available slots (is_available=True)
    """
    # 1️⃣ Check if doctor is on leave
    if Availability.objects.filter(
        doctor_id=doctor_id,
        date=date,
        is_leave=True
    ).exists():
        return False

    # 2️⃣ Check if there are available slots
    return Availability.objects.filter(
        doctor_id=doctor_id,
        date=date,
        is_available=True,
        is_leave=False
    ).exists()
