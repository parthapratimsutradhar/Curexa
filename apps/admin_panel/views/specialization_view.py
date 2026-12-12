from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from apps.admin_panel.forms import SpecializationForm
from apps.core.utilities.decorators import admin_required
from apps.doctors.models import Department, Specialization


@admin_required(login_url="/admin/login/")
class SpecializationListView(View):
    def get(self, request):
        query = (request.GET.get("q") or "").strip()
        department_id = request.GET.get("department") or ""

        specializations = (
            Specialization.objects.filter(is_active=True)
            .select_related("department")
            .annotate(doctor_count=Count("fk_specialization_doctor_profile_specialization_id"))
            .order_by("name")
        )
        if query:
            specializations = specializations.filter(
                Q(name__icontains=query) | Q(description__icontains=query)
            )
        if department_id:
            specializations = specializations.filter(department_id=department_id)

        page = Paginator(specializations, 15).get_page(request.GET.get("page"))
        context = {
            "specializations": page,
            "departments": Department.objects.filter(is_active=True).order_by("name"),
            "query": query,
            "department_id": department_id,
            "total_specializations": Specialization.objects.filter(is_active=True).count(),
            "assigned_specializations": Specialization.objects.filter(
                is_active=True,
                department__is_active=True,
            ).count(),
        }
        return render(request, "admin/doctors/specializations.html", context)


@admin_required(login_url="/admin/login/")
class SpecializationCreateView(View):
    def get(self, request):
        return render(
            request,
            "admin/doctors/specialization_form.html",
            {"form": SpecializationForm(), "is_edit": False},
        )

    def post(self, request):
        form = SpecializationForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Specialization created successfully.")
            return redirect("specialization_list")
        return render(
            request,
            "admin/doctors/specialization_form.html",
            {"form": form, "is_edit": False},
        )


@admin_required(login_url="/admin/login/")
class SpecializationUpdateView(View):
    def get(self, request, pk):
        specialization = get_object_or_404(Specialization, pk=pk, is_active=True)
        return render(
            request,
            "admin/doctors/specialization_form.html",
            {
                "form": SpecializationForm(instance=specialization),
                "specialization": specialization,
                "is_edit": True,
            },
        )

    def post(self, request, pk):
        specialization = get_object_or_404(Specialization, pk=pk, is_active=True)
        form = SpecializationForm(request.POST, instance=specialization)
        if form.is_valid():
            form.save()
            messages.success(request, "Specialization updated successfully.")
            return redirect("specialization_list")
        return render(
            request,
            "admin/doctors/specialization_form.html",
            {
                "form": form,
                "specialization": specialization,
                "is_edit": True,
            },
        )


@admin_required(login_url="/admin/login/")
class SpecializationDeleteView(View):
    def post(self, request, pk):
        specialization = get_object_or_404(Specialization, pk=pk, is_active=True)
        specialization.is_active = False
        specialization.save(update_fields=["is_active", "updated_at"])
        messages.success(request, "Specialization removed from active choices.")
        return redirect("specialization_list")
