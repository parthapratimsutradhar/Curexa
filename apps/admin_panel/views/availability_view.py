from django.shortcuts import render
from django.views import View
from apps.docbook.services import appointment_services, availability_services
from apps.doctors.services import department_services
from apps.doctors.services import doctor_services
from apps.core.utilities.decorators import admin_required
from apps.core.constants.default_values import DOCTOR_TIME_SLOTS
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.dateparse import parse_time
from django.http import JsonResponse
from django.core.exceptions import ValidationError
import json


@admin_required(login_url="/admin/login/")
class DoctorsSchedulesView(View):
    def get(self, request):
        selected_date = parse_date(request.GET.get("date", "")) or timezone.localdate()
        # ---------------------------
        # KPIs
        # ---------------------------
        todays_appointments = appointment_services.todays_appointments_count_for_all_doctors()
        doctor_on_duty = availability_services.today_active_doctors_count()
        available_time_slots = availability_services.today_doctor_available_slots()
        emergency_cases = appointment_services.todays_emergency_appointments_count()

        # ---------------------------
        # Filters & Types
        # ---------------------------
        departments = department_services.get_all_departments()
        appointment_types_status = appointment_services.get_all_appointment_types_status()

        doctors = doctor_services.get_all_doctors()
        schedule_context = appointment_services.build_schedule_context(selected_date)
        # ---------------------------
        # Context
        # ---------------------------
        context = {
            "todays_appointments": todays_appointments,
            "doctor_on_duty": doctor_on_duty,
            "available_time_slots": available_time_slots,
            "emergency_cases": emergency_cases,
            "doctors": doctors,
            "all_doctors": doctors,
            "departments": departments,            
            "appointment_types": appointment_types_status["types"],
            "appointment_status": appointment_types_status["statuses"],
            "time_slots": DOCTOR_TIME_SLOTS,
            **schedule_context,
        }

        return render(request, "admin/doctors/doctor_schedules.html", context)


    
     

@admin_required(login_url="/admin/login/")
class DoctorSchedulesView(View):
    def get(self, request, pk):
        selected_date = parse_date(request.GET.get("date", "")) or timezone.localdate()
        doctor = doctor_services.get_doctor_by_id(pk)

        departments = department_services.get_all_departments()
        appointment_types_status = appointment_services.get_all_appointment_types_status()

        doctors = doctor_services.get_all_doctors().filter(id=pk)
        schedule_context = appointment_services.build_schedule_context(
            selected_date, doctor_id=pk
        )

        context = {
            "doctor": doctor,
            "doctors": doctors,
            "all_doctors": doctor_services.get_all_doctors(),
            "departments": departments,
            "appointment_types": appointment_types_status["types"],
            "appointment_status": appointment_types_status["statuses"],
            "time_slots": DOCTOR_TIME_SLOTS,
            **schedule_context,
        }

        return render(request, "admin/doctors/doctor_schedules.html", context)


@admin_required(login_url="/admin/login/")
class AdminScheduleDataAPIView(View):
    def get(self, request):
        selected_date = parse_date(request.GET.get("date", "")) or timezone.localdate()
        doctor_id = request.GET.get("doctor") or None

        slots = availability_services.get_availability_slots(
            doctor_id=doctor_id,
            date=selected_date,
        )
        appointments = appointment_services.get_admin_appointments(
            doctor_id=doctor_id,
            date=selected_date,
        )

        return JsonResponse({
            "date": selected_date.isoformat(),
            "slots": availability_services.availability_display_data(slots),
            "appointments": appointment_services.appointment_display_data(appointments),
        })


@admin_required(login_url="/admin/login/")
class AdminAvailabilitySlotAPIView(View):
    def post(self, request):
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
            doctor = doctor_services.get_doctor_by_id(data.get("doctor"))
            slot = availability_services.create_availability(
                doctor=doctor,
                date=parse_date(data.get("date", "")),
                start_time=parse_time(data.get("start_time", "")),
                end_time=parse_time(data.get("end_time", "")),
            )
            return JsonResponse({
                "success": True,
                "slot": availability_services.availability_display_data([slot])[0],
            }, status=201)
        except Exception as exc:
            return JsonResponse({"success": False, "message": str(exc)}, status=400)

    def put(self, request, pk):
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
            slot = availability_services.update_availability_slot(
                availability_id=pk,
                date=parse_date(data.get("date", "")),
                start_time=parse_time(data.get("start_time", "")),
                end_time=parse_time(data.get("end_time", "")),
                is_available=bool(data.get("is_available", True)),
            )
            return JsonResponse({
                "success": True,
                "slot": availability_services.availability_display_data([slot])[0],
            })
        except Exception as exc:
            return JsonResponse({"success": False, "message": str(exc)}, status=400)

    def delete(self, request, pk):
        try:
            availability_services.delete_availability_slot(pk)
            return JsonResponse({"success": True})
        except Exception as exc:
            return JsonResponse({"success": False, "message": str(exc)}, status=400)
