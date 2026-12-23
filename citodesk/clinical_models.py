from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True)
class Patient:
    id: int
    name: str
    iin: str
    birth_date: date
    sex: str
    phone: str
    insurer: str
    insurance_limit: Decimal
    balance: Decimal
    blood_group: str
    allergies: str
    chronic_conditions: str
    revision: int = 1

    @property
    def card_number(self):
        return f"MED-{self.id:06d}"


@dataclass(frozen=True)
class Doctor:
    id: int
    name: str
    specialty: str
    room: str
    consultation_fee: Decimal = Decimal("5000.00")

    @property
    def caption(self):
        return f"{self.name} — {self.specialty}"


@dataclass(frozen=True)
class Appointment:
    id: int
    patient_id: int
    doctor_id: int
    starts_at: datetime
    duration_minutes: int
    reason: str
    status: str
    patient_name: str
    patient_iin: str
    doctor_name: str
    specialty: str
    room: str
    revision: int = 1


APPOINTMENT_STATUSES = {
    "scheduled": "Записан",
    "completed": "Приём завершён",
    "cancelled": "Отменён",
}
BLOOD_GROUPS = (
    "Не указана",
    "I (O) Rh+",
    "I (O) Rh−",
    "II (A) Rh+",
    "II (A) Rh−",
    "III (B) Rh+",
    "III (B) Rh−",
    "IV (AB) Rh+",
    "IV (AB) Rh−",
)
SEXES = ("Не указано", "Мужской", "Женский")
