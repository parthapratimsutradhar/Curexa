import logging
from uuid import UUID

from django.views import View
from django.shortcuts import render, get_object_or_404
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from apps.core.utilities.permissions import IsPatient
from rest_framework.response import Response

from apps.accounts.services import patient_services
from apps.medistore.services import cart_services
from apps.orders.services import orders_services
from apps.core.utilities.jwt_authentication import JWTRequiredMixin
from apps.orders.models import Order
from apps.medistore.models import PrescriptionUpload
from apps.docbook.models import Prescription
from django.utils import timezone

logger = logging.getLogger(__name__)

class OrderListView(JWTRequiredMixin, View):
    def get(self, request):
        return render(request, "enduser/orders/order_list.html")
    
class OrderDetailsView(JWTRequiredMixin, View):
    def get(self, request, pk):
        patient = patient_services.get_patient(request.user.id)
        order = get_object_or_404(Order, pk=pk, patient=patient)
        items = order.fk_order_items_order_order_id.select_related("medicine")
        return render(request, "enduser/orders/order_detail.html", {"order": order, "order_items": items})


class CheckoutOrderAPIView(APIView):
    permission_classes = [IsAuthenticated, IsPatient]

    def post(self, request):
        if not hasattr(request.data, "get"):
            return Response({"success": False, "error": "A JSON object is required."}, status=400)
        patient = patient_services.get_patient(request.user.id)
        cart_items = cart_services.get_cart_item(patient)
        if not cart_items.exists():
            return Response({"success": False, "error": "Cart is empty."}, status=400)
        raw_address_id = request.data.get("address_id")
        try:
            address_id = UUID(str(raw_address_id or patient.id))
        except (TypeError, ValueError):
            return Response(
                {"success": False, "error": "Delivery address ID must be a UUID."},
                status=400,
            )
        address_profile = get_object_or_404(
            type(patient),
            pk=address_id,
            patient_id=request.user.id,
        )
        address_data = request.data.get("delivery_address") or {}
        if not isinstance(address_data, dict):
            return Response(
                {"success": False, "error": "Delivery address must be an object."},
                status=400,
            )
        address_field_limits = {
            "house_number": 100,
            "street": 255,
            "city": 100,
            "state": 100,
            "pin_code": 20,
            "country": 100,
        }
        address = {
            field: str(address_data.get(field, getattr(address_profile, field, "")) or "").strip()
            for field in address_field_limits
        }
        phone = str(request.data.get("delivery_phone", address_profile.phone_number or "")).strip()
        missing_fields = [
            label
            for field, label in (
                ("street", "street"),
                ("city", "city"),
                ("state", "state"),
                ("pin_code", "postal code"),
                ("country", "country"),
            )
            if not address[field]
        ]
        if missing_fields or not phone:
            required = ", ".join(missing_fields + (["contact phone"] if not phone else []))
            return Response(
                {"success": False, "error": "Complete the delivery address and contact phone: " + required + "."},
                status=400,
            )
        if len(phone) > 15:
            return Response(
                {"success": False, "error": "Contact phone must be 15 characters or fewer."},
                status=400,
            )
        if any(len(address[field]) > limit for field, limit in address_field_limits.items()):
            return Response(
                {"success": False, "error": "One or more delivery address fields are too long."},
                status=400,
            )
        address_lines = [
            address["house_number"],
            address["street"],
            ", ".join(value for value in (address["city"], address["state"]) if value),
            address["pin_code"],
            address["country"],
        ]
        delivery_address_snapshot = "\n".join(line for line in address_lines if line)
        raw_prescription_id = request.data.get("prescription_id")
        raw_doctor_prescription_id = request.data.get("doctor_prescription_id")
        if raw_prescription_id and raw_doctor_prescription_id:
            return Response(
                {"success": False, "error": "Select one prescription."},
                status=400,
            )

        prescription = None
        if raw_prescription_id:
            try:
                prescription_id = UUID(str(raw_prescription_id))
            except (TypeError, ValueError):
                return Response(
                    {"success": False, "error": "Prescription ID must be a UUID."},
                    status=400,
                )
            prescription = get_object_or_404(
                PrescriptionUpload,
                pk=prescription_id,
                patient=patient,
                is_active=True,
                status=PrescriptionUpload.Status.APPROVED,
            )

        doctor_prescription = None
        if raw_doctor_prescription_id:
            try:
                doctor_prescription_id = UUID(str(raw_doctor_prescription_id))
            except (TypeError, ValueError):
                return Response(
                    {"success": False, "error": "Doctor prescription ID must be a UUID."},
                    status=400,
                )
            doctor_prescription = get_object_or_404(
                Prescription,
                pk=doctor_prescription_id,
                patient=patient,
                is_active=True,
            )
            if (
                not doctor_prescription.valid_until
                or doctor_prescription.valid_until < timezone.localdate()
            ):
                return Response(
                    {"success": False, "error": "This doctor-issued prescription is expired or has no validity date."},
                    status=400,
                )

        if any(item.medicine.is_prescription_required for item in cart_items.select_related("medicine")) and not (
            prescription or doctor_prescription
        ):
            return Response(
                {"success": False, "error": "Attach a prescription before checking out."},
                status=400,
            )

        try:
            payment_payload = orders_services.checkout_cart(
                patient,
                cart_items,
                prescription=prescription,
                doctor_prescription=doctor_prescription,
                delivery_address_snapshot=delivery_address_snapshot,
                delivery_phone_snapshot=phone,
            )

            return Response({
                "success": True,
                "data": {
                    "payment": payment_payload,
                    "customer_name": patient.patient.get_full_name(),
                    "customer_email": patient.patient.email
                }
            })

        except ValueError as ve:
            return Response({"success": False, "error": str(ve)}, status=400)
        except Exception:
            logger.exception("Checkout failed for patient %s", request.user.id)
            return Response({"success": False, "error": "Checkout failed"}, status=500)