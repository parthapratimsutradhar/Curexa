import importlib.util
import re
import threading
import time
from pathlib import Path

from PIL import Image
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.medistore.models import (
    Medicine,
    MedicineAlias,
    PrescriptionOCRField,
    PrescriptionOCRItem,
    PrescriptionOCRJob,
    PrescriptionOCRPage,
)


ABBREVIATIONS = {
    "OD": "once daily",
    "BD": "twice daily",
    "BID": "twice daily",
    "TDS": "three times daily",
    "TID": "three times daily",
    "QID": "four times daily",
    "HS": "at bedtime",
    "SOS": "as needed",
    "PRN": "as needed",
    "AC": "before food",
    "PC": "after food",
}

_paddle_engine = None
_trocr_engine = None
_engine_lock = threading.Lock()


def review_state(confidence):
    if confidence >= 95:
        return "HIGH_CONFIDENCE"
    if confidence >= 80:
        return "REVIEW_REQUIRED"
    if confidence >= 60:
        return "LOW_CONFIDENCE"
    return "UNRESOLVED"


def extracted_item_review_state(extracted, confidence):
    critical_fields = ("medicine_name", "strength", "dose", "frequency", "duration")
    missing_critical = any(
        extracted.get(field) in (None, "", [], {})
        for field in critical_fields
    )
    if missing_critical:
        return "UNRESOLVED"
    return review_state(confidence)


def _get_paddle():
    global _paddle_engine
    if _paddle_engine is not None:
        return _paddle_engine
    if importlib.util.find_spec("paddleocr") is None:
        return None
    with _engine_lock:
        if _paddle_engine is None:
            try:
                from paddleocr import PaddleOCR

                _paddle_engine = PaddleOCR(
                    use_angle_cls=True,
                    lang=settings.PRESCRIPTION_OCR_LANG,
                    show_log=False,
                )
            except Exception:
                return None
    return _paddle_engine


def _get_trocr():
    global _trocr_engine
    if _trocr_engine is not None:
        return _trocr_engine
    if (
        importlib.util.find_spec("torch") is None
        or importlib.util.find_spec("transformers") is None
    ):
        return None
    with _engine_lock:
        if _trocr_engine is None:
            try:
                from transformers import TrOCRProcessor, VisionEncoderDecoderModel

                model_source = str(
                    Path(settings.PRESCRIPTION_OCR_MODEL_DIR)
                    / "trocr-base-handwritten"
                )
                if not Path(model_source).exists():
                    model_source = "microsoft/trocr-base-handwritten"
                processor = TrOCRProcessor.from_pretrained(
                    model_source,
                    local_files_only=settings.PRESCRIPTION_OCR_OFFLINE,
                )
                model = VisionEncoderDecoderModel.from_pretrained(
                    model_source,
                    local_files_only=settings.PRESCRIPTION_OCR_OFFLINE,
                )
                model.to(settings.PRESCRIPTION_OCR_DEVICE)
                model.eval()
                _trocr_engine = (processor, model)
            except Exception:
                return None
    return _trocr_engine


def _load_source_images(upload):
    from PIL import Image

    path = upload.file.path
    suffix = Path(path).suffix.lower()
    if suffix == ".pdf":
        if importlib.util.find_spec("fitz") is None:
            return []
        import fitz

        document = fitz.open(path)
        if document.page_count > settings.PRESCRIPTION_MAX_PAGES:
            document.close()
            raise ValueError("PDF page count exceeds configured limit.")
        images = []
        for page_number in range(document.page_count):
            page = document.load_page(page_number)
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            images.append(
                ("pil", Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples))
            )
        document.close()
        return images
    return [("pil", Image.open(path).convert("RGB"))]


def _preprocess(image):
    if importlib.util.find_spec("cv2") is None:
        return image
    import cv2
    import numpy as np

    array = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)
    height, width = array.shape[:2]
    longest = max(height, width)
    if longest > 2600:
        scale = 2600 / longest
        array = cv2.resize(array, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(array, cv2.COLOR_BGR2GRAY)
    gray = cv2.bilateralFilter(gray, 7, 50, 50)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    return Image.fromarray(cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB))


