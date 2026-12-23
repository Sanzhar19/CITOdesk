"""Запускать вручную только на отдельной базе с суффиксом _test."""

from dataclasses import replace
import os
import unittest
from uuid import uuid4

from citodesk.config import DatabaseConfig
from citodesk.database import Database
from citodesk.errors import DuplicateEmailError
from citodesk.services import AuthService, ProfileService
from citodesk.verification import RegistrationService, VerificationService
from tests.fakes import FakeMailer


@unittest.skipUnless(
    os.getenv("CITODESK_RUN_DB_TESTS") == "1",
    "Нужна отдельная тестовая база SQL Server",
)
class SQLServerIntegrationTests(unittest.TestCase):
    def test_real_round_trip_and_unique_constraint(self):
        config = DatabaseConfig.from_environment()
        test_database = os.getenv("CITODESK_TEST_DATABASE", "")
        if not test_database.lower().endswith("_test"):
            self.fail("Укажите CITODESK_TEST_DATABASE с суффиксом _test")
        storage = Database(replace(config, database=test_database))
        email = f"test-{uuid4().hex}@example.test"
        updated_email = f"updated-{uuid4().hex}@example.test"
        try:
            auth = AuthService(storage)
            mailer = FakeMailer()
            verification = VerificationService(storage, mailer)
            registration = RegistrationService(storage, verification)
            ticket = registration.register(
                "Тестовый Сотрудник", email, "TestPass123", "TestPass123"
            )
            verification.confirm(ticket, mailer.messages[-1][1])
            with self.assertRaises(DuplicateEmailError):
                registration.register(
                    "Дубликат", email.upper(), "TestPass123", "TestPass123"
                )
            auth.login(email, "TestPass123")
            saved = ProfileService(auth).update_profile(
                "Тестовый Сотрудник",
                email,
                "+7 700 111 22 33",
                "Регистратор",
                "Регистратура",
            )
            auth.logout()
            fresh_auth = AuthService(Database(replace(config, database=test_database)))
            self.assertEqual(fresh_auth.login(email, "TestPass123"), saved)
        finally:
            with storage.connection() as connection:
                cursor = connection.cursor()
                try:
                    cursor.execute(
                        "DELETE FROM dbo.users WHERE email IN (?, ?)",
                        email,
                        updated_email,
                    )
                finally:
                    cursor.close()
