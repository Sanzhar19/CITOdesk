"""Изолированное хранилище исключительно для тестов; приложение его не использует."""

from datetime import datetime, timezone
from threading import RLock

from citodesk.errors import DuplicateEmailError, PermissionDeniedError
from citodesk.models import User
from tests.clinic_fakes import MemoryClinicRepository


class MemoryDatabase(MemoryClinicRepository):
    def __init__(self):
        self.rows = {}
        self.counter = 0
        self.lock = RLock()
        self.patients = {}
        self.doctors = {}
        self.appointments = {}

    @staticmethod
    def _public(row):
        return User(**{key: row[key] for key in User.__dataclass_fields__})

    def add_user(self, name, email, digest, salt, iterations, password_display=None):
        with self.lock:
            if self.credentials_by_email(email):
                raise DuplicateEmailError("Эта почта уже зарегистрирована.")
            self.counter += 1
            row = dict(
                id=self.counter,
                name=name,
                email=email,
                password_hash=digest,
                password_salt=salt,
                password_iterations=iterations,
                phone="",
                position="",
                department="",
                created_at=datetime.now(timezone.utc).isoformat(),
                role="employee",
                email_verified=False,
                password_display=password_display,
                doctor_id=None,
            )
            self.rows[self.counter] = row
            return self._public(row)

    def verify_email(self, user_id, email):
        with self.lock:
            row = self.rows.get(user_id)
            if not row or row["email"] != email:
                return None
            row["email_verified"] = True
            return self._public(row)

    def create_initial_admin(
        self, name, email, digest, salt, iterations, password_display=None
    ):
        with self.lock:
            if any(row["role"] == "admin" for row in self.rows.values()):
                raise PermissionDeniedError("Администратор уже создан.")
            user = self.add_user(
                name, email, digest, salt, iterations, password_display=password_display
            )
            self.rows[user.id].update(role="admin", email_verified=True)
            return self.user_by_id(user.id)

    def list_users(self):
        with self.lock:
            return [self._public(row) for row in self.rows.values()]

    def remember_password(self, user_id, password):
        with self.lock:
            if self.rows[user_id].get("password_display") is None:
                self.rows[user_id]["password_display"] = password

    def credentials_by_email(self, email):
        with self.lock:
            return next(
                (
                    row.copy()
                    for row in self.rows.values()
                    if row["email"].casefold() == email.casefold()
                ),
                None,
            )

    def user_by_id(self, user_id):
        with self.lock:
            row = self.rows.get(user_id)
            return self._public(row) if row else None

    def update_user(self, user_id, name, email, phone, position, department):
        with self.lock:
            duplicate = self.credentials_by_email(email)
            if duplicate and duplicate["id"] != user_id:
                raise DuplicateEmailError("Эта почта уже используется.")
            if user_id not in self.rows:
                return None
            self.rows[user_id].update(
                name=name,
                email=email,
                phone=phone,
                position=position,
                department=department,
            )
            return self._public(self.rows[user_id])


class FakeMailer:
    def __init__(self):
        self.messages = []

    def validate_config(self):
        pass

    def send_verification(self, recipient, code):
        self.messages.append((recipient, code))


class FakeAI:
    def answer(self, question):
        return "Откройте «Личный профиль» и нажмите «Редактировать профиль»."
