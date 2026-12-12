from django.contrib import admin
from .models import MedicalTest, TestBooking, TestCategory


@admin.register(TestCategory)
class TestCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "description")
    prepopulated_fields = {"slug": ("name",)}
    ordering = ("name",)


@admin.register(MedicalTest)
class MedicalTestAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "price", "is_active", "created_at")
    list_filter = ("category", "is_active")
    search_fields = ("name",)
    ordering = ("category", "name")


@admin.register(TestBooking)
class TestBookingAdmin(admin.ModelAdmin):
    list_display = ("patient", "test", "booking_date", "status", "total_price")
    list_filter = ("status", "booking_date")
    search_fields = ("patient__patient__first_name", "patient__patient__last_name", "test__name")
