import json
from urllib.error import HTTPError
import unittest
from unittest.mock import MagicMock, patch

from citodesk.ai import AIClient, AIConfig
from citodesk.errors import (
    AIError,
    EmailError,
    EmailNotVerifiedError,
    PermissionDeniedError,
    SessionRequiredError,
    ValidationError,
)
from citodesk.mail import MailConfig, MailSender
from citodesk.security import hash_password
from citodesk.services import AuthService, ProfileService, StaffService
from citodesk.verification import RegistrationService, VerificationService
from tests.fakes import FakeMailer, MemoryDatabase


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.storage = MemoryDatabase()
        self.mailer = FakeMailer()
        self.now = 1000.0
        self.verification = VerificationService(
            self.storage, self.mailer, clock=lambda: self.now
        )
        self.registration = RegistrationService(self.storage, self.verification)

    def register(self):
        return self.registration.register(
            "Сотрудник", "employee@example.test", "Password123", "Password123"
        )

    def test_email_must_be_confirmed_before_login(self):
        ticket = self.register()
        auth = AuthService(self.storage)
        with self.assertRaises(EmailNotVerifiedError):
            auth.login(ticket.email, "Password123")
        self.assertFalse(auth.authenticated)
        self.verification.confirm(ticket, self.mailer.messages[-1][1])
        self.assertTrue(auth.login(ticket.email, "Password123").email_verified)

    def test_code_is_one_time_and_not_stored_as_plaintext(self):
        ticket = self.register()
        code = self.mailer.messages[-1][1]
        pending = self.verification.codes[ticket.token]
        self.assertNotIn(code, [pending.digest, pending.salt])
        self.verification.confirm(ticket, code)
        with self.assertRaises(ValidationError):
            self.verification.confirm(ticket, code)

    def test_expired_code_cannot_confirm(self):
        ticket = self.register()
        self.now += 601
        with self.assertRaisesRegex(ValidationError, "истёк"):
            self.verification.confirm(ticket, self.mailer.messages[-1][1])
        self.assertFalse(self.storage.user_by_id(1).email_verified)

    def test_five_failed_attempts_block_even_the_correct_code(self):
        ticket = self.register()
        for _ in range(5):
            with self.assertRaises(ValidationError):
                self.verification.confirm(ticket, "abcdef")
        with self.assertRaisesRegex(ValidationError, "5 попыток"):
            self.verification.confirm(ticket, self.mailer.messages[-1][1])

    def test_resend_cooldown_and_old_code_ticket_invalidated(self):
        ticket = self.register()
        with self.assertRaisesRegex(ValidationError, "60 секунд"):
            self.verification.resend(ticket)
        self.now += 61
        new_ticket = self.verification.resend(ticket)
        self.assertNotEqual(ticket.token, new_ticket.token)
        with self.assertRaises(ValidationError):
            self.verification.confirm(ticket, self.mailer.messages[0][1])
        self.verification.confirm(new_ticket, self.mailer.messages[-1][1])

    def test_smtp_failure_never_activates_account(self):
        with patch.object(
            self.mailer, "send_verification", side_effect=EmailError("Mail failed")
        ):
            with self.assertRaises(EmailError):
                self.register()
        self.assertFalse(self.storage.user_by_id(1).email_verified)
        self.assertFalse(self.verification.codes)


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.storage = MemoryDatabase()
        self.admin = self.storage.create_initial_admin(
            "Администратор", "admin@example.test", *hash_password("AdminPass123")
        )
        self.auth = AuthService(self.storage)
        self.staff = StaffService(self.auth)

    def test_initial_admin_cannot_be_created_twice(self):
        with self.assertRaises(PermissionDeniedError):
            self.storage.create_initial_admin(
                "Второй", "second@example.test", *hash_password("AdminPass123")
            )

    def test_unauthenticated_cannot_create_or_list(self):
        with self.assertRaises(SessionRequiredError):
            self.staff.create_employee(
                "Сотрудник", "staff@example.test", "Password123", "Password123"
            )
        with self.assertRaises(SessionRequiredError):
            self.staff.list_users()

    def test_employee_cannot_create_users_or_promote_themselves(self):
        self.auth.login(self.admin.email, "AdminPass123")
        user = self.staff.create_employee(
            "Сотрудник", "staff@example.test", "Password123", "Password123"
        )
        self.assertEqual(user.role, "employee")
        self.storage.verify_email(user.id, user.email)
        self.auth.logout()
        self.auth.login(user.email, "Password123")
        with self.assertRaises(PermissionDeniedError):
            self.staff.create_employee(
                "Другой", "other@example.test", "Password123", "Password123"
            )
        result = ProfileService(self.auth).update_profile(
            user.name, user.email, "", "Администратор", ""
        )
        self.assertFalse(result.is_admin)

    def test_role_is_checked_again_after_revocation(self):
        self.auth.login(self.admin.email, "AdminPass123")
        self.storage.rows[self.admin.id]["role"] = "employee"
        with self.assertRaises(PermissionDeniedError):
            self.staff.list_users()


class ExternalServiceTests(unittest.TestCase):
    def test_mail_uses_tls_and_sends_code_without_password(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.send_message.return_value = {}
        config = MailConfig(
            "smtp.example.test",
            587,
            "starttls",
            "sender",
            "secret-app-password",
            "sender@example.test",
        )
        with patch("citodesk.mail.smtplib.SMTP", return_value=connection):
            MailSender(config).send_verification("employee@example.test", "123456")
        connection.starttls.assert_called_once()
        message = connection.send_message.call_args.args[0]
        self.assertIn("123456", message.get_content())
        self.assertNotIn("secret-app-password", message.as_string())

    def test_smtp_error_is_not_reported_as_success(self):
        config = MailConfig("smtp.example.test", sender="sender@example.test")
        with patch("citodesk.mail.smtplib.SMTP", side_effect=OSError("offline")):
            with self.assertRaises(EmailError):
                MailSender(config).send_verification("employee@example.test", "123456")

    def test_missing_ai_key_does_not_make_request(self):
        with patch("citodesk.ai.urlopen") as request:
            with self.assertRaises(AIError):
                AIClient(AIConfig()).answer("Как изменить профиль?")
            request.assert_not_called()

    def test_ai_sends_only_question_and_static_help(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps(
            {"choices": [{"message": {"content": "Ответ"}}]}
        ).encode()
        with patch("citodesk.ai.urlopen", return_value=response) as send:
            answer = AIClient(AIConfig("test-key")).answer("Как изменить профиль?")
        self.assertEqual(answer, "Ответ")
        payload = json.loads(send.call_args.args[0].data)
        self.assertEqual(len(payload["messages"]), 2)
        self.assertEqual(payload["messages"][1]["content"], "Как изменить профиль?")
        self.assertNotIn("test-key", repr(AIConfig("test-key")))

    def test_ai_rate_limit_is_actionable(self):
        error = HTTPError("https://api.groq.com", 429, "limited", {}, None)
        with patch("citodesk.ai.urlopen", side_effect=error):
            with self.assertRaisesRegex(AIError, "лимит"):
                AIClient(AIConfig("test-key")).answer("Как изменить профиль?")
