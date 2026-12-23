import re
from typing import Any, List, Optional
from apps.doctors.models import Department, Specialization, DoctorProfile
from django.utils.timezone import localdate
from apps.docbook.services.appointment_services import is_doctor_available_today
from .expert_rules import EXPERT_RULES
from .rule_engine import pick_best_rule


def _format_followups(followups: Any) -> str:
    if not isinstance(followups, list):
        return ""

    cleaned = [str(x).strip() for x in followups if str(x).strip()]
    if not cleaned:
        return ""

    lines = "\n".join(f"- {q}" for q in cleaned[:3])
    return f"\n\nFollow-up questions:\n{lines}"


def _relevant_followups(rule_id: str, followups: Any, context: str) -> List[str]:
    if not isinstance(followups, list):
        return []
    text = context.lower()
    if rule_id == "routine_conjunctivitis_like":
        answered = (
            re.search(r"\b(vision|blur|light sensitivity|photophobia)\b", text),
            re.search(r"\b(mild|moderate|severe|eye pain|painful)\b", text),
            re.search(r"\b(contact lenses?|contacts?)\b", text),
            re.search(r"\b(discharge|swelling|right eye|left eye|both eyes|one eye)\b", text),
        )
        return [question for question, answer in zip(followups, answered) if not answer]

    if rule_id != "routine_headache_eye_discomfort":
        return followups

    answered = (
        re.search(r"\b(vision|blurred|blurry|double vision|red eye|eye redness|swollen|swelling)\b", text),
        re.search(r"\b(light sensitivity|photophobia|bright light|nausea|nauseated|vomit)\b", text),
        re.search(r"\b(?:\d+|one|two|few|several|couple)\s*(?:minutes?|mins?|hours?|hrs?|days?|weeks?)\b", text),
        re.search(r"\b(new|worsening|getting worse|worse than|unchanged|same as usual)\b", text),
    )
    return [question for question, answer in zip(followups, answered) if not answer]


def _eye_routine_acknowledgment(context: str) -> str:
    text = context.lower()
    has_redness = bool(re.search(r"\b(redness|red|bloodshot)\b", text)) and not re.search(
        r"\bno\s+(?:eye\s+)?redness\b",
        text,
    )
    side = "right" if re.search(r"\bright eye\b", text) else "left" if re.search(r"\bleft eye\b", text) else ""
    location = f"redness in your {side} eye" if has_redness and side else (
        "redness in your eye" if has_redness else "eye irritation"
    )
    duration = re.search(r"\b(\d+)\s*day(?:s|['’]s)\b", text)
    if duration:
        days = int(duration.group(1))
        location += f" for about {days} day{'s' if days != 1 else ''}"
    intensity = re.search(r"\b(mild|moderate|severe)\b", text)
    if intensity:
        location += f"; you described it as {intensity.group(1)}"
    return "You reported " + location + "."


def _headache_acknowledgment(context: str) -> str:
    text = context.lower()
    details = []

    intensity = re.search(r"\b(mild|moderate|severe)\b", text)
    if intensity:
        details.append(f"the headache feels {intensity.group(1)}")
    if re.search(
        r"\b(?:once|one)\s+(?:a|per)\s+month\b|\bmonthly\b|\bevery month\b|"
        r"\b(?:some times|sometimes)\s+(?:in\s+)?a month\b|\b\d+\s+times?\s+(?:a|per)\s+month\b",
        text,
    ):
        details.append("it happens about monthly")
    details.append("opening your eyes causes pain")

    if len(details) == 1:
        observations = details[0]
    elif len(details) == 2:
        observations = " and ".join(details)
    else:
        observations = ", ".join(details[:-1]) + ", and " + details[-1]
    return "You mentioned that " + observations + "."