def _ocr_image(image):
    from PIL import Image

    prepared = _preprocess(image)
    paddle = _get_paddle()
    regions = []
    if paddle is not None:
        try:
            result = paddle.ocr(_numpy_image(prepared), cls=True)
            for line_group in result or []:
                for box, (text, score) in line_group:
                    regions.append({
                        "text": text,
                        "confidence": round(float(score) * 100, 2),
                        "box": [list(map(float, point)) for point in box],
                        "model": "PaddleOCR",
                        "alternatives": [],
                    })
        except Exception:
            pass
    trocr = _get_trocr()
    if trocr is not None:
        processor, model = trocr
        import torch

        for region in regions:
            box = region["box"]
            try:
                xs = [point[0] for point in box]
                ys = [point[1] for point in box]
                crop = prepared.crop((min(xs), min(ys), max(xs), max(ys)))
                pixel_values = processor(images=crop, return_tensors="pt").pixel_values
                pixel_values = pixel_values.to(settings.PRESCRIPTION_OCR_DEVICE)
                with torch.no_grad():
                    generated_ids = model.generate(pixel_values)
                alternative = processor.batch_decode(
                    generated_ids,
                    skip_special_tokens=True,
                )[0].strip()
                if alternative:
                    region["alternatives"] = [{"text": alternative, "model": "Microsoft TrOCR"}]
                    if region["confidence"] < 80:
                        region["text"] = alternative
                        region["model"] = "PaddleOCR+TrOCR"
            except Exception:
                continue
    if not regions:
        if importlib.util.find_spec("pytesseract") is not None:
            import pytesseract

            try:
                data = pytesseract.image_to_data(prepared, output_type=pytesseract.Output.DICT)
                for index, text in enumerate(data["text"]):
                    if text.strip():
                        regions.append({
                            "text": text.strip(),
                            "confidence": float(data["conf"][index]) if data["conf"][index] >= 0 else 0,
                            "box": {
                                "x": data["left"][index],
                                "y": data["top"][index],
                                "width": data["width"][index],
                                "height": data["height"][index],
                            },
                            "model": "Tesseract",
                                "alternatives": [],
                        })
            except Exception:
                pass
    return prepared, regions


def _numpy_image(image):
    import numpy as np

    return np.asarray(image)


