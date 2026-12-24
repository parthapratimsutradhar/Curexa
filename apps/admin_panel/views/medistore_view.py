from django.views import View
from django.shortcuts import render, redirect, get_object_or_404
from apps.medistore.services import category_services
from apps.core.services import util_services
from apps.medistore.services import medicine_services, inventory_services,inventory_log_services
from apps.core.constants.default_values import DosageForm, AGE_GROUP
from apps.core.utilities.cloudinary_utils import cloudinary_upload_files, cloudinary_delete_image
from apps.core.utilities.decorators import admin_required
from apps.medistore.models import Medicine


def _get_uses_benefits(post):
    return {
        "description": post.get("uses_description") or "",
        "key_benefits": [value for value in post.getlist("key_benefits[]") if value.strip()],
        "important_notes": [value for value in post.getlist("important_notes[]") if value.strip()],
    }


def _get_how_to_use(post):
    labels = post.getlist("dose_label[]")
    values = post.getlist("dose_value[]")
    recommended_dose = [
        {"label": label.strip(), "value": value.strip()}
        for label, value in zip(labels, values)
        if label.strip() or value.strip()
    ]
    return {
        "recommended_dose": recommended_dose,
        "how_to_take": [value for value in post.getlist("how_to_take[]") if value.strip()],
    }


def _get_safety_info(post):
    fields = ("pregnancy", "breastfeeding", "liver_disease", "alcohol")
    safety = {
        field: {
            "status": post.get(f"safety_{field}_status") or "caution",
            "note": post.get(f"safety_{field}_note") or "",
        }
        for field in fields
    }
    safety["important_warning"] = post.get("safety_warning") or ""
    return safety

@admin_required(login_url="/admin/login/")
class MedicineListView(View):
    def get(self, request):
        context = {
            'total_medicine': medicine_services.medicine_count(),
        }
        return render(request, 'admin/medicens/medication_list.html', context)

@admin_required(login_url="/admin/login/")
class MedicineEditView(View):
    def get(self, request, pk):
        medicine = get_object_or_404(
            Medicine.objects.select_related("inventory", "category"),
            id=pk,
        )
        context = {
            "medicine": medicine,
            "categories": category_services.get_all_category(),
            "dosage_form": util_services.enum_choices(DosageForm),
            "age_group": util_services.enum_choices(AGE_GROUP),
        }
        return render(request, 'admin/medicens/medication_details_edit.html', context)
    
    def post(self, request, pk):
        medicine = get_object_or_404(
            Medicine.objects.select_related("inventory", "category"),
            id=pk,
        )
        category_id = request.POST.get('category')

        medicine.SKU = request.POST.get('SKU', medicine.SKU)
        medicine.name = request.POST.get('name', medicine.name)
        medicine.category = category_services.get_category(category_id) if category_id else medicine.category
        medicine.manufacturer = request.POST.get('manufacturer') or ''
        medicine.cost_price = float(request.POST.get('cost_price') or medicine.cost_price)
        medicine.retail_price = float(request.POST.get('retail_price') or medicine.retail_price)
        medicine.description = request.POST.get('description') or ''
        medicine.is_prescription_required = request.POST.get('is_prescription_required') == 'on'
        medicine.dosage_form = int(request.POST.get('dosage_form') or medicine.dosage_form)
        medicine.age_group = int(request.POST.get('age_group') or medicine.age_group)
        medicine.salt_composition = request.POST.get('salt_composition') or ''
        medicine.dosage_strength = request.POST.get('dosage_strength') or ''
        medicine.manufacture_date = request.POST.get('manufacture_date') or None
        medicine.expiry_date = request.POST.get('expiry_date') or None
        medicine.uses_benefits = _get_uses_benefits(request.POST)
        medicine.how_to_use = _get_how_to_use(request.POST)
        medicine.safety_info = _get_safety_info(request.POST)
        medicine.save()

        remove_images = request.POST.getlist('remove_images')
        if remove_images:
            existing_images = medicine.medicine_images or []
            remaining_images = [image for image in existing_images if image not in remove_images]
            for image in remove_images:
                if image in existing_images:
                    cloudinary_delete_image(image)
            medicine.medicine_images = remaining_images
            medicine.save(update_fields=['medicine_images'])

        images_data = request.FILES.getlist('images')
        if images_data:
            uploaded_images = cloudinary_upload_files(images_data)
            medicine.medicine_images = (medicine.medicine_images or []) + uploaded_images
            medicine.save(update_fields=['medicine_images'])

        quantity = int(request.POST.get('quantity') or 0)
        stock_alert = int(request.POST.get('stock_alert') or 0)
        inventory = getattr(medicine, 'inventory', None)
        if inventory:
            inventory.quantity = quantity
            inventory.stock_alert_level = stock_alert
            inventory.save()
        else:
            inventory_services.add_medicine(medicine, quantity, stock_alert)

        return redirect('medicine_list')    


@admin_required(login_url="/admin/login/")
class MedicineAddView(View):
    def get(self, request):
        categories = category_services.get_all_category()
        context = {
            "categories": categories,
            "dosage_form": util_services.enum_choices(DosageForm),
            "age_group": util_services.enum_choices(AGE_GROUP)
        }
        return render(request, 'admin/medicens/add_new_medication.html', context)

    def post(self, request):
        name = request.POST.get('name')
        SKU = request.POST.get('SKU')
        category_id = request.POST.get('category')

        manufacturer = request.POST.get('manufacturer')
        cost_price = float(request.POST.get('cost_price') or 0)
        retail_price = float(request.POST.get('retail_price') or 0)
        quantity = int(request.POST.get('change_quantity') or 0)
        stock_alert = int(request.POST.get('stock_alert') or 0)


        description = request.POST.get('description')
        is_prescription_required = str(request.POST.get('is_prescription_required')).lower() == 'true'

        classification = request.POST.get('dosage_form')
        age_group = request.POST.get('age_group')
        salt_composition = request.POST.get('salt_composition')
        dosage_strength = request.POST.get('dosage_strength')

        manufacture_date = request.POST.get('manufacture_date') or None
        expiry_date = request.POST.get('expiry_date') or None

        images_data = request.FILES.getlist('images')
        print(images_data)
        images_path = cloudinary_upload_files(images_data)
        print(images_path)
        
        category = category_services.get_category(category_id)

        medicine = medicine_services.add_new_medicine(
            SKU=SKU,
            name=name,
            category=category,
            cost_price=cost_price,
            retail_price=retail_price,
            images_path=images_path,
            is_prescription_required=is_prescription_required,
            classification=classification,
            age_group=age_group,
            salt_composition=salt_composition,
            dosage_strength=dosage_strength,
            manufacturer=manufacturer,
            manufacture_date=manufacture_date,
            description=description,
            expiry_date=expiry_date,
            uses_benefits=_get_uses_benefits(request.POST),
            how_to_use=_get_how_to_use(request.POST),
            safety_info=_get_safety_info(request.POST),
        )

        inventory_services.add_medicine(medicine, quantity, stock_alert)
        inventory_log_services.add_log(medicine, quantity, request.user)

        return redirect('medicine_list')

