from django.views import View
from django.shortcuts import render, redirect
from django.contrib import messages
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_time
from django.core.exceptions import ValidationError
from apps.core.utilities.decorators import admin_required
from apps.core.constants.default_values import AppointmentStatus, AppointmentType
from apps.docbook.services import appointment_services
from apps.doctors.services import doctor_services
from apps.accounts.services import patient_services
import json

@admin_required(login_url="/admin/login/")
class AppointmentListView(View):
    def get(self, request):
        selected_date = parse_date(request.GET.get("date", "")) or timezone.localdate()
        appointments = list(appointment_services.get_admin_appointments(
            date=selected_date,
            doctor_id=request.GET.get("doctor") or None,
            status=request.GET.get("status") or None,
            search=request.GET.get("search") or None,
        ))
        context = {
            "selected_date": selected_date,
            "appointments": appointment_services.appointment_display_data(appointments),
            "stats": appointment_services.appointment_stats(appointments),
            "doctors": doctor_services.get_all_doctors(),
            "appointment_status": appointment_services.get_all_appointment_types_status()["statuses"],
        }
        return render(request, "admin/appoinments/todays_appoinments.html", context)


@admin_required(login_url="/admin/login/")
class AppointmentAddView(View):
    def get(self, request):
        doctors = doctor_services.doctor_list()
        selected_doctor_id = request.GET.get("doctor", "")
        if not any(str(doctor["id"]) == selected_doctor_id for doctor in doctors):
            selected_doctor_id = ""

        context = {
            "patients": patient_services.all_patients(),
            "doctors": doctors,
            "selected_doctor_id": selected_doctor_id,
            "appointment_types": appointment_services.get_all_appointment_types_status()["types"],
        }
        return render(request, "admin/appoinments/appoinment_book.html", context)

    def post(self, request):
        try:
            date = parse_date(request.POST.get("appointment_date", ""))
            if not date:
                raise ValidationError("Please select a valid appointment date.")

            start_time = parse_time(request.POST.get("appointment_time", ""))
            if not start_time:
                raise ValidationError("Please select an appointment time.")
            if start_time.minute not in (0, 30) or start_time.second or start_time.microsecond:
                raise ValidationError("Choose an appointment time on a 30-minute interval.")

            today = timezone.localdate()
            if date < today:
                raise ValidationError("Appointments cannot be booked in the past.")
            if date == today and start_time <= timezone.localtime().replace(tzinfo=None).time():
                raise ValidationError("Please select a future time for today.")

            try:
                duration_minutes = int(request.POST.get("duration") or 30)
            except (TypeError, ValueError) as exc:
                raise ValidationError("Please select a valid appointment duration.") from exc

            if duration_minutes not in (15, 30, 45, 60):
                raise ValidationError("Please select a valid appointment duration.")
            if start_time.hour * 60 + start_time.minute + duration_minutes > 24 * 60:
                raise ValidationError("The appointment duration cannot extend past midnight.")

            patient_id = request.POST.get("patient")
            doctor_id = request.POST.get("doctor")
            if not patient_id or not doctor_id:
                raise ValidationError("Please select both a patient and a doctor.")

            appointment_services.create_admin_appointment(
                patient_id=patient_id,
                doctor_id=doctor_id,
                date=date,
                start_time=start_time,
                appointment_type=request.POST.get("appointment_type") or AppointmentType.CONSULTATION.value,
                notes=request.POST.get("notes", ""),
                duration_minutes=duration_minutes,
            )
            messages.success(request, "Appointment booked successfully.")
            return redirect("appointment_list")
        except Exception as exc:
            messages.error(request, str(exc))
            return self.get(request)


@admin_required(login_url="/admin/login/")
class AppointmentHistoryView(View):
    def get(self, request):
        appointments = list(appointment_services.get_admin_appointments(
            patient_id=request.GET.get("patient") or None,
            status=request.GET.get("status") or None,
            search=request.GET.get("search") or None,
        ))
        context = {
            "patients": appointment_services.patient_history_summary(),
            "appointments": appointment_services.appointment_display_data(appointments),
            "stats": appointment_services.appointment_stats(appointments),
        }
        return render(request, "admin/appoinments/appointment_history.html", context)


@admin_required(login_url="/admin/login/")
class AppointmentStatusUpdateView(View):
    def post(self, request, pk):
        try:
            appointment = appointment_services.update_appointment_status(
                pk,
                request.POST.get("status")
            )
            return JsonResponse({
                "success": True,
                "status": appointment.appointment_status,
                "message": "Appointment updated successfully",
            })
        except Exception as exc:
            return JsonResponse({
                "success": False,
                "message": str(exc),
            }, status=400)


@admin_required(login_url="/admin/login/")
class AdminAppointmentDataAPIView(View):
    def get(self, request):
        selected_date = parse_date(request.GET.get("date", "")) if request.GET.get("date") else None
        appointments = list(appointment_services.get_admin_appointments(
            date=selected_date,
            doctor_id=request.GET.get("doctor") or None,
            patient_id=request.GET.get("patient") or None,
            status=request.GET.get("status") or None,
            search=request.GET.get("search") or None,
        ))
        return JsonResponse({
            "appointments": appointment_services.appointment_display_data(appointments),
            "stats": appointment_services.appointment_stats(appointments),
        })


@admin_required(login_url="/admin/login/")
class AdminAppointmentDetailAPIView(View):
    def put(self, request, pk):
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
            appointment = appointment_services.update_admin_appointment(
                appointment_id=pk,
                appointment_type=data.get("appointment_type"),
                notes=data.get("notes"),
                status_value=data.get("appointment_status"),
            )
            return JsonResponse({
                "success": True,
                "appointment": appointment_services.appointment_display_data([appointment])[0],
            })
        except Exception as exc:
            return JsonResponse({"success": False, "message": str(exc)}, status=400)

    def delete(self, request, pk):
        try:
            appointment_services.delete_admin_appointment(pk)
            return JsonResponse({"success": True})
        except Exception as exc:
            return JsonResponse({"success": False, "message": str(exc)}, status=400)
