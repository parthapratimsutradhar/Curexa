from django.views import View
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import transaction
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import JsonResponse
from datetime import date, datetime
from apps.accounts.services import patient_services
from apps.accounts.models import User, PatientProfile
from apps.core.constants.default_values import Role, Gender
from apps.core.utilities.decorators import admin_required

INDIAN_STATES = sorted([
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam",
    "Bihar", "Chandigarh", "Chhattisgarh",
    "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat",
    "Haryana", "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand",
    "Karnataka", "Kerala", "Ladakh", "Lakshadweep", "Madhya Pradesh",
    "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha",
    "Puducherry", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
    "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
])

BIRTH_YEARS = list(range(2026, 1899, -1))


def parse_patient_dob(dob_text):
    if "/" in dob_text:
        return datetime.strptime(dob_text, "%d/%m/%Y").date()
    return date.fromisoformat(dob_text)

@admin_required(login_url="/admin/login/")
class PatientListView(View):
    def get(self, request):
        patients = patient_services.all_patients()
        return render(request, "admin/patients/patients_list.html", {'patients':patients})
    
@admin_required(login_url="/admin/login/")
class PatientAddView(View):
    def get(self, request):
        return render(request, "admin/patients/patient_add.html", {
            "indian_states": INDIAN_STATES,
            "birth_years": BIRTH_YEARS,
        })
    
    def post(self, request):
        first_name = (request.POST.get("first_name") or "").strip()
        last_name = (request.POST.get("last_name") or "").strip()
        email = (request.POST.get("email") or "").strip().lower()
        phone = (request.POST.get("phone") or "").strip()
        dob_text = (request.POST.get("dob") or "").strip()
        gender_text = (request.POST.get("gender") or "").strip()
        blood_group = (request.POST.get("blood_group") or "").strip() or None
        address = (request.POST.get("address") or "").strip()
        city = (request.POST.get("city") or "").strip()
        state = (request.POST.get("state") or "").strip()
        pin_code = (request.POST.get("pin_code") or "").strip()
        allergies = (request.POST.get("allergies") or "").strip()
        medical_history = (request.POST.get("medical_history") or "").strip()
        current_medications = (request.POST.get("current_medications") or "").strip()

        if not all([first_name, last_name, email, phone, dob_text, gender_text, address, city, state, pin_code]):
            messages.error(request, "Please fill in all required fields.")
            return redirect("patient_add")

        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, "Please enter a valid email address.")
            return redirect("patient_add")

        if not phone.isdigit() or len(phone) != 10:
            messages.error(request, "Mobile number must contain exactly 10 digits.")
            return redirect("patient_add")

        if not pin_code.isdigit() or len(pin_code) != 6:
            messages.error(request, "PIN code must contain exactly 6 digits.")
            return redirect("patient_add")

        if User.objects.filter(email=email).exists():
            messages.error(request, "A patient account with this email already exists.")
            return redirect("patient_add")

        try:
            dob = parse_patient_dob(dob_text)
        except ValueError:
            messages.error(request, "Please enter a valid date of birth.")
            return redirect("patient_add")

        gender_map = {
            "male": Gender.MALE.value,
            "female": Gender.FEMALE.value,
            "other": Gender.OTHER.value,
        }
        gender = gender_map.get(gender_text)
        if gender is None:
            messages.error(request, "Please select a valid gender.")
            return redirect("patient_add")

        chronic_conditions = medical_history
        if current_medications:
            chronic_conditions = (
                f"{medical_history}\nCurrent medications: {current_medications}"
                if medical_history
                else f"Current medications: {current_medications}"
            )

        with transaction.atomic():
            user = User(
                first_name=first_name,
                last_name=last_name,
                email=email,
                role=Role.PATIENT.value,
                is_active=True,
            )
            user.set_unusable_password()
            user.save()

            PatientProfile.objects.create(
                patient=user,
                phone_number=phone,
                dob=dob,
                gender=gender,
                blood_group=blood_group,
                street=address,
                city=city,
                state=state,
                pin_code=pin_code,
                allergies=allergies or None,
                chronic_conditions=chronic_conditions or None,
                profile_picture=request.FILES.get("profile_photo"),
            )

        messages.success(request, "Patient added successfully.")
        return redirect("patient_list")

@admin_required(login_url="/admin/login/")
class PatientMedicalRecordsView(View):
    def get(self, request, pk):
        return render(request, "admin/patients/patient_medical_recorrds.html")    


@admin_required(login_url="/admin/login/")
class PatientDetailView(View):
    def get(self, request, pk):
        profile = get_object_or_404(
            PatientProfile.objects.select_related("patient"),
            pk=pk,
        )
        patient = profile.patient
        return JsonResponse({
            "id": str(profile.id),
            "public_id": patient.short_public_id,
            "name": patient.get_full_name(),
            "email": patient.email,
            "phone": profile.phone_number or "",
            "dob": profile.dob.isoformat() if profile.dob else "",
            "gender": profile.get_gender_display() if profile.gender is not None else "",
            "blood_group": profile.blood_group or "",
            "address": profile.street or "",
            "city": profile.city or "",
            "state": profile.state or "",
            "pin_code": profile.pin_code or "",
            "is_active": patient.is_active,
        })


