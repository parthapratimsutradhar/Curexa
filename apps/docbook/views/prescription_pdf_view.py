from io import BytesIO

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.html import escape
from rest_framework.permissions import IsAuthenticated
from apps.core.utilities.permissions import IsPatient
from rest_framework.views import APIView
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.accounts.services.patient_services import get_patient
from apps.docbook.models import Prescription


class PatientPrescriptionPDFView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def get(self, request, pk):
        patient = get_patient(request.user.id)
        prescription = get_object_or_404(
            Prescription.objects.select_related(
                "patient__patient",
                "doctor__doctor",
                "appointment__availability",
            ).prefetch_related(
                "fk_prescription_prescriptionitems_prescription_id__medicine",
            ),
            pk=pk,
            patient=patient,
            is_active=True,
        )

        buffer = BytesIO()
        document = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=18 * mm,
            leftMargin=18 * mm,
            topMargin=18 * mm,
            bottomMargin=18 * mm,
            title=f"Curexa Prescription {prescription.id}",
        )
        styles = getSampleStyleSheet()
        body = styles["BodyText"]
        story = [
            Paragraph("Curexa Healthcare", styles["Title"]),
            Paragraph("Doctor-issued prescription", styles["Heading2"]),
            Spacer(1, 5 * mm),
            Paragraph(f"Patient: {escape(patient.patient.get_full_name())}", body),
            Paragraph(f"Doctor: {escape(prescription.doctor.doctor.get_full_name())}", body),
            Paragraph(
                f"Issued: {timezone.localtime(prescription.created_at):%d %b %Y}",
                body,
            ),
            Paragraph(
                "Valid until: " + (
                    prescription.valid_until.strftime("%d %b %Y")
                    if prescription.valid_until
                    else "Not specified"
                ),
                body,
            ),
            Spacer(1, 5 * mm),
        ]

        rows = [[
            Paragraph("Medicine", body),
            Paragraph("Dosage / frequency", body),
            Paragraph("Duration", body),
            Paragraph("Instructions", body),
        ]]
        for item in prescription.fk_prescription_prescriptionitems_prescription_id.all():
            rows.append([
                Paragraph(escape(item.medicine.name), body),
                Paragraph(escape(item.dosage or ""), body),
                Paragraph(escape(item.duration or ""), body),
                Paragraph(escape(item.notes or ""), body),
            ])
        if len(rows) == 1:
            rows.append([Paragraph("No medicines listed", body), "", "", ""])
        table = Table(rows, colWidths=[45 * mm, 42 * mm, 30 * mm, 57 * mm], repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.lightgrey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.extend([table, Spacer(1, 5 * mm)])
        if prescription.notes:
            story.extend([
                Paragraph("Doctor notes", styles["Heading3"]),
                Paragraph(escape(prescription.notes).replace("\n", "<br/>"), body),
            ])
        document.build(story)

        response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
        response["Content-Disposition"] = (
            f'attachment; filename="Curexa-prescription-{prescription.id}.pdf"'
        )
        response["Cache-Control"] = "private, no-store"
        return response
