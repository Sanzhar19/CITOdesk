"""Прикладная логика, независимая от PySide6 и элементов интерфейса."""

from threading import RLock

from citodesk.database import Database
from citodesk.errors import (
    AuthenticationError,
    EmailNotVerifiedError,
    PermissionDeniedError,
    SessionRequiredError,
    ValidationError,
)
from citodesk.models import User
from citodesk.security import hash_password, verify_password
from citodesk.validation import (
    validate_email,
    validate_name,
    validate_optional_text,
    validate_password,
    validate_phone,
)


class AuthService:
    def __init__(self, database: Database):
        self.database = database
        self._user_id: int | None = None
        self._password_stamp = None
        self._lock = RLock()
        # Выполняем одинаковую дорогую проверку даже для неизвестной почты.
        self._dummy_hash, self._dummy_salt, self._dummy_iterations = hash_password(
            "unused-dummy-1938"
        )

    @property
    def authenticated(self) -> bool:
        with self._lock:
            return self._user_id is not None

    def login(self, email: str, password: str) -> User:
        email = validate_email(email)
        if not password:
            raise AuthenticationError("Введите пароль.")
        if len(password) > 128:
            raise AuthenticationError("Неверная почта или пароль.")
        with self._lock:
            self._user_id = None
            row = self.database.credentials_by_email(email)
            valid = verify_password(
                password,
                row["password_hash"] if row else self._dummy_hash,
                row["password_salt"] if row else self._dummy_salt,
                row["password_iterations"] if row else self._dummy_iterations,
            )
            if not row or not valid:
                raise AuthenticationError(
                    "Неверная почта или пароль. Проверьте введённые данные."
                )
            user = self.database.user_by_id(row["id"])
            if user is None:
                raise AuthenticationError("Пользователь не найден. Повторите вход.")
            if not user.email_verified:
                raise EmailNotVerifiedError(user)
            self.database.remember_password(user.id, password)
            self._user_id = user.id
            self._password_stamp = row["password_hash"]
            return user

    def require_user(self) -> User:
        with self._lock:
            if self._user_id is None:
                raise SessionRequiredError("Для доступа к данным войдите в приложение.")
            user = self.database.user_by_id(self._user_id)
            if user is None:
                self._user_id = None
                raise SessionRequiredError("Сеанс завершён. Войдите заново.")
            if not user.email_verified:
                self._user_id = None
                raise SessionRequiredError("Подтвердите почту и войдите заново.")
            current = self.database.credentials_by_email(user.email)
            if self._password_stamp and (
                not current or current["password_hash"] != self._password_stamp
            ):
                self._user_id = None
                raise SessionRequiredError("Пароль изменён. Войдите заново.")
            return user

    def logout(self) -> None:
        with self._lock:
            self._user_id = None
            self._password_stamp = None

    def require_admin(self) -> User:
        user = self.require_user()
        if not user.is_admin:
            raise PermissionDeniedError("Доступ разрешён только администратору.")
        return user


class StaffService:
    """Создание сотрудников доступно только в действующем сеансе администратора."""

    def __init__(self, auth: AuthService):
        self.auth = auth

    def list_users(self) -> list[User]:
        with self.auth._lock:
            self.auth.require_admin()
            return self.auth.database.list_users()

    def create_employee(
        self, name: str, email: str, password: str, confirmation: str
    ) -> User:
        with self.auth._lock:
            self.auth.require_admin()
            name = validate_name(name)
            email = validate_email(email)
            validate_password(password, confirmation)
            digest, salt, iterations = hash_password(password)
            # Проверяем роль повторно после хеширования; произвольная роль не принимается.
            self.auth.require_admin()
            return self.auth.database.add_user(
                name, email, digest, salt, iterations, password_display=password
            )


class ProfileService:
    def __init__(self, auth: AuthService):
        self.auth = auth

    def get_profile(self) -> User:
        return self.auth.require_user()

    def update_profile(
        self, name: str, email: str, phone: str, position: str, department: str
    ) -> User:
        name = validate_name(name)
        email = validate_email(email)
        phone = validate_phone(phone)
        position = validate_optional_text(position, "Должность")
        department = validate_optional_text(department, "Отделение")
        # Блокировка не позволяет завершить сеанс в середине сохранения.
        with self.auth._lock:
            user = self.auth.require_user()
            if email != user.email:
                raise ValidationError(
                    "Почта используется для входа. Смена подтверждённой почты будет доступна отдельной процедурой подтверждения."
                )
            updated = self.auth.database.update_user(
                user.id, name, email, phone, position, department
            )
            if updated is None:
                raise SessionRequiredError("Профиль не найден. Войдите заново.")
            return updated