def extract_prescription_text(text):
    text = re.sub(r"\s+", " ", text).strip()
    medicine_match = re.search(
        r"\b(?:Tab(?:let)?|Cap(?:sule)?|Inj(?:ection)?|Syp(?:rup)?|Cream|Drops)\s+"
        r"([A-Za-z][A-Za-z0-9+\-\s]{1,40})",
        text,
        re.IGNORECASE,
    )
    medicine_name = medicine_match.group(1).strip() if medicine_match else None
    if medicine_name:
        medicine_name = re.split(r"\b(?:\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|%))\b", medicine_name, maxsplit=1)[0].strip()

    strength = re.search(r"(?<![A-Za-z])(\d+(?:\.\d+)?\s*(?:mcg|mg|g|ml|%))(?![A-Za-z])", text, re.I)
    duration = re.search(
        r"\b(?:for\s*)?(\d+\s*(?:day|days|week|weeks|month|months))\b",
        text,
        re.I,
    )
    quantity = re.search(r"\b(?:qty|quantity|qnty|total)\s*[:=-]?\s*(\d+)\b", text, re.I)
    route_match = re.search(r"\b(oral|topical|intravenous|IV|IM|SC|sublingual|inhalation)\b", text, re.I)

    upper = text.upper()
    frequencies = []
    schedules = []
    for abbreviation in ("OD", "BD", "BID", "TDS", "TID", "QID", "HS", "SOS", "PRN"):
        if re.search(rf"\b{abbreviation}\b", upper):
            frequencies.append(abbreviation)
            schedules.append(ABBREVIATIONS[abbreviation])

    food = None
    if re.search(r"\b(?:AC|before\s+(?:meal|food|breakfast|lunch|dinner))\b", text, re.I):
        food = "before food"
    elif re.search(r"\b(?:PC|after\s+(?:meal|food|breakfast|lunch|dinner))\b", text, re.I):
        food = "after food"

    return {
        "medicine_name": medicine_name,
        "strength": strength.group(1).strip() if strength else None,
        "dosage_form": re.search(r"\b(Tab(?:let)?|Cap(?:sule)?|Inj(?:ection)?|Syp(?:rup)?|Cream|Drops)\b", text, re.I).group(1) if re.search(r"\b(Tab(?:let)?|Cap(?:sule)?|Inj(?:ection)?|Syp(?:rup)?|Cream|Drops)\b", text, re.I) else None,
        "dose": re.search(r"\b(?:dose|take)\s*[:=]?\s*(\d+\s*(?:tablet|tablets|capsule|capsules|ml|drop|drops|puff|puffs))\b", text, re.I).group(1) if re.search(r"\b(?:dose|take)\s*[:=]?\s*(\d+\s*(?:tablet|tablets|capsule|capsules|ml|drop|drops|puff|puffs))\b", text, re.I) else None,
        "frequency": frequencies or None,
        "schedule": schedules or None,
        "duration": duration.group(1).strip() if duration else None,
        "quantity": quantity.group(1).strip() if quantity else None,
        "route": route_match.group(1).strip() if route_match else None,
        "food_instruction": food,
        "sos": bool(re.search(r"\b(?:SOS|PRN)\b", upper)),
        "special_instructions": None,
        "prescription_date": None,
        "doctor": None,
    }


def match_medicine(name, strength=None, dosage_form=None):
    if not name:
        return []
    clean = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    candidates = {}
    medicines = Medicine.objects.filter(is_active=True)
    for medicine in medicines:
        haystack = " ".join(filter(None, [medicine.name, medicine.salt_composition, medicine.dosage_strength, medicine.manufacturer]))
        haystack_lower = re.sub(r"[^a-z0-9]+", " ", haystack.lower()).strip()
        if clean and clean in haystack_lower:
            candidates[medicine.id] = medicine
    for alias in MedicineAlias.objects.filter(alias__icontains=name).select_related("medicine"):
        if alias.medicine.is_active:
            candidates[alias.medicine_id] = alias.medicine

    results = []
    for medicine in candidates.values():
        score = 60
        if medicine.name.lower() == name.lower():
            score = 95
        elif name.lower() in medicine.name.lower():
            score = 82
        if strength and strength.lower() not in (medicine.dosage_strength or "").lower():
            score -= 20
        if dosage_form:
            form_name = dict((value, label) for value, label in Medicine._meta.get_field("dosage_form").flatchoices).get(medicine.dosage_form)
            if form_name and form_name.lower() not in dosage_form.lower():
                score -= 10
        score = max(0, min(100, score))
        results.append({
            "medicine_id": str(medicine.id),
            "name": medicine.name,
            "strength": medicine.dosage_strength,
            "score": score,
        })
    return sorted(results, key=lambda item: item["score"], reverse=True)[:5]


