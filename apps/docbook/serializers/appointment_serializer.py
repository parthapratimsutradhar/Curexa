from rest_framework import serializers
from apps.docbook.models import Appointment
from apps.docbook.models import Availability
from apps.accounts.services.patient_services import get_patient
from apps.docbook.services.patient_appointment_services import create_patient_appointment


class AppointmentCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Appointment
        fields = (
            'appointment_type',
            'availability',
            'notes',
        )

    def validate(self, attrs):
        availability: Availability = attrs['availability']
        request = self.context['request']
        doctor = availability.doctor
        patient = get_patient(request.user.id)

        attrs['doctor'] = doctor
        attrs['patient'] = patient

        # ✅ FIX: set base_fee from doctor profile
        attrs['base_fee'] = doctor.consultation_fee

        # Optional defaults
        attrs.setdefault('discount_amount', 0)
        attrs.setdefault('tax_amount', 0)

        return attrs

    def create(self, validated_data):
        return create_patient_appointment(validated_data)


class AppointmentReadSerializer(serializers.ModelSerializer):
    date = serializers.DateField(source='availability.date', read_only=True)
    start_time = serializers.TimeField(source='availability.start_time', read_only=True)
    end_time = serializers.TimeField(source='availability.end_time', read_only=True)

    class Meta:
        model = Appointment
        fields = (
            'id',
            'appointment_type',
            'appointment_status',
            'doctor',
            'patient',
            'date',
            'start_time',
            'end_time',
            'notes',
            'created_at',
        )
