from datetime import date, datetime, time, timedelta
from dataclasses import replace
from decimal import Decimal
import unittest

from citodesk.clinic import ClinicService, next_work_day
from citodesk.errors import (
    AuthenticationError,
    PermissionDeniedError,
    SessionRequiredError,
    ValidationError,
)
from citodesk.services import AuthService
from citodesk.security import hash_password
from tests.fakes import MemoryDatabase


def patient_data(iin="001122334455", name="Тестовый Пациент"):
    return dict(
        name=name,
        iin=iin,
        birth_date=date(2000, 1, 1),
        sex="Мужской",
        phone="+7 700 123 45 67",
        insurer="Тестовая страховая",
        insurance_limit=Decimal("100000.00"),
        balance=Decimal("50000.00"),
        blood_group="Не указана",
        allergies="Не указаны",
        chronic_conditions="Не указаны",
    )


class ClinicTests(unittest.TestCase):
    def setUp(self):
        self.database = MemoryDatabase()
        self.database.create_initial_admin(
            "Тестовый Администратор",
            "clinic@example.test",
            *hash_password("ClinicPass123"),
        )
        self.auth = AuthService(self.database)
        self.auth.login("clinic@example.test", "ClinicPass123")
        self.clinic = ClinicService(self.auth)
        self.patient = self.clinic.save_patient(patient_data())
        self.doctor = self.clinic.create_doctor("Тестовый Врач", "Терапевт", "204")
        tomorrow = datetime.combine(date.today() + timedelta(days=1), time(0))
        self.slot = datetime.combine(next_work_day(tomorrow), time(10))

    def test_patient_crud_search_and_duplicate_iin(self):
        self.assertEqual(self.clinic.list_patients("334455")[0], self.patient)
        self.assertEqual(self.clinic.list_patients(insurer="Другая"), [])
        with self.assertRaises(ValidationError):
            self.clinic.save_patient(patient_data())
        updated = self.clinic.save_patient(
            patient_data(name="Изменённое Имя"), self.patient.id, self.patient.revision
        )
        self.assertEqual(updated.revision, 2)
        with self.assertRaises(ValidationError):
            self.clinic.save_patient(patient_data(), self.patient.id, 1)
        self.clinic.delete_patient(updated.id, updated.revision)
        self.assertEqual(self.clinic.list_patients(), [])

    def test_invalid_patient_fields_are_rejected(self):
        for key, value in [
            ("iin", "123"),
            ("iin", "１２３４５６７８９０１２"),
            ("birth_date", date.today() + timedelta(days=1)),
            ("balance", "100000.01"),
            ("balance", "NaN"),
            ("insurance_limit", "-1"),
            ("allergies", "x" * 2001),
        ]:
            with (
                self.subTest(key=key, value=str(value)[:30]),
                self.assertRaises(ValidationError),
            ):
                self.clinic.save_patient(patient_data() | {key: value})

    def test_conflict_reschedule_cancel_and_reuse_slot(self):
        second = self.clinic.save_patient(
            patient_data("001122334456", "Другой Пациент")
        )
        first = self.clinic.save_appointment(self.patient.id, self.doctor.id, self.slot)
        with self.assertRaises(ValidationError):
            self.clinic.save_appointment(second.id, self.doctor.id, self.slot)
        moved = self.clinic.save_appointment(
            first.patient_id,
            first.doctor_id,
            self.slot + timedelta(minutes=30),
            "Перенос",
            first.id,
            first.revision,
        )
        self.assertEqual(moved.revision, 2)
        self.clinic.save_appointment(second.id, self.doctor.id, self.slot)
        cancelled = self.clinic.change_appointment_status(
            moved.id, moved.revision, "cancelled"
        )
        self.clinic.save_appointment(self.patient.id, self.doctor.id, moved.starts_at)
        self.assertEqual(cancelled.status, "cancelled")
        with self.assertRaises(ValidationError):
            self.clinic.delete_patient(self.patient.id, self.patient.revision)

    def test_patient_cannot_be_booked_with_two_doctors_at_same_time(self):
        other = self.clinic.create_doctor("Другой Врач", "Хирург", "205")
        self.clinic.save_appointment(self.patient.id, self.doctor.id, self.slot)
        with self.assertRaises(ValidationError):
            self.clinic.save_appointment(self.patient.id, other.id, self.slot)

    def test_slots_and_invalid_appointments(self):
        saturday = self.slot + timedelta(days=5 - self.slot.weekday())
        for weekend in (saturday, saturday + timedelta(days=1)):
            self.assertEqual(self.clinic.day_slots(weekend.date()), [])
            with self.assertRaisesRegex(ValidationError, "не работает"):
                self.clinic.save_appointment(self.patient.id, self.doctor.id, weekend)
        friday, monday = date(2026, 12, 25), date(2026, 12, 28)
        self.assertEqual(next_work_day(datetime.combine(friday, time(17))), friday)
        self.assertEqual(next_work_day(datetime.combine(friday, time(17, 30))), monday)
        self.assertEqual(len(self.clinic.day_slots(friday)), 16)
        for slot in [
            self.slot - timedelta(days=2),
            self.slot.replace(hour=13),
            self.slot.replace(minute=15),
            self.slot.replace(hour=18),
        ]:
            with self.assertRaises(ValidationError):
                self.clinic.save_appointment(self.patient.id, self.doctor.id, slot)
        booked = self.clinic.save_appointment(
            self.patient.id, self.doctor.id, self.slot
        )
        self.assertNotIn(
            self.slot, self.clinic.available_slots(self.doctor.id, self.slot.date())
        )
        self.assertIn(
            self.slot,
            self.clinic.available_slots(self.doctor.id, self.slot.date(), booked.id),
        )
        with self.assertRaises(ValidationError):
            self.clinic.change_appointment_status(
                booked.id, booked.revision, "completed"
            )

    def test_access_requires_session_and_only_admin_adds_doctors(self):
        self.database.rows[1]["role"] = "employee"
        with self.assertRaises(PermissionDeniedError):
            self.clinic.create_doctor("Запрещённый Врач", "Хирург", "1")
        self.auth.logout()
        for operation in (
            self.clinic.list_patients,
            self.clinic.list_doctors,
            self.clinic.list_appointments,
            lambda: self.clinic.save_patient(patient_data()),
            lambda: self.clinic.delete_patient(1, 1),
        ):
            with self.assertRaises(SessionRequiredError):
                operation()

    def test_plaintext_column_is_populated_only_after_valid_login(self):
        self.assertEqual(self.database.rows[1]["password_display"], "ClinicPass123")
        self.assertFalse(hasattr(self.auth.require_user(), "password_display"))
        self.database.rows[1]["password_display"] = None
        self.auth.logout()
        with self.assertRaises(AuthenticationError):
            self.auth.login("clinic@example.test", "WrongPass123")
        self.assertIsNone(self.database.rows[1]["password_display"])
        self.auth.login("clinic@example.test", "ClinicPass123")
        self.assertEqual(self.database.rows[1]["password_display"], "ClinicPass123")
