"""Пациенты и запись на приём: проверка сеанса и правил ввода."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
import re

from citodesk.clinical_models import BLOOD_GROUPS, SEXES
from citodesk.errors import ValidationError
from citodesk.validation import validate_name, validate_phone, validate_optional_text
from citodesk.operations import require_role, money


def is_work_day(day):
    """Центр работает с понедельника (0) по пятницу (4)."""
    return day.weekday() < 5


def next_work_day(now):
    """Ближайший день для записи: вечером и в выходные — следующий рабочий."""
    day = now.date()
    if now.time() >= time(17, 30):
        day += timedelta(days=1)
    while not is_work_day(day):
        day += timedelta(days=1)
    return day


def patient_values(values):
    birth = values.get("birth_date")
    if type(birth) is not date or birth > date.today() or birth.year < 1900:
        raise ValidationError(
            "Укажите дату рождения от 01.01.1900 до сегодняшнего дня."
        )
    iin = str(values.get("iin", "")).strip()
    if not re.fullmatch(r"[0-9]{12}", iin):
        raise ValidationError("ИИН должен содержать ровно 12 цифр.")
    if values.get("sex") not in SEXES or values.get("blood_group") not in BLOOD_GROUPS:
        raise ValidationError("Выберите пол и группу крови из списка.")
    money = {}
    for key in ("insurance_limit", "balance"):
        try:
            number = Decimal(str(values.get(key, 0)))
            if (
                not number.is_finite()
                or not 0 <= number <= Decimal("999999999.99")
                or number != number.quantize(Decimal(".01"))
            ):
                raise ValueError
        except (InvalidOperation, ValueError):
            raise ValidationError(
                "Страховой лимит и остаток: от 0 до 999 999 999,99 ₸, не более двух знаков после запятой."
            ) from None
        money[key] = number
    if money["balance"] > money["insurance_limit"]:
        raise ValidationError("Остаток баланса не может превышать страховой лимит.")
    text = {}
    for key, title in [
        ("allergies", "Аллергии"),
        ("chronic_conditions", "Хронические заболевания"),
    ]:
        value = str(values.get(key, "")).strip()
        if len(value) > 2000:
            raise ValidationError(f"Поле «{title}» не должно превышать 2000 символов.")
        text[key] = value
    return dict(
        name=validate_name(values.get("name", "")),
        iin=iin,
        birth_date=birth,
        sex=values["sex"],
        phone=validate_phone(values.get("phone", "")),
        insurer=validate_optional_text(values.get("insurer", ""), "Страховая компания"),
        blood_group=values["blood_group"],
        **money,
        **text,
    )


class ClinicService:
    def __init__(self, auth):
        self.auth = auth

    def list_patients(self, search="", insurer=""):
        with self.auth._lock:
            user = self.auth.require_user()
            found = self.auth.database.list_patients(search.strip()[:120], insurer)
            if user.role == "doctor":
                allowed = (
                    {
                        a.patient_id
                        for a in self.auth.database.list_appointments(
                            doctor_id=user.doctor_id
                        )
                    }
                    if user.doctor_id
                    else set()
                )
                found = [p for p in found if p.id in allowed]
            return found

    def save_patient(self, values, patient_id=None, revision=None):
        with self.auth._lock:
            user = require_role(self.auth, "registry", "employee", "doctor")
            if user.role == "doctor":
                if patient_id not in {p.id for p in self.list_patients()}:
                    raise ValidationError(
                        "Врач может редактировать только пациентов своих приёмов."
                    )
                previous = next(p for p in self.list_patients() if p.id == patient_id)
                for key in ("insurance_limit", "balance", "iin", "name"):
                    if values.get(key) != getattr(previous, key):
                        raise ValidationError(
                            "Врач изменяет сведения медкарты; страховые данные меняет регистратура."
                        )
            result = self.auth.database.save_patient(
                patient_values(values), patient_id, revision
            )
            self._audit(user.id, "patient_saved", f"Карточка #{result.id}")
            return result

    def delete_patient(self, patient_id, revision):
        with self.auth._lock:
            user = require_role(self.auth, "registry", "employee")
            self.auth.database.delete_patient(patient_id, revision)
            self._audit(user.id, "patient_deleted", f"Карточка #{patient_id}")

    def list_doctors(self):
        with self.auth._lock:
            self.auth.require_user()
            return self.auth.database.list_doctors()

    def create_doctor(self, name, specialty, room, consultation_fee=Decimal("5000.00")):
        with self.auth._lock:
            self.auth.require_admin()
            name = validate_name(name)
            specialty = validate_optional_text(specialty, "Специализация")
            room = validate_optional_text(room, "Кабинет")
            if not specialty:
                raise ValidationError("Укажите специализацию врача.")
            result = self.auth.database.create_doctor(
                name, specialty, room, money(consultation_fee)
            )
            self._audit(
                self.auth.require_admin().id, "doctor_created", f"Врач #{result.id}"
            )
            return result

    def list_appointments(self, day=None, doctor_id=None, status="", patient_id=None):
        with self.auth._lock:
            user = self.auth.require_user()
            if user.role == "doctor":
                if not user.doctor_id:
                    return []
                doctor_id = user.doctor_id
            return self.auth.database.list_appointments(
                day, doctor_id, status, patient_id
            )

    def available_slots(self, doctor_id, day, exclude_id=None):
        with self.auth._lock:
            self.auth.require_user()
            booked = self.auth.database.list_appointments(day, doctor_id)
            busy = {
                item.starts_at
                for item in booked
                if item.status != "cancelled" and item.id != exclude_id
            }
            now = datetime.now()
            return [
                slot for slot in self.day_slots(day) if slot > now and slot not in busy
            ]

    @staticmethod
    def day_slots(day):
        if not is_work_day(day):
            return []
        return [
            datetime.combine(day, time(hour, minute))
            for hour in range(9, 18)
            if hour != 13
            for minute in (0, 30)
        ]

    def save_appointment(
        self,
        patient_id,
        doctor_id,
        starts_at,
        reason="",
        appointment_id=None,
        revision=None,
    ):
        with self.auth._lock:
            user = require_role(self.auth, "registry", "employee", "callcenter")
            if (
                not isinstance(starts_at, datetime)
                or starts_at.tzinfo is not None
                or starts_at <= datetime.now()
            ):
                raise ValidationError("Выберите будущую дату и время приёма.")
            if not is_work_day(starts_at.date()):
                raise ValidationError(
                    "В субботу и воскресенье центр не работает. Выберите будний день."
                )
            if starts_at not in self.day_slots(starts_at.date()):
                raise ValidationError(
                    "Приём длится 30 минут. Выберите слот с 09:00 до 17:30; перерыв 13:00–14:00."
                )
            reason = reason.strip()
            if len(reason) > 2000:
                raise ValidationError(
                    "Примечание должно содержать не более 2000 символов."
                )
            if not patient_id or not doctor_id:
                raise ValidationError("Выберите пациента и врача.")
            result = self.auth.database.save_appointment(
                patient_id,
                doctor_id,
                starts_at,
                reason,
                user.id,
                appointment_id,
                revision,
            )
            self._audit(
                user.id,
                "appointment_saved",
                f"Приём #{result.id}, врач #{doctor_id}, {starts_at:%d.%m.%Y %H:%M}",
            )
            return result

    def change_appointment_status(self, appointment_id, revision, status):
        with self.auth._lock:
            user = require_role(
                self.auth, "registry", "employee", "callcenter", "doctor"
            )
            if user.role == "doctor" and appointment_id not in {
                a.id for a in self.list_appointments()
            }:
                raise ValidationError("Врач может менять только свои приёмы.")
            if user.role == "callcenter" and status == "completed":
                raise ValidationError(
                    "Колл-центр может переносить и отменять записи. Завершает приём врач или регистратура."
                )
            if status not in ("cancelled", "completed"):
                raise ValidationError("Недопустимый статус приёма.")
            result = self.auth.database.change_appointment_status(
                appointment_id, revision, status, datetime.now()
            )
            self._audit(
                user.id, "appointment_status", f"Приём #{appointment_id}: {status}"
            )
            return result

    def _audit(self, user_id, action, details):
        if hasattr(self.auth.database, "audit"):
            self.auth.database.audit(user_id, action, details)
