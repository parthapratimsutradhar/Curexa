import logging
from uuid import UUID

from django.views import View
from django.shortcuts import render, get_object_or_404
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.services import patient_services
from apps.medistore.services import cart_services
from apps.orders.services import orders_services
from apps.core.utilities.jwt_authentication import JWTRequiredMixin
from apps.orders.models import Order
from apps.medistore.models import PrescriptionUpload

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
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not hasattr(request.data, "get"):
            return Response({"success": False, "error": "A JSON object is required."}, status=400)
        patient = patient_services.get_patient(request.user.id)
        cart_items = cart_services.get_cart_item(patient)
        raw_prescription_id = request.data.get("prescription_id")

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
            )

        if not cart_items.exists():
            return Response({"success": False, "error": "Cart is empty."}, status=400)
        if any(item.medicine.is_prescription_required for item in cart_items.select_related("medicine")) and not prescription:
            return Response(
                {"success": False, "error": "Attach a prescription before checking out."},
                status=400,
            )

        try:
            payment_payload = orders_services.checkout_cart(patient, cart_items, prescription=prescription)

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