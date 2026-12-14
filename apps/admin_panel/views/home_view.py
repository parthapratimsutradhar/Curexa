from django.views import View
from django.shortcuts import render
from apps.core.utilities.decorators import admin_required
from django.db.models import Count, F, Sum
from django.utils import timezone
from datetime import timedelta

from apps.accounts.models import PatientProfile
from apps.docbook.models import Appointment
from apps.doctors.models import DoctorProfile
from apps.orders.models import Invoice, Order
from apps.medistore.models import Medicine, Inventory
from apps.core.constants.default_values import AppointmentStatus, OrderStatus

@admin_required(login_url="/admin/login/")
class AdminDashboardView(View):
    def get(self, request):
        today = timezone.localdate()
        month_start = today.replace(day=1)
        month_end = (month_start + timedelta(days=32)).replace(day=1)

        todays_appointments = Appointment.objects.filter(
            is_active=True,
            availability__date=today,
        )
        completed_status = AppointmentStatus.COMPLETED.value
        cancelled_status = AppointmentStatus.CANCELLED.value
        patients = PatientProfile.objects.filter(patient__is_active=True)
        doctors = DoctorProfile.objects.filter(doctor__is_active=True)
        paid_invoices = Invoice.objects.filter(is_paid=True)
        pending_tasks = (
            Appointment.objects.filter(
                is_active=True,
                appointment_status__in=[
                    AppointmentStatus.SCHEDULED.value,
                    AppointmentStatus.CONFIRMED.value,
                ],
            ).count()
            + Order.objects.filter(
                is_active=True,
                order_status=OrderStatus.PROCESSING.value,
            ).count()
        )

        monthly_revenue = paid_invoices.filter(
            issued_at__date__gte=month_start,
            issued_at__date__lt=month_end,
        ).aggregate(total=Sum("total_amount"))["total"] or 0

        low_stock = Inventory.objects.filter(
            is_active=True,
            quantity__lte=F("stock_alert_level"),
        ).count()

        recent_patients = patients.select_related("patient").order_by("-patient__created_at")[:5]
        todays_schedule = todays_appointments.select_related(
            "patient__patient",
            "doctor__doctor",
            "availability",
        ).order_by("availability__start_time")[:8]

        revenue_labels = []
        revenue_values = []
        for offset in range(11, -1, -1):
            year = today.year
            month = today.month - offset
            while month <= 0:
                month += 12
                year -= 1
            start = today.replace(year=year, month=month, day=1)
            end = (start + timedelta(days=32)).replace(day=1)
            total = paid_invoices.filter(
                issued_at__date__gte=start,
                issued_at__date__lt=end,
            ).aggregate(total=Sum("total_amount"))["total"] or 0
            revenue_labels.append(start.strftime("%b"))
            revenue_values.append(float(total))

        trend_labels = []
        trend_values = []
        for offset in range(6, -1, -1):
            day = today - timedelta(days=offset)
            trend_labels.append(day.strftime("%a"))
            trend_values.append(
                Appointment.objects.filter(
                    is_active=True,
                    availability__date=day,
                ).count()
            )

        doctor_counts = list(
            todays_appointments.values(
                "doctor__doctor__first_name",
                "doctor__doctor__last_name",
            ).annotate(total=Count("id")).order_by("-total")[:6]
        )
        doctor_labels = [
            "Dr. {} {}".format(row["doctor__doctor__first_name"] or "", row["doctor__doctor__last_name"] or "").strip()
            for row in doctor_counts
        ]
        doctor_values = [row["total"] for row in doctor_counts]

        medicine_categories = list(
            Medicine.objects.filter(is_active=True)
            .values("category__name")
            .annotate(total=Count("id"))
            .order_by("-total")[:6]
        )
        category_labels = [row["category__name"] or "Uncategorized" for row in medicine_categories]
        category_values = [row["total"] for row in medicine_categories]

        context = {
            "user": request.user,
            "dashboard": {
                "todays_appointments": todays_appointments.count(),
                "completed_appointments": todays_appointments.filter(
                    appointment_status=completed_status,
                ).count(),
                "cancelled_appointments": todays_appointments.filter(
                    appointment_status=cancelled_status,
                ).count(),
                "total_patients": patients.count(),
                "monthly_revenue": monthly_revenue,
                "pending_tasks": pending_tasks,
                "total_doctors": doctors.count(),
                "low_stock": low_stock,
            },
            "recent_patients": recent_patients,
            "todays_schedule": todays_schedule,
            "revenue_labels": revenue_labels,
            "revenue_values": revenue_values,
            "trend_labels": trend_labels,
            "trend_values": trend_values,
            "doctor_labels": doctor_labels,
            "doctor_values": doctor_values,
            "category_labels": category_labels,
            "category_values": category_values,
        }
        return render(request, "admin/dashboard/dasboard.html", context)