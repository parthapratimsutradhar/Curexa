from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from django.views import View

from apps.core.constants.default_values import TestBookingStatus
from apps.core.utilities.decorators import admin_required
from apps.labtests.models import MedicalTest, TestBooking, TestCategory


def labtest_context():
    return {
        "total_tests": MedicalTest.objects.filter(is_active=True).count(),
        "active_categories": TestCategory.objects.filter(is_active=True).count(),
        "total_bookings": TestBooking.objects.count(),
        "booking_revenue": TestBooking.objects.exclude(
            status=TestBookingStatus.CANCELLED.value
        ).aggregate(total=Sum("total_price"))["total"] or Decimal("0"),
    }


@admin_required(login_url="/admin/login/")
class LabTestCatalogView(View):
    def get(self, request):
        search = (request.GET.get("search") or "").strip()
        category_id = request.GET.get("category") or ""

        tests = (
            MedicalTest.objects.select_related("category")
            .filter(is_active=True)
            .order_by("category__name", "name")
        )
        if search:
            tests = tests.filter(name__icontains=search)
        if category_id:
            tests = tests.filter(category_id=category_id)

        context = labtest_context()
        context.update({
            "tests": tests,
            "categories": TestCategory.objects.filter(is_active=True).order_by("name"),
            "search": search,
            "selected_category": category_id,
        })
        return render(request, "admin/labtests/labtest_catalog.html", context)

    def post(self, request):
        action = request.POST.get("action")
        if action == "delete":
            test = get_object_or_404(MedicalTest, id=request.POST.get("test_id"))
            test.is_active = False
            test.save(update_fields=["is_active", "updated_at"])
            messages.success(request, "Lab test removed from the active catalog.")
            return redirect("labtest_catalog")

        name = (request.POST.get("name") or "").strip()
        category_id = request.POST.get("category") or ""
        price_value = (request.POST.get("price") or "").strip()
        category = TestCategory.objects.filter(id=category_id, is_active=True).first()

        if not name:
            messages.error(request, "Test name is required.")
            return redirect("labtest_catalog")
        if not category:
            messages.error(request, "Please select a valid test category.")
            return redirect("labtest_catalog")

        try:
            price = Decimal(price_value)
            if price < 0:
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            messages.error(request, "Please enter a valid price.")
            return redirect("labtest_catalog")

        if action == "update":
            test = get_object_or_404(MedicalTest, id=request.POST.get("test_id"))
            test.name = name
            test.category = category
            test.price = price
            test.save(update_fields=["name", "category", "price", "updated_at"])
            messages.success(request, "Lab test updated successfully.")
        else:
            MedicalTest.objects.create(
                name=name,
                category=category,
                price=price,
                is_active=True,
            )
            messages.success(request, "Lab test added successfully.")
        return redirect("labtest_catalog")


# Backward-compatible name for the existing admin URL.
LabTestManagementView = LabTestCatalogView


@admin_required(login_url="/admin/login/")
class LabTestCategoryView(View):
    def get(self, request):
        search = (request.GET.get("search") or "").strip()
        categories = (
            TestCategory.objects.filter(is_active=True)
            .annotate(test_count=Count("lab_tests", filter=Q(lab_tests__is_active=True)))
            .order_by("name")
        )
        if search:
            categories = categories.filter(
                Q(name__icontains=search) | Q(description__icontains=search)
            )

        context = labtest_context()
        context.update({"categories": categories, "search": search})
        return render(request, "admin/labtests/labtest_categories.html", context)

    def post(self, request):
        action = request.POST.get("action")
        category_id = request.POST.get("category_id")

        if action == "delete":
            category = get_object_or_404(TestCategory, id=category_id)
            category.is_active = False
            category.save(update_fields=["is_active", "updated_at"])
            messages.success(request, "Lab test category removed from active choices.")
            return redirect("labtest_categories")

        name = (request.POST.get("category_name") or "").strip()
        description = (request.POST.get("category_description") or "").strip()
        if not name:
            messages.error(request, "Category name is required.")
            return redirect("labtest_categories")

        if action == "update":
            category = get_object_or_404(TestCategory, id=category_id)
            if TestCategory.objects.filter(name__iexact=name).exclude(id=category.id).exists():
                messages.error(request, "A category with this name already exists.")
                return redirect("labtest_categories")

            base_slug = slugify(name)
            category_slug = base_slug
            counter = 2
            while TestCategory.objects.filter(slug=category_slug).exclude(id=category.id).exists():
                category_slug = f"{base_slug}-{counter}"
                counter += 1

            category.name = name
            category.description = description
            category.slug = category_slug
            category.save(update_fields=["name", "slug", "description", "updated_at"])
            messages.success(request, "Lab test category updated successfully.")
        else:
            if TestCategory.objects.filter(name__iexact=name).exists():
                messages.error(request, "A category with this name already exists.")
                return redirect("labtest_categories")

            base_slug = slugify(name)
            category_slug = base_slug
            counter = 2
            while TestCategory.objects.filter(slug=category_slug).exists():
                category_slug = f"{base_slug}-{counter}"
                counter += 1

            TestCategory.objects.create(
                name=name,
                slug=category_slug,
                description=description,
                is_active=True,
            )
            messages.success(request, "Lab test category added successfully.")
        return redirect("labtest_categories")


@admin_required(login_url="/admin/login/")
class LabTestBookingView(View):
    def get(self, request):
        status_filter = request.GET.get("status") or ""
        bookings = (
            TestBooking.objects.select_related(
                "patient__patient",
                "test",
                "test__category",
            ).order_by("-booking_date", "-created_at")
        )
        if status_filter:
            bookings = bookings.filter(status=status_filter)

        context = labtest_context()
        context.update({
            "bookings": bookings,
            "booking_statuses": [
                {"value": status.value, "name": status.name.title()}
                for status in TestBookingStatus
            ],
            "selected_status": status_filter,
        })
        return render(request, "admin/labtests/labtest_bookings.html", context)

    def post(self, request, pk):
        booking = get_object_or_404(TestBooking, id=pk)
        try:
            status_value = int(request.POST.get("status") or 0)
        except (TypeError, ValueError):
            messages.error(request, "Invalid booking status.")
            return redirect("labtest_bookings")

        valid_statuses = {status.value for status in TestBookingStatus}
        if status_value not in valid_statuses:
            messages.error(request, "Invalid booking status.")
            return redirect("labtest_bookings")

        booking.status = status_value
        booking.save(update_fields=["status", "updated_at"])
        messages.success(request, "Lab test booking status updated.")
        return redirect("labtest_bookings")
