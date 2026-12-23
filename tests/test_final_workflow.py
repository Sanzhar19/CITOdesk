"""Финансы проверяются на настоящем SQL Server в отдельной базе *_test."""

import os, unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from unittest.mock import patch, MagicMock

from citodesk.database import Database
from citodesk.config import DatabaseConfig
from citodesk.services import AuthService
from citodesk.clinic import ClinicService
from citodesk.operations import OperationsService, money
from citodesk.passwords import PasswordService
from citodesk.security import hash_password
from citodesk.intelligence import LoadModel, rank_slots
from citodesk.reporting import csv_bytes, html_text
from citodesk.errors import ValidationError, PermissionDeniedError, SessionRequiredError
from tests.test_clinic import patient_data


class IntelligenceTests(unittest.TestCase):
    def test_weighted_choice_changes_when_price_weight_changes(self):
        a = dict(
            doctor_id=1,
            starts_at=datetime(2027, 1, 1),
            wait_hours=1,
            price=10000,
            convenience=1,
        )
        b = dict(
            doctor_id=2,
            starts_at=datetime(2027, 1, 2),
            wait_hours=2,
            price=2000,
            convenience=1,
        )
        self.assertEqual(rank_slots([a, b], [1, 0, 0])[0]["doctor_id"], 1)
        self.assertEqual(rank_slots([a, b], [0, 1, 0])[0]["doctor_id"], 2)
        with self.assertRaises(ValidationError):
            rank_slots([a, b], [0, 0, 0])

    def test_model_does_not_use_future_and_requires_evaluation_data(self):
        from citodesk.clinical_models import Appointment

        now = datetime.now()
        a = Appointment(
            1,
            1,
            1,
            now + timedelta(days=1),
            30,
            "",
            "scheduled",
            "x",
            "x",
            "x",
            "x",
            "x",
        )
        model = LoadModel().fit([a], now)
        self.assertEqual(model.samples, 0)
        self.assertFalse(LoadModel.evaluate([a], now)["available"])
        self.assertGreater(model.predict(now), 0)
        self.assertLess(model.predict(now), 1)

    def test_decimal_validation_rejects_nan_and_fractional_kopecks(self):
        for value in ("NaN", "Infinity", "-1", "1.001"):
            with self.assertRaises(ValidationError):
                money(value)
        self.assertEqual(money("100,50"), Decimal("100.50"))


