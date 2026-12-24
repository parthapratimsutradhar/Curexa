from django.views import View
from django.shortcuts import render, redirect
from django.db.models import Count, Prefetch
from django.utils.text import slugify
from django.contrib import messages
from django.db import transaction

from apps.medistore.models.category_model import Category
from apps.medistore.models.medicines_model import Medicine
from apps.medistore.models.inventory_model import Inventory
from apps.medistore.models.inventorylog_model import InventoryLog
from apps.core.constants.default_values import InventoryAction
from apps.core.utilities.decorators import admin_required

@admin_required(login_url="/admin/login/")
class CategoryListView(View):
    def get(self, request):
        categories = (
            Category.objects
            .filter(is_active=True)
            .annotate(medicine_count=Count("fk_category_medicines_category_id"))
            .order_by("name")
        )
        context = {
            "categories": categories,
            "total_categories": categories.count(),
            "medicines_categorized": Medicine.objects.exclude(category=None).count(),
            "empty_categories": categories.filter(medicine_count=0).count(),
        }
        return render(request, "admin/catagories/catagories_list.html", context)

    def post(self, request):
        action = request.POST.get("action")

        if action == "delete":
            category_id = request.POST.get("category_id")
            category = Category.objects.filter(id=category_id).first()
            if category:
                category.is_active = False
                category.save(update_fields=["is_active", "updated_at"])
                messages.success(request, "Category deleted.")
            return redirect("category_list")

        name = (request.POST.get("name") or "").strip()
        description = (request.POST.get("description") or "").strip()
        if not name:
            messages.error(request, "Category name is required.")
            return redirect("category_list")

        if action == "update":
            category = Category.objects.filter(id=request.POST.get("category_id")).first()
            if not category:
                messages.error(request, "Category not found.")
                return redirect("category_list")
            category.name = name
            category.description = description
            category.slug = slugify(name)
            category.save()
            messages.success(request, "Category updated.")
            return redirect("category_list")

        base_slug = slugify(name)
        slug = base_slug
        counter = 2
        while Category.objects.filter(slug=slug).exists():
            slug = f"{base_slug}-{counter}"
            counter += 1

        Category.objects.create(
            name=name,
            slug=slug,
            description=description,
            is_active=True,
        )
        messages.success(request, "Category added.")
        return redirect("category_list")
    
@admin_required(login_url="/admin/login/")
class InventoryListView(View):
    def get(self, request):
        inventories = (
            Inventory.objects
            .select_related("medicine", "medicine__category")
            .prefetch_related(
                Prefetch(
                    "medicine__fk_inventory_logs_medicine_medicine_id",
                    queryset=(
                        InventoryLog.objects
                        .select_related("performed_by")
                        .order_by("-timestamp")
                    ),
                    to_attr="inventory_logs",
                )
            )
            .filter(medicine__is_active=True)
        )
        total_medicines = inventories.count()
        in_stock = inventories.filter(quantity__gt=0).exclude(quantity__lte=0).count()
        low_stock = inventories.filter(quantity__gt=0, quantity__lte=0).count()
        low_stock = sum(
            1 for inventory in inventories
            if 0 < inventory.quantity <= inventory.stock_alert_level
        )
        out_of_stock = inventories.filter(quantity=0).count()
        categories = Category.objects.filter(is_active=True).order_by("name")
        logs = (
            InventoryLog.objects
            .select_related("medicine", "performed_by")
            .order_by("-timestamp")[:50]
        )
        context = {
            "inventories": inventories,
            "categories": categories,
            "inventory_logs": logs,
            "total_medicines": total_medicines,
            "in_stock": in_stock - low_stock,
            "low_stock": low_stock,
            "out_of_stock": out_of_stock,
        }
        return render(request, "admin/medicens/medicens_inventory.html", context)

    def post(self, request):
        medicine_id = request.POST.get("medicine")
        adjustment_type = request.POST.get("adjustment_type")
        quantity = int(request.POST.get("quantity") or 0)

        if quantity < 0:
            messages.error(request, "Quantity must be zero or greater.")
            return redirect("inventory_list")

        inventory = (
            Inventory.objects
            .select_related("medicine")
            .filter(medicine_id=medicine_id)
            .first()
        )
        if not inventory:
            messages.error(request, "Inventory record not found.")
            return redirect("inventory_list")

        previous_quantity = inventory.quantity
        if adjustment_type == "add":
            inventory.quantity += quantity
            action = InventoryAction.ADDED
        elif adjustment_type == "remove":
            if quantity > inventory.quantity:
                messages.error(request, "Cannot remove more stock than available.")
                return redirect("inventory_list")
            inventory.quantity -= quantity
            action = InventoryAction.REMOVED
        else:
            inventory.quantity = quantity
            action = InventoryAction.ADDED

        with transaction.atomic():
            inventory.save(update_fields=["quantity", "updated_at"])
            InventoryLog.objects.create(
                medicine=inventory.medicine,
                quantity_change=abs(inventory.quantity - previous_quantity),
                action=action.value,
                performed_by=request.user,
            )

        messages.success(request, "Stock adjustment saved.")
        return redirect("inventory_list")