def _eye_warning_acknowledgment(context: str) -> str:
    text = context.lower().replace("discarge", "discharge")
    side = "right" if re.search(r"\bright eye\b", text) else "left" if re.search(r"\bleft eye\b", text) else ""
    location = f"your {side} eye" if side else "your eye"
    summary = f"You reported redness in {location}"

    duration = re.search(r"\b(\d+)\s*day(?:s|['’]s)\b", text)
    if duration:
        days = int(duration.group(1))
        summary += f" for about {days} day{'s' if days != 1 else ''}"

    symptoms = []
    if re.search(r"\beye strain\b", text):
        symptoms.append("eye strain")
    if re.search(r"\b(?:blur|blurry|blurred)\b|\bvision loss\b", text):
        symptoms.append("blurred vision")
    if re.search(r"\b(light sensitivity|photophobia|sensitive to light)\b", text):
        symptoms.append("light sensitivity")
    if symptoms:
        summary += ", with " + " and ".join(symptoms)
    if re.search(r"\bno\s+discharge\b", text):
        summary += "; no discharge reported"

    return summary + "."


def _red_eye_urgent_advice(context: str) -> str:
    text = context.lower()
    if re.search(r"\b(?:blur|blurry|blurred|vision loss)\b", text):
        reason = "Blurred vision with a red eye needs same-day assessment by an eye-care clinician."
    elif re.search(r"\b(light sensitivity|photophobia|sensitive to light)\b", text):
        reason = "Light sensitivity with a red eye needs same-day assessment by an eye-care clinician."
    elif re.search(r"\bsevere eye pain\b", text):
        reason = "Severe pain with a red eye needs same-day assessment by an eye-care clinician."
    else:
        reason = "A red eye in a contact-lens wearer needs same-day eye-care assessment."

    return (
        f"{_eye_warning_acknowledgment(context)} {reason} "
        "Avoid contact lenses and do not drive while vision is blurred. Go to emergency "
        "care now if vision loss is sudden or worsening, pain is severe, or there was "
        "an eye injury or chemical exposure."
    )


def _normalize_clinician_label(label: str) -> str:
    if not label:
        return ""

    lowered = str(label).strip().lower()
    lowered = lowered.replace("&", " and ")
    lowered = " ".join(lowered.split())

    # Common wording differences between triage labels and DB taxonomy
    synonyms = {
        "ent specialist": "ent",
        "general physician": "general medicine",
        "emergency medicine": "emergency",
        "orthopedic": "orthopedics",
        "dermatologist": "dermatology",
        "ophthalmologist": "ophthalmology",
        "pulmonologist": "pulmonology",
        "neurologist": "neurology",
    }
    lowered = synonyms.get(lowered, lowered)

    for suffix in (" specialist", " doctor", " physician"):
        if lowered.endswith(suffix):
            lowered = lowered[: -len(suffix)].strip()

    return lowered


