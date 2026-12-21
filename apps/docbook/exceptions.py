from rest_framework.exceptions import APIException


class AppointmentSlotConflict(APIException):
    status_code = 409
    default_detail = "This appointment slot is no longer available."
    default_code = "appointment_slot_conflict"


class AppointmentActionConflict(APIException):
    status_code = 409
    default_detail = "This appointment can no longer be changed."
    default_code = "appointment_action_conflict"