def process_prescription(upload, job=None):
    if job is None:
        job, _ = PrescriptionOCRJob.objects.get_or_create(upload=upload)
    if not settings.PRESCRIPTION_OCR_ENABLED:
        job.status = PrescriptionOCRJob.Status.CANCELLED
        job.error_code = "OCR_DISABLED"
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "error_code", "completed_at", "updated_at"])
        return job
    with transaction.atomic():
        job = (
            PrescriptionOCRJob.objects.select_for_update()
            .select_related("upload")
            .get(pk=job.pk)
        )
        if job.status in (
            PrescriptionOCRJob.Status.PROCESSING,
            PrescriptionOCRJob.Status.SUCCEEDED,
        ):
            return job
        job.status = PrescriptionOCRJob.Status.PROCESSING
        job.attempt += 1
        job.started_at = timezone.now()
        job.completed_at = None
        job.error_code = ""
        job.save(update_fields=["status", "attempt", "started_at", "completed_at", "error_code", "updated_at"])

    started = time.monotonic()
    try:
        images = _load_source_images(upload)
        if not images:
            raise RuntimeError("OCR libraries or readable PDF pages unavailable.")
        upload.ocr_items.all().delete()
        upload.ocr_pages.all().delete()
        for page_number, (_, source_image) in enumerate(images, start=1):
            prepared, regions = _ocr_image(source_image)
            page = PrescriptionOCRPage.objects.create(
                upload=upload,
                page_number=page_number,
                original_width=prepared.width,
                original_height=prepared.height,
                region_count=len(regions),
                model_identifier="PaddleOCR/Tesseract",
                model_version=settings.PRESCRIPTION_MODEL_VERSION,
                metadata={"preprocessed": True, "processing_ms": round((time.monotonic() - started) * 1000)},
            )
            page_text = " ".join(region["text"] for region in regions)
            extracted = extract_prescription_text(page_text)
            medicine_candidates = match_medicine(
                extracted["medicine_name"],
                extracted["strength"],
                extracted["dosage_form"],
            )
            confidence = min(
                (region["confidence"] for region in regions),
                default=0,
            )
            item = PrescriptionOCRItem.objects.create(
                upload=upload,
                source_page=page_number,
                original_text=page_text,
                extracted=extracted,
                alternatives=medicine_candidates,
                confidence=confidence,
                review_state=extracted_item_review_state(extracted, confidence),
                medicine=next(
                    (
                        Medicine.objects.filter(id=candidate["medicine_id"]).first()
                        for candidate in medicine_candidates
                        if candidate["score"] >= 95
                    ),
                    None,
                ),
            )
            for field_name, normalized_value in extracted.items():
                field_confidence = confidence if normalized_value is not None else 0
                PrescriptionOCRField.objects.create(
                    item=item,
                    field_name=field_name,
                    original_text=page_text if normalized_value is not None else "",
                    normalized_value=normalized_value,
                    confidence=field_confidence,
                    bounding_box={},
                    source_page=page_number,
                    model_identifier="DeterministicMedicalExtractor",
                    model_version=settings.PRESCRIPTION_MODEL_VERSION,
                    alternatives=[],
                    review_state=review_state(field_confidence),
                )
            for region in regions:
                PrescriptionOCRField.objects.create(
                    item=item,
                    field_name="ocr_region",
                    original_text=region["text"],
                    normalized_value=region["text"],
                    confidence=region["confidence"],
                    bounding_box=region["box"],
                    source_page=page_number,
                    model_identifier=region["model"],
                    model_version=settings.PRESCRIPTION_MODEL_VERSION,
                    alternatives=region.get("alternatives", []),
                    review_state=review_state(region["confidence"]),
                )
        job.status = PrescriptionOCRJob.Status.SUCCEEDED
        job.completed_at = timezone.now()
        job.model_version = settings.PRESCRIPTION_MODEL_VERSION
        job.metadata = {
            "pages": len(images),
            "processing_ms": round((time.monotonic() - started) * 1000),
            "ocr_enabled": settings.PRESCRIPTION_OCR_ENABLED,
        }
        job.save(update_fields=["status", "completed_at", "model_version", "metadata", "updated_at"])
    except Exception as exc:
        job.status = PrescriptionOCRJob.Status.FAILED
        job.completed_at = timezone.now()
        job.error_code = exc.__class__.__name__
        job.metadata = {"processing_ms": round((time.monotonic() - started) * 1000)}
        job.save(update_fields=["status", "completed_at", "error_code", "metadata", "updated_at"])
    return job