def diagnose_structured(message: str, history: Optional[List[str]] = None) -> dict:
    prior_messages = [
        item.strip()
        for item in (history or [])
        if isinstance(item, str) and item.strip()
    ][-6:]
    context = "\n".join([*prior_messages, message])
    rule = pick_best_rule(context, EXPERT_RULES)
    if not rule:
        return {
            "matched": False,
            "severity": "unknown",
            "condition": "Unknown",
            "advice": (
                "I couldn't confidently match your symptoms. "
                "If symptoms are severe or worsening, seek in-person medical care. "
                "For life-threatening symptoms, call local emergency services immediately."
            ),
            "doctor": "General Physician",
            "followup_questions": [
                "What are your main symptoms (top 2–3) and how long have they been present?",
                "How severe is it (mild/moderate/severe) and is it getting worse?",
                "Any red flags like chest pain, trouble breathing, fainting, confusion, or weakness on one side?"
            ],
        }

    recommended_doctor = str(rule.get("doctor") or "General Physician").strip()
    rule_id = str(rule.get("id") or "").strip()
    response = {
        "matched": True,
        "severity": str(rule.get("severity") or "unknown").strip().lower(),
        "condition": str(rule.get("condition") or "Unknown").strip(),
        "advice": str(rule.get("advice") or "Consult a doctor for proper diagnosis.").strip(),
        "doctor": recommended_doctor,
        "followup_questions": _relevant_followups(
            rule_id,
            rule.get("followup_questions"),
            context,
        ) if isinstance(rule.get("followup_questions"), list) else [],
        "rule_id": rule_id,
    }

    if rule_id == "routine_headache_eye_discomfort":
        response["advice"] = (
            f"{_headache_acknowledgment(context)} I can't determine the cause by chat. "
            "Because the headaches recur with eye pain, arrange an in-person assessment "
            "with a clinician. Seek urgent care now for a sudden severe headache, new "
            "vision loss or blurring, a red painful eye, fever with a stiff neck, weakness, "
            "confusion, or fainting."
        )
    elif rule_id == "urgent_red_eye_warning_signs":
        response["advice"] = _red_eye_urgent_advice(context)
    elif rule_id == "routine_conjunctivitis_like":
        response["advice"] = (
            f"{_eye_routine_acknowledgment(context)} I can't determine the cause from chat. "
            "Avoid rubbing the eye. Arrange an eye assessment if it persists or worsens. "
            "Seek same-day care for blurred vision, light sensitivity, significant pain, "
            "or redness with contact-lens use."
        )
    
    directory = get_doctors_by_department(recommended_doctor)
    if directory is not None:
        response["doctor_directory"] = directory

        # Frontend compatibility: the current chatbot UI only renders `reply.doctor`.
        # If we have doctors in `doctor_directory`, append a short summary to `doctor`.
        if isinstance(directory, list) and directory:
            available_names = [
                str(d.get("name") or "").strip()
                for d in directory
                if d.get("is_available_today") and str(d.get("name") or "").strip()
            ][:3]
            all_names = [
                str(d.get("name") or "").strip()
                for d in directory
                if str(d.get("name") or "").strip()
            ][:3]

            suffix = ""
            if available_names:
                suffix = f"Available today: {', '.join(available_names)}"
            elif all_names:
                suffix = f"Doctors: {', '.join(all_names)}"

            if suffix:
                response["doctor"] = f"{recommended_doctor} ({suffix})"

    return response


def diagnose(message: str) -> str:
    data = diagnose_structured(message)
    condition = data["condition"]
    advice = data["advice"]
    doctor = data["doctor"]
    severity = data["severity"]
    followups = _format_followups(data.get("followup_questions"))
    return (
        f"Severity: {severity}\n\n"
        f"Possible Condition: {condition}\n\n"
        f"Advice:\n{advice}\n\n"
        f"Recommended Doctor: {doctor}"
        f"{followups}\n\n"
        "This is not a medical diagnosis. Please consult a qualified clinician."
    )



def get_doctors_by_department(department_name: str):
    """
    Department -> Specializations -> Doctors
    """

    dept = _normalize_clinician_label(department_name)

    department = Department.objects.filter(
        name__iexact=dept,
        is_active=True,
    ).first()

    if not department:
        return []

    specializations = Specialization.objects.filter(
        department=department
    )

    if not specializations.exists():
        return []

    doctors = DoctorProfile.objects.select_related(
        "doctor",
        "specialization",
        "specialization__department"
    ).filter(
        specialization__in=specializations,
        doctor__is_active=True
    )

    # ✅ Convert to JSON-safe format
    doctor_list = []

    for doc in doctors:
        doctor_list.append({
            "id": str(doc.id),
            "name": doc.doctor.get_full_name(),
            "specialization": doc.specialization.name if doc.specialization else None,
            "department": doc.specialization.department.name if doc.specialization and doc.specialization.department else None,
            "experience_years": doc.experience_years,
            "consultation_fee": str(doc.consultation_fee),
            "is_available_today": is_doctor_available_today(doc.id, localdate()),
        })

    return doctor_list
