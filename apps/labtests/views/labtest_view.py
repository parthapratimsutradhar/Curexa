from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from apps.accounts.services.patient_services import get_patient
from apps.core.utilities.jwt_authentication import JWTRequiredMixin
from apps.labtests.models import LabTestReport


class LabTestsCatalogView(View):
    def get(self, request):
        return render(request, "enduser/labtests/lab_test_catalog.html")


class TestBookingModalView(View):
    def get(self, request):
        return redirect("labtests_catalog")


class LabTestHistoryView(JWTRequiredMixin, View):
    def get(self, request):
        return render(request, "enduser/labtests/lab_test_history.html")


class LabTestReportView(JWTRequiredMixin, View):
    def get(self, request, booking_group):
        patient = get_patient(request.user.id)
        report = get_object_or_404(
            LabTestReport.objects.select_related("booking"),
            booking__booking_group=booking_group,
            booking__patient=patient,
        )
        return FileResponse(
            report.file.open("rb"),
            as_attachment=True,
            filename=f"lab-report-{booking_group}.pdf",
            content_type="application/pdf",
        )