@admin_required(login_url="/admin/login/")
class PatientEditView(View):
    def get(self, request, pk):
        profile = get_object_or_404(
            PatientProfile.objects.select_related("patient"),
            pk=pk,
        )
        chronic_conditions = profile.chronic_conditions or ""
        medical_history = chronic_conditions
        current_medications = ""
        if "Current medications:" in chronic_conditions:
            medical_history, _, current_medications = chronic_conditions.partition("Current medications:")
            medical_history = medical_history.strip().strip("\n")
            current_medications = current_medications.strip()
        context = {
            "profile": profile,
            "indian_states": INDIAN_STATES,
            "birth_years": BIRTH_YEARS,
            "medical_history": medical_history,
            "current_medications": current_medications,
            "gender_choices": [
                ("Male", Gender.MALE.value),
                ("Female", Gender.FEMALE.value),
                ("Other", Gender.OTHER.value),
            ],
        }
        return render(request, "admin/patients/patient_edit.html", context)

    def post(self, request, pk):
        profile = get_object_or_404(
            PatientProfile.objects.select_related("patient"),
            pk=pk,
        )
        patient = profile.patient
        phone = (request.POST.get("phone") or "").strip()
        pin_code = (request.POST.get("pin_code") or "").strip()
        email = (request.POST.get("email") or patient.email).strip().lower()

        if not phone.isdigit() or len(phone) != 10:
            message = "Mobile number must contain exactly 10 digits."
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"success": False, "message": message}, status=400)
            messages.error(request, message)
            return redirect("patient_edit", pk=pk)
        if not pin_code.isdigit() or len(pin_code) != 6:
            message = "PIN code must contain exactly 6 digits."
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"success": False, "message": message}, status=400)
            messages.error(request, message)
            return redirect("patient_edit", pk=pk)
        try:
            validate_email(email)
        except ValidationError:
            message = "Please enter a valid email address."
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"success": False, "message": message}, status=400)
            messages.error(request, message)
            return redirect("patient_edit", pk=pk)

        first_name = (request.POST.get("first_name") or "").strip()
        last_name = (request.POST.get("last_name") or "").strip()
        if not first_name and not last_name:
            name = (request.POST.get("name") or "").strip()
            name_parts = name.split(maxsplit=1)
            first_name = name_parts[0] if name_parts else patient.first_name
            last_name = name_parts[1] if len(name_parts) > 1 else ""
        if first_name:
            patient.first_name = first_name
        if last_name:
            patient.last_name = last_name
        patient.email = email
        patient.save(update_fields=["first_name", "last_name", "email", "updated_at"])

        profile.phone_number = phone
        profile.blood_group = (request.POST.get("blood_group") or "").strip() or None
        profile.street = (request.POST.get("address") or "").strip()
        profile.city = (request.POST.get("city") or "").strip()
        profile.state = (request.POST.get("state") or "").strip()
        profile.pin_code = pin_code
        profile.allergies = (request.POST.get("allergies") or "").strip() or None
        profile.height_cm = request.POST.get("height") or None
        profile.weight_kg = request.POST.get("weight") or None

        medical_history = (request.POST.get("medical_history") or "").strip()
        current_medications = (request.POST.get("current_medications") or "").strip()
        chronic_conditions = medical_history
        if current_medications:
            chronic_conditions = (
                f"{medical_history}\nCurrent medications: {current_medications}"
                if medical_history
                else f"Current medications: {current_medications}"
            )
        profile.chronic_conditions = chronic_conditions or None

        uploaded_photo = request.FILES.get("profile_photo")
        if uploaded_photo:
            profile.profile_picture = uploaded_photo

        dob_text = (request.POST.get("dob") or "").strip()
        if dob_text:
            try:
                profile.dob = parse_patient_dob(dob_text)
            except ValueError:
                if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                    return JsonResponse({"success": False, "message": "Invalid date of birth."}, status=400)
                messages.error(request, "Invalid date of birth.")
                return redirect("patient_edit", pk=pk)

        gender_text = (request.POST.get("gender") or "").strip()
        gender_map = {"Male": Gender.MALE.value, "Female": Gender.FEMALE.value, "Other": Gender.OTHER.value}
        if gender_text in gender_map:
            profile.gender = gender_map[gender_text]

        profile.save()
        if request.headers.get("X-Requested-With") != "XMLHttpRequest":
            messages.success(request, "Patient updated successfully.")
            return redirect("patient_list")
        return JsonResponse({"success": True, "message": "Patient updated successfully."})


@admin_required(login_url="/admin/login/")
class PatientDeleteView(View):
    def post(self, request, pk):
        profile = get_object_or_404(
            PatientProfile.objects.select_related("patient").filter(patient__is_active=True),
            pk=pk,
        )
        profile.patient.is_active = False
        profile.patient.save(update_fields=["is_active", "updated_at"])
        return JsonResponse({"success": True, "message": "Patient deactivated successfully."})