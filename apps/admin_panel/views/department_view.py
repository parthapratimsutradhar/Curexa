from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from apps.core.utilities.decorators import admin_required
from apps.doctors.models import Department
from apps.doctors.services import department_services

from apps.admin_panel.forms import DepartmentForm


@admin_required(login_url="/admin/login/")
class DepartmentListView(View):
    def get(self, request):
        query = request.GET.get("q", "").strip()
        departments = department_services.get_department_queryset(query=query)
        page = Paginator(departments, 15).get_page(request.GET.get("page"))

        context = {
            "departments": page,
            "query": query,
            "department_counts": department_services.get_department_counts(),
        }
        return render(request, "admin/doctors/departments.html", context)


@admin_required(login_url="/admin/login/")
class DepartmentCreateView(View):
    def get(self, request):
        return render(
            request,
            "admin/doctors/department_form.html",
            {"form": DepartmentForm(), "is_edit": False},
        )

    def post(self, request):
        form = DepartmentForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Department created successfully.")
            return redirect("department_list")

        return render(
            request,
            "admin/doctors/department_form.html",
            {"form": form, "is_edit": False},
        )


@admin_required(login_url="/admin/login/")
class DepartmentUpdateView(View):
    def get(self, request, pk):
        department = get_object_or_404(Department, pk=pk, is_active=True)
        form = DepartmentForm(instance=department)
        return render(
            request,
            "admin/doctors/department_form.html",
            {
                "form": form,
                "department": department,
                "is_edit": True,
            },
        )

    def post(self, request, pk):
        department = get_object_or_404(Department, pk=pk, is_active=True)
        form = DepartmentForm(request.POST, instance=department)
        if form.is_valid():
            form.save()
            messages.success(request, "Department updated successfully.")
            return redirect("department_list")

        return render(
            request,
            "admin/doctors/department_form.html",
            {
                "form": form,
                "department": department,
                "is_edit": True,
            },
        )


@admin_required(login_url="/admin/login/")
class DepartmentDeleteView(View):
    def post(self, request, pk):
        department = get_object_or_404(Department, pk=pk, is_active=True)
        department_services.delete_department(department=department)
        messages.success(
            request,
            "Department deleted. Existing specialization links were preserved.",
        )
        return redirect("department_list")
