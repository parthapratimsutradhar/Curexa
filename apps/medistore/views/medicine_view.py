from django.views import View
from django.shortcuts import render
from apps.medistore.services import medicine_services
from apps.medistore.models import Medicine
from apps.medistore.models.category_model import Category
from apps.medistore.models.inventory_model import Inventory
from rest_framework.generics import ListAPIView
from apps.medistore.serializers.medicine_serializers import MedicineListSerializer
from rest_framework.permissions import AllowAny
from django.db.models import F, Case, When, Value, CharField, Q
from rest_framework.filters import SearchFilter, OrderingFilter
from rest_framework.pagination import PageNumberPagination
from decimal import Decimal, InvalidOperation
from uuid import UUID
from rest_framework.exceptions import ValidationError

class MedicineListView(View):
    def get(self, request):
        categories = Category.objects.filter(is_active=True).order_by("name")
        return render(
            request,
            "enduser/medistore/medicine_products_catalog.html",
            {"categories": categories},
        )
    
class MedicineDetailsView(View):
    def get(self, request):
        medicine_id = request.GET.get("id")
        medicine = medicine_services.get_medicine_details_id(medicine_id)
        safety_info = medicine.safety_info if isinstance(medicine.safety_info, dict) else {}
        safety_labels = (
            ("pregnancy", "Pregnancy"),
            ("breastfeeding", "Breastfeeding"),
            ("liver_disease", "Liver disease"),
            ("alcohol", "Alcohol"),
        )
        safety_items = []
        for key, label in safety_labels:
            value = safety_info.get(key)
            if not value:
                continue
            details = value if isinstance(value, dict) else {"note": value}
            status = details.get("status", "")
            safety_items.append({
                "label": label,
                "status": status.lower() if status in ("safe", "caution", "avoid") else "",
                "note": details.get("note", ""),
            })
        try:
            stock_quantity = medicine.inventory.quantity
        except Inventory.DoesNotExist:
            stock_quantity = 0
        return render(
            request,
            "enduser/medistore/medicine_detail.html",
            {
                "medicine": medicine,
                "stock_quantity": stock_quantity,
                "safety_items": safety_items,
            },
        )


class MedicinePagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 200
    page_query_param = "page"


class MedicineListAPIView(ListAPIView):
    serializer_class = MedicineListSerializer
    pagination_class = MedicinePagination   # ✅ added
    filter_backends = [SearchFilter, OrderingFilter]

    search_fields = [
        "name",
        "SKU",
        "salt_composition",
        "manufacturer",
        "category__name",
        "category__slug"
    ]
    ordering_fields = ["retail_price", "name", "created_at"]
    permission_classes = [AllowAny]
    ordering = ["-created_at"]

    def get_queryset(self):
        queryset = (
            Medicine.objects
            .select_related("category", "inventory")
            .filter(is_active=True)
            .annotate(
                stock_status=Case(
                    When(
                        inventory__quantity__gt=F("inventory__stock_alert_level"),
                        then=Value("IN_STOCK")
                    ),
                    When(
                        inventory__quantity__gt=0,
                        inventory__quantity__lte=F("inventory__stock_alert_level"),
                        then=Value("LOW_STOCK")
                    ),
                    default=Value("OUT_OF_STOCK"),
                    output_field=CharField()
                )
            )
        )
        
        params = self.request.query_params

        if params.get("category"):
            try:
                category_id = UUID(params["category"])
            except (TypeError, ValueError):
                raise ValidationError({"category": "Category must be a UUID."})
            queryset = queryset.filter(category_id=category_id)
            
        if params.get("generic"):
            if params["generic"] not in ("true", "false"):
                raise ValidationError({"generic": "Generic filter must be true or false."})
            queryset = queryset.filter(is_generic=params["generic"] == "true")

        if params.get("slug"):
            queryset = queryset.filter(category__slug=params["slug"])

        try:
            min_price = Decimal(params["min_price"]) if params.get("min_price") else None
            max_price = Decimal(params["max_price"]) if params.get("max_price") else None
        except InvalidOperation:
            raise ValidationError({"price": "Price filters must be valid numbers."})
        if (min_price is not None and (not min_price.is_finite() or min_price < 0)) or (
            max_price is not None and (not max_price.is_finite() or max_price < 0)
        ):
            raise ValidationError({"price": "Price filters must be finite and non-negative."})
        if min_price is not None and max_price is not None and min_price > max_price:
            raise ValidationError({"price": "Minimum price cannot exceed maximum price."})
        if min_price is not None:
            queryset = queryset.filter(retail_price__gte=min_price)
        if max_price is not None:
            queryset = queryset.filter(retail_price__lte=max_price)


        if params.get("dosage_form"):
            try:
                dosage_form = int(params["dosage_form"])
            except (TypeError, ValueError):
                raise ValidationError({"dosage_form": "Dosage form must be an integer."})
            if dosage_form not in dict(Medicine._meta.get_field("dosage_form").choices):
                raise ValidationError({"dosage_form": "Unknown dosage form."})
            queryset = queryset.filter(dosage_form=dosage_form)

        if params.get("age_group"):
            try:
                age_group = int(params["age_group"])
            except (TypeError, ValueError):
                raise ValidationError({"age_group": "Age group must be an integer."})
            if age_group not in dict(Medicine._meta.get_field("age_group").choices):
                raise ValidationError({"age_group": "Unknown age group."})
            queryset = queryset.filter(age_group=age_group)

        if params.get("prescription_required") in ["true", "false"]:
            queryset = queryset.filter(
                is_prescription_required=params["prescription_required"] == "true"
            )
            
        if params.get("stock_status"):
            status = params["stock_status"]

            if status == "IN_STOCK":
                queryset = queryset.filter(
                    inventory__quantity__gt=F("inventory__stock_alert_level")
                )
            elif status == "LOW_STOCK":
                queryset = queryset.filter(
                    inventory__quantity__gt=0,
                    inventory__quantity__lte=F("inventory__stock_alert_level")
                )
            elif status == "OUT_OF_STOCK":
                queryset = queryset.filter(Q(inventory__quantity__lte=0) | Q(inventory__isnull=True))
            else:
                raise ValidationError({"stock_status": "Unknown stock status."})

        return queryset
