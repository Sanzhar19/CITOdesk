"""Одноразовые коды: 10 минут, 5 попыток, повторная отправка через 60 секунд.

Коды хранятся в хешированном виде в памяти процесса, после перезапуска нужно
запросить новый код через вход. Подтверждённая почта сохраняется в SQL Server.
"""

from dataclasses import dataclass
import secrets
from threading import RLock
import time

from citodesk.errors import EmailError, ValidationError
from citodesk.models import User
from citodesk.security import hash_password, verify_password
from citodesk.validation import validate_email, validate_name, validate_password


@dataclass(frozen=True)
class VerificationTicket:
    token: str
    email: str


@dataclass
class PendingCode:
    user_id: int
    email: str
    digest: str
    salt: str
    iterations: int
    expires_at: float
    attempts: int = 0


class VerificationService:
    def __init__(self, database, mailer, clock=time.monotonic):
        self.database = database
        self.mailer = mailer
        self.clock = clock
        self.codes: dict[str, PendingCode] = {}
        self.last_sent: dict[int, float] = {}
        self.lock = RLock()

    def issue(self, user: User) -> VerificationTicket:
        with self.lock:
            now = self.clock()
            self.codes = {
                token: code
                for token, code in self.codes.items()
                if code.expires_at > now
            }
            self.last_sent = {
                key: sent for key, sent in self.last_sent.items() if now - sent < 600
            }
            last_sent = self.last_sent.get(user.id)
            if last_sent is not None and now - last_sent < 60:
                raise ValidationError(
                    "Повторный код можно запросить через 60 секунд после отправки."
                )
            code = f"{secrets.randbelow(1_000_000):06d}"
            digest, salt, iterations = hash_password(code)
            self.last_sent[user.id] = now
            self.mailer.send_verification(user.email, code)
            self.codes = {
                token: pending
                for token, pending in self.codes.items()
                if pending.user_id != user.id
            }
            token = secrets.token_urlsafe(32)
            self.codes[token] = PendingCode(
                user.id, user.email, digest, salt, iterations, self.clock() + 600
            )
            return VerificationTicket(token, user.email)

    def resend(self, ticket: VerificationTicket) -> VerificationTicket:
        with self.lock:
            pending = self.codes.get(ticket.token)
            if pending is None:
                raise ValidationError(
                    "Сеанс подтверждения завершён. Войдите заново для отправки кода."
                )
            user = self.database.user_by_id(pending.user_id)
            if not user or user.email != pending.email:
                raise ValidationError("Данные аккаунта изменились. Войдите заново.")
            return self.issue(user)

    def confirm(self, ticket: VerificationTicket, code: str) -> User:
        with self.lock:
            pending = self.codes.get(ticket.token)
            if not pending:
                raise ValidationError(
                    "Код недействителен. Запросите новый код через вход."
                )
            if self.clock() >= pending.expires_at:
                raise ValidationError("Срок действия кода истёк. Запросите новый код.")
            if pending.attempts >= 5:
                raise ValidationError(
                    "Использованы все 5 попыток. Запросите новый код."
                )
            pending.attempts += 1
            code = code.strip()
            if (
                len(code) != 6
                or not code.isascii()
                or not code.isdigit()
                or not verify_password(
                    code, pending.digest, pending.salt, pending.iterations
                )
            ):
                raise ValidationError(
                    f"Неверный код. Осталось попыток: {5 - pending.attempts}."
                )
            user = self.database.verify_email(pending.user_id, pending.email)
            if not user:
                raise ValidationError(
                    "Аккаунт не найден или почта изменилась. Войдите заново."
                )
            del self.codes[ticket.token]
            return user


class RegistrationService:
    def __init__(self, database, verification: VerificationService):
        self.database = database
        self.verification = verification

    def register(self, name, email, password, confirmation) -> VerificationTicket:
        name = validate_name(name)
        email = validate_email(email)
        validate_password(password, confirmation)
        self.verification.mailer.validate_config()
        digest, salt, iterations = hash_password(password)
        user = self.database.add_user(
            name, email, digest, salt, iterations, password_display=password
        )
        try:
            return self.verification.issue(user)
        except EmailError as error:
            raise EmailError(
                "Аккаунт создан, но письмо отправить не удалось. Для повторной отправки войдите с указанными почтой и паролем. Проверьте настройки SMTP."
            ) from error