@unittest.skipUnless(
    os.getenv("CITODESK_FINAL_DB_TESTS") == "1", "Требуется отдельная SQL-база *_test"
)
class WorkflowSQLTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        name = os.getenv("CITODESK_TEST_DATABASE", "")
        if not name.endswith("_test"):
            raise RuntimeError("Используйте отдельную базу *_test")
        cls.db = Database(replace(DatabaseConfig.from_environment(), database=name))
        cls.password = "TestPassword123"
        existing = next((u for u in cls.db.list_users() if u.is_admin), None)
        if not existing:
            existing = cls.db.create_initial_admin(
                "Тестовый Администратор",
                "admin@clinic.test",
                *hash_password(cls.password),
            )
        cls.email = existing.email

    def setUp(self):
        self.auth = AuthService(self.db)
        self.auth.login(self.email, self.password)
        self.clinic = ClinicService(self.auth)
        self.ops = OperationsService(self.auth)
        value = patient_data()
        value["iin"] = str(int(uuid4().hex[:10], 16) % 10**12).zfill(12)
        value["insurance_limit"] = Decimal("10000")
        value["balance"] = Decimal("10000")
        self.patient = self.clinic.save_patient(value)
        self.doctor = self.clinic.create_doctor("Тестовый Врач", "Терапевт", "1")

    def appointment(self):
        # Seed a past visit directly: UI correctly prohibits creating past bookings.
        row = self.db._query_one(
            "INSERT INTO dbo.appointments(patient_id,doctor_id,starts_at,status,created_by) OUTPUT INSERTED.id VALUES(?,?,?,N'completed',?)",
            (
                self.patient.id,
                self.doctor.id,
                datetime.now() - timedelta(days=1),
                self.auth.require_user().id,
            ),
        )
        return row["id"]

    def test_invoice_split_idempotency_and_refund(self):
        service = self.ops.save_catalog("Приём терапевта", "service", "8000")
        drug = self.ops.save_catalog("Тестовый товар", "medicine", "1500", 10)
        appointment = self.appointment()
        key = str(uuid4())
        identifier = self.ops.charge(appointment, [(service, 1), (drug, 2)], True, key)
        self.assertEqual(
            self.ops.charge(appointment, [(service, 1), (drug, 2)], True, key),
            identifier,
        )
        invoice = self.db.invoice_for(appointment)
        self.assertEqual(
            (invoice["total"], invoice["insurance"], invoice["cash"]),
            (Decimal("11000"), Decimal("10000"), Decimal("1000")),
        )
        self.assertEqual(
            next(p for p in self.db.list_patients() if p.id == self.patient.id).balance,
            0,
        )
        self.assertEqual(
            next(r for r in self.ops.catalog() if r["id"] == drug)["stock"], 8
        )
        with self.assertRaises(ValidationError):
            self.ops.charge(appointment, [(service, 1)], True, str(uuid4()))
        self.ops.refund(identifier, "Ошибочный учебный чек")
        self.assertEqual(
            next(p for p in self.db.list_patients() if p.id == self.patient.id).balance,
            10000,
        )
        self.assertEqual(
            next(r for r in self.ops.catalog() if r["id"] == drug)["stock"], 10
        )
        with self.assertRaises(ValidationError):
            self.ops.refund(identifier, "Повторный возврат")

    def test_short_stock_rolls_back_entire_charge(self):
        drug = self.ops.save_catalog("Малый остаток", "medicine", "100", 1)
        appointment = self.appointment()
        with self.assertRaises(ValidationError):
            self.ops.charge(appointment, [(drug, 2)], True, str(uuid4()))
        self.assertIsNone(self.db.invoice_for(appointment))
        self.assertEqual(
            next(p for p in self.db.list_patients() if p.id == self.patient.id).balance,
            10000,
        )

    def test_parallel_charges_only_one_success(self):
        item = self.ops.save_catalog("Конкурентная оплата", "service", "500")
        appointment = self.appointment()

        def charge():
            separate_auth = AuthService(self.db)
            separate_auth.login(self.email, self.password)
            separate_service = OperationsService(separate_auth)
            try:
                return separate_service.charge(
                    appointment, [(item, 1)], True, str(uuid4())
                )
            except ValidationError:
                return None

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: charge(), range(2)))
        self.assertEqual(sum(x is not None for x in results), 1)

    def test_stale_price_is_rejected_without_deduction(self):
        hidden = self.ops.save_catalog("Скрытый товар", "medicine", "10", 1, active=False)
        self.assertNotIn(hidden, {r["id"] for r in self.ops.catalog()})
        item = self.ops.save_catalog("Цена изменилась", "service", "500")
        appointment = self.appointment()
        with self.assertRaises(ValidationError):
            self.ops.charge(
                appointment, [(item, 1)], True, str(uuid4()), {item: Decimal("400")}
            )
        self.assertIsNone(self.db.invoice_for(appointment))

    def test_roles_and_doctor_schedule_scope(self):
        row = self.db.add_user(
            "Врач Тестовый", f"{uuid4().hex}@clinic.test", *hash_password(self.password)
        )
        self.db.verify_email(row.id, row.email)
        self.ops.assign_role(row.id, "doctor", self.doctor.id)
        auth = AuthService(self.db)
        auth.login(row.email, self.password)
        with self.assertRaises(PermissionDeniedError):
            OperationsService(auth).save_catalog("Нельзя", "service", 1)
        self.appointment()
        self.assertEqual(
            {a.doctor_id for a in ClinicService(auth).list_appointments()},
            {self.doctor.id},
        )
        history = OperationsService(auth).history(date.today(), date.today())
        self.assertTrue(all(r["user_id"] == row.id for r in history))

    def test_password_reset_invalidates_existing_session_and_code(self):
        row = self.db.add_user(
            "Пароль Тестовый",
            f"{uuid4().hex}@clinic.test",
            *hash_password(self.password),
        )
        self.db.verify_email(row.id, row.email)
        auth = AuthService(self.db)
        auth.login(row.email, self.password)
        mailer = MagicMock()
        service = PasswordService(auth, mailer)
        token = service.request(row.email)
        code = mailer.send_reset.call_args.args[1]
        service.confirm(token, code, "NewPassword456", "NewPassword456")
        with self.assertRaises(SessionRequiredError):
            auth.require_user()
        with self.assertRaises(ValidationError):
            service.confirm(token, code, "NewPassword456", "NewPassword456")
        self.assertTrue(AuthService(self.db).login(row.email, "NewPassword456"))

    def test_report_totals_and_exports_are_actual_saved_values(self):
        item = self.ops.save_catalog("Отчётный приём", "service", "1234.50")
        self.ops.charge(self.appointment(), [(item, 1)], False, str(uuid4()))
        report = self.ops.report(date.today(), date.today())
        self.assertEqual(report["total"], report["insurance"] + report["cash"])
        self.assertIn("1234.50", csv_bytes(report).decode("utf-8-sig"))
        self.assertIn("Отчёт", html_text(report))
        self.assertTrue(self.ops.history(date.today(), date.today(), "invoice_posted"))
