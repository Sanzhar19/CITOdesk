"""Смена пароля и восстановление по одноразовому коду SMTP."""

from dataclasses import dataclass
import secrets, time
from threading import RLock

from citodesk.errors import AuthenticationError, ValidationError
from citodesk.security import hash_password, verify_password
from citodesk.validation import validate_email, validate_password


@dataclass
class ResetCode:
    email: str
    user_id: int
    old_hash: str
    digest: str
    salt: str
    iterations: int
    expires: float
    attempts: int = 0


class PasswordService:
    def __init__(self, auth, mailer, clock=time.monotonic):
        self.auth = auth
        self.db = auth.database
        self.mailer = mailer
        self.clock = clock
        self.pending = {}
        self.sent = {}
        self.lock = RLock()

    def change(self, old, password, confirmation):
        validate_password(password, confirmation)
        with self.auth._lock:
            user = self.auth.require_user()
            row = self.db.credentials_by_email(user.email)
            if not verify_password(
                old,
                row["password_hash"],
                row["password_salt"],
                row["password_iterations"],
            ):
                raise AuthenticationError("Старый пароль указан неверно.")
            digest, salt, count = hash_password(password)
            if not self.db.update_password(
                user.id, row["password_hash"], digest, salt, count, password
            ):
                raise ValidationError("Пароль уже изменён. Войдите заново.")
            self.db.audit(user.id, "password_changed", "Пароль изменён пользователем")
            self.auth.logout()

    def request(self, email):
        email = validate_email(email)
        with self.lock:
            now = self.clock()
            self.pending = {k: v for k, v in self.pending.items() if v.expires > now}
            self.sent = {k: v for k, v in self.sent.items() if now - v < 600}
            if email in self.sent and now - self.sent[email] < 60:
                raise ValidationError("Повторите запрос через 60 секунд.")
            token = secrets.token_urlsafe(32)
            self.sent[email] = now
            row = self.db.credentials_by_email(email)
            if row and row["email_verified"]:
                code = f"{secrets.randbelow(1000000):06d}"
                digest, salt, count = hash_password(code)
                self.mailer.send_reset(email, code)
                self.pending = {
                    k: v for k, v in self.pending.items() if v.email != email
                }
                self.pending[token] = ResetCode(
                    email,
                    row["id"],
                    row["password_hash"],
                    digest,
                    salt,
                    count,
                    self.clock() + 600,
                )
            return token  # одинаковый ответ для неизвестного и известного адреса

    def confirm(self, token, code, password, confirmation):
        validate_password(password, confirmation)
        with self.lock:
            item = self.pending.get(token)
            if not item or self.clock() >= item.expires or item.attempts >= 5:
                raise ValidationError("Код недействителен или истёк. Запросите новый.")
            item.attempts += 1
            if not verify_password(
                code.strip(), item.digest, item.salt, item.iterations
            ):
                raise ValidationError(
                    f"Неверный код. Осталось попыток: {5 - item.attempts}."
                )
            digest, salt, count = hash_password(password)
            if not self.db.update_password(
                item.user_id, item.old_hash, digest, salt, count, password
            ):
                raise ValidationError("Пароль уже изменён. Запросите новый код.")
            del self.pending[token]
            self.db.audit(item.user_id, "password_reset", "Пароль восстановлен по коду")
