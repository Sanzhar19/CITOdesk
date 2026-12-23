import unittest
from unittest.mock import patch

from citodesk.errors import (
    AuthenticationError,
    DatabaseError,
    DuplicateEmailError,
    SessionRequiredError,
    ValidationError,
)
from citodesk.security import hash_password, verify_password
from citodesk.services import AuthService, ProfileService
from citodesk.validation import validate_email, validate_name, validate_phone
from tests.fakes import FakeMailer, MemoryDatabase
from citodesk.verification import RegistrationService, VerificationService


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.database = MemoryDatabase()
        self.auth = AuthService(self.database)
        self.profile = ProfileService(self.auth)
        self.mailer = FakeMailer()
        self.verification = VerificationService(self.database, self.mailer)
        self.registration = RegistrationService(self.database, self.verification)

    def register(self, email="sanzhar@example.test"):
        ticket = self.registration.register(
            "Бейбитов Санжар", email, "StudyPass123", "StudyPass123"
        )
        return self.verification.confirm(ticket, self.mailer.messages[-1][1])

    def test_registration_normalizes_and_does_not_log_in(self):
        ticket = self.registration.register(
            "  Бейбитов   Санжар  ",
            " SANZHAR@example.test ",
            "StudyPass123",
            "StudyPass123",
        )
        user = self.verification.confirm(ticket, self.mailer.messages[-1][1])
        self.assertEqual(user.name, "Бейбитов Санжар")
        self.assertEqual(user.email, "sanzhar@example.test")
        self.assertFalse(self.auth.authenticated)
        self.assertFalse(hasattr(user, "password_hash"))

    def test_passwords_are_hashed_and_salted(self):
        first = self.register()
        second = self.register("amanzhan@example.test")
        a, b = self.database.rows[first.id], self.database.rows[second.id]
        self.assertNotEqual(a["password_hash"], "StudyPass123")
        self.assertNotEqual(a["password_salt"], b["password_salt"])
        self.assertNotEqual(a["password_hash"], b["password_hash"])
        self.assertGreaterEqual(a["password_iterations"], 600_000)

    def test_duplicate_email_ignores_case(self):
        self.register()
        with self.assertRaises(DuplicateEmailError):
            self.register("SANZHAR@example.test")
        self.assertEqual(len(self.database.rows), 1)

    def test_bad_registration_does_not_create_user(self):
        for password, confirmation in [
            ("12345678", "12345678"),
            ("abcdefgh", "abcdefgh"),
            ("ab1", "ab1"),
            ("abcde123", "abcde124"),
        ]:
            with self.subTest(password=password):
                with self.assertRaises(ValidationError):
                    self.registration.register(
                        "Санжар", "test@example.test", password, confirmation
                    )
        self.assertFalse(self.database.rows)

    def test_login_and_logout(self):
        user = self.register()
        self.assertEqual(
            self.auth.login(" SANZHAR@example.test ", "StudyPass123"), user
        )
        self.auth.logout()
        with self.assertRaises(SessionRequiredError):
            self.profile.get_profile()

    def test_wrong_password_and_unknown_user_have_same_message(self):
        self.register()
        messages = []
        for email in ["sanzhar@example.test", "unknown@example.test"]:
            with self.assertRaises(AuthenticationError) as error:
                self.auth.login(email, "WrongPass123")
            messages.append(str(error.exception))
            self.assertFalse(self.auth.authenticated)
        self.assertEqual(messages[0], messages[1])

    def test_unauthenticated_profile_read_and_update_are_blocked(self):
        self.register()
        with self.assertRaises(SessionRequiredError):
            self.profile.get_profile()
        with self.assertRaises(SessionRequiredError):
            self.profile.update_profile("Санжар", "test@example.test", "", "", "")

    def test_profile_update_and_new_session(self):
        self.register()
        self.auth.login("sanzhar@example.test", "StudyPass123")
        result = self.profile.update_profile(
            "Санжар Бейбитов",
            " SANZHAR@example.test ",
            "+7 700 123 45 67",
            "Регистратор",
            "Регистратура",
        )
        self.assertEqual(result.email, "sanzhar@example.test")
        self.assertEqual(result.position, "Регистратор")
        self.auth.logout()
        fresh_session = AuthService(self.database)
        user = fresh_session.login("sanzhar@example.test", "StudyPass123")
        self.assertEqual(user, result)
        with self.assertRaises(AuthenticationError):
            self.auth.login("unknown@example.test", "StudyPass123")

    def test_verified_email_cannot_be_replaced_without_confirmation(self):
        original = self.register()
        self.register("another@example.test")
        self.auth.login(original.email, "StudyPass123")
        with self.assertRaises(ValidationError):
            self.profile.update_profile(
                "Другое имя", "another@example.test", "", "", ""
            )
        self.assertEqual(self.profile.get_profile(), original)

    def test_invalid_phone_does_not_update(self):
        original = self.register()
        self.auth.login(original.email, "StudyPass123")
        with self.assertRaises(ValidationError):
            self.profile.update_profile(original.name, original.email, "abc", "", "")
        self.assertEqual(self.profile.get_profile(), original)

    def test_deleted_user_ends_session(self):
        user = self.register()
        self.auth.login(user.email, "StudyPass123")
        self.database.rows.clear()
        with self.assertRaises(SessionRequiredError):
            self.profile.get_profile()
        self.assertFalse(self.auth.authenticated)

    def test_failed_profile_load_during_login_does_not_leave_session(self):
        user = self.register()
        with patch.object(
            self.database, "user_by_id", side_effect=DatabaseError("Сервер недоступен")
        ):
            with self.assertRaises(DatabaseError):
                self.auth.login(user.email, "StudyPass123")
        self.assertFalse(self.auth.authenticated)


class ValidationTests(unittest.TestCase):
    def test_bad_emails(self):
        for email in [
            "",
            "a@",
            "a@b",
            ".a@example.test",
            "a..b@example.test",
            "a@-example.test",
            "a@exam ple.test",
        ]:
            with self.subTest(email=email), self.assertRaises(ValidationError):
                validate_email(email)

    def test_bad_names(self):
        for name in ["", "  ", "1", "1234", "a" * 121]:
            with self.subTest(name=name), self.assertRaises(ValidationError):
                validate_name(name)

    def test_optional_phone(self):
        self.assertEqual(validate_phone(""), "")
        self.assertEqual(validate_phone(" +7 (700) 123-45-67 "), "+7 (700) 123-45-67")
        with self.assertRaises(ValidationError):
            validate_phone("+" + " " * 41 + "1234567")

    def test_verification_rejects_wrong_password(self):
        digest, salt, count = hash_password("Correct123")
        self.assertTrue(verify_password("Correct123", digest, salt, count))
        self.assertFalse(verify_password("Wrong123", digest, salt, count))
        self.assertFalse(verify_password("Correct123", digest, "invalid hex", count))
