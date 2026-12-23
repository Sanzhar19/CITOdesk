"""Microsoft SQL Server через ODBC. Отдельное соединение на операцию."""

from contextlib import contextmanager
from datetime import timezone

import pyodbc

from citodesk.config import DatabaseConfig
from citodesk.clinic_database import ClinicRepository
from citodesk.expert_database import ExpertRepository
from citodesk.operations_database import OperationsRepository
from citodesk.errors import (
    DatabaseError,
    DuplicateEmailError,
    PermissionDeniedError,
    ValidationError,
)
from citodesk.models import User

PUBLIC_FIELDS = "id, name, email, phone, position, department, created_at, role, email_verified, doctor_id"
INSERTED_FIELDS = ", ".join("INSERTED." + field for field in PUBLIC_FIELDS.split(", "))


def public_user(row) -> User | None:
    if row is None:
        return None
    values = {key: row.get(key) for key in PUBLIC_FIELDS.split(", ")}
    created = values["created_at"]
    if not isinstance(created, str):
        values["created_at"] = created.replace(tzinfo=timezone.utc).isoformat()
    return User(**values)


class Database(ExpertRepository, OperationsRepository, ClinicRepository):
    def __init__(self, config: DatabaseConfig):
        self.config = config

    @contextmanager
    def connection(self):
        connection = None
        try:
            connection = pyodbc.connect(
                self.config.connection_string(), timeout=5, autocommit=False
            )
            connection.timeout = 10
            yield connection
            connection.commit()
        except pyodbc.Error as error:
            if connection is not None:
                try:
                    connection.rollback()
                except pyodbc.Error:
                    pass
            state = str(error.args[0]) if error.args else ""
            detail = str(error.args[1]) if len(error.args) > 1 else ""
            if state == "23000" and ("(2601)" in detail or "(2627)" in detail):
                if "UQ_patients_iin" in detail:
                    raise ValidationError(
                        "Пациент с таким ИИН уже зарегистрирован."
                    ) from error
                raise DuplicateEmailError(
                    "Эта почта уже зарегистрирована. Укажите другую почту или войдите в аккаунт."
                ) from error
            if state == "23000" and "(547)" in detail:
                raise ValidationError(
                    "Операция нарушает связи данных. Обновите список; карточки с историей приёмов удалять нельзя."
                ) from error
            if state == "42S02":
                message = "Таблицы приложения не найдены. Закройте приложение и запустите install.cmd для подготовки таблиц."
            elif state == "42S22":
                message = "Схема базы устарела. Закройте приложение и запустите install.cmd для обновления без удаления данных."
            elif state == "28000":
                message = "SQL Server отклонил вход. Проверьте способ авторизации, права пользователя и имя базы."
            elif state in {"IM002", "IM003"}:
                message = "Не найден ODBC-драйвер SQL Server. Закройте приложение и запустите install.cmd для установки драйвера."
            else:
                message = "Не удалось подключиться к базе или выполнить операцию в SQL Server. Закройте приложение и запустите install.cmd. Если ошибка повторится, передайте файл .setup/install.log."
            raise DatabaseError(message) from error
        except Exception:
            if connection is not None:
                try:
                    connection.rollback()
                except pyodbc.Error:
                    pass
            raise
        finally:
            if connection is not None:
                connection.close()

    def _query_one(self, sql: str, parameters: tuple = ()) -> dict | None:
        with self.connection() as connection:
            cursor = connection.cursor()
            try:
                cursor.execute(sql, parameters)
                row = cursor.fetchone()
                columns = [column[0] for column in cursor.description]
                return dict(zip(columns, row)) if row is not None else None
            finally:
                cursor.close()

    def check_connection(self) -> None:
        self._query_one(
            "SELECT TOP (1) id, role, email_verified, password_display, doctor_id FROM dbo.users"
        )
        self._query_one("SELECT TOP (1) id, revision FROM dbo.patients")
        self._query_one(
            "SELECT TOP (1) id, specialty, consultation_fee FROM dbo.doctors"
        )
        self._query_one("SELECT TOP (1) id, revision FROM dbo.appointments")
        self._query_one("SELECT TOP (1) id FROM dbo.catalog")
        self._query_one("SELECT TOP (1) id FROM dbo.audit_log")
        self._query_one("SELECT TOP (1) request_key FROM dbo.invoices")
        self._query_one("SELECT TOP (1) catalog_id FROM dbo.invoice_lines")
        self._query_one("SELECT TOP (1) id FROM dbo.expert_sessions")

    def add_user(
        self,
        name: str,
        email: str,
        digest: str,
        salt: str,
        iterations: int,
        password_display=None,
    ) -> User:
        row = self._query_one(
            "INSERT INTO dbo.users (name, email, password_hash, password_salt, password_iterations, password_display, role) "
            f"OUTPUT {INSERTED_FIELDS} VALUES (?, ?, ?, ?, ?, ?, N'employee')",
            (name, email, digest, salt, iterations, password_display),
        )
        return public_user(row)

    def list_users(self) -> list[User]:
        with self.connection() as connection:
            cursor = connection.cursor()
            try:
                cursor.execute(
                    f"SELECT {PUBLIC_FIELDS} FROM dbo.users ORDER BY name, id"
                )
                columns = [column[0] for column in cursor.description]
                return [
                    public_user(dict(zip(columns, row))) for row in cursor.fetchall()
                ]
            finally:
                cursor.close()

    def create_initial_admin(
        self,
        name: str,
        email: str,
        digest: str,
        salt: str,
        iterations: int,
        password_display=None,
    ) -> User:
        """Однократная локальная настройка оператором через tools.create_admin.

        Блокировка таблицы сериализует одновременные попытки первоначальной настройки.
        Этот метод не подключён к GUI и не создаёт дополнительных администраторов.
        """
        with self.connection() as connection:
            cursor = connection.cursor()
            try:
                cursor.execute(
                    "SELECT TOP (1) id FROM dbo.users WITH (TABLOCKX, HOLDLOCK) WHERE role = N'admin'"
                )
                if cursor.fetchone() is not None:
                    raise PermissionDeniedError(
                        "Администратор уже создан. Повторная первоначальная настройка запрещена."
                    )
                cursor.execute(
                    "INSERT INTO dbo.users (name, email, password_hash, password_salt, password_iterations, password_display, role, email_verified) "
                    f"OUTPUT {INSERTED_FIELDS} VALUES (?, ?, ?, ?, ?, ?, N'admin', 1)",
                    (name, email, digest, salt, iterations, password_display),
                )
                row = cursor.fetchone()
                columns = [column[0] for column in cursor.description]
                return public_user(dict(zip(columns, row)))
            finally:
                cursor.close()

    def verify_email(self, user_id: int, email: str) -> User | None:
        return public_user(
            self._query_one(
                f"UPDATE dbo.users SET email_verified = 1 OUTPUT {INSERTED_FIELDS} WHERE id = ? AND email = ?",
                (user_id, email),
            )
        )

    def credentials_by_email(self, email: str):
        return self._query_one("SELECT * FROM dbo.users WHERE email = ?", (email,))

    def remember_password(self, user_id, password):
        self._query_one(
            "UPDATE dbo.users SET password_display=? OUTPUT INSERTED.id WHERE id=? AND password_display IS NULL",
            (password, user_id),
        )

    def user_by_id(self, user_id: int) -> User | None:
        return public_user(
            self._query_one(
                f"SELECT {PUBLIC_FIELDS} FROM dbo.users WHERE id = ?", (user_id,)
            )
        )

    def update_user(
        self,
        user_id: int,
        name: str,
        email: str,
        phone: str,
        position: str,
        department: str,
    ) -> User | None:
        return public_user(
            self._query_one(
                "UPDATE dbo.users SET name = ?, email = ?, phone = ?, position = ?, department = ? "
                f"OUTPUT {INSERTED_FIELDS} WHERE id = ?",
                (name, email, phone, position, department, user_id),
            )
        )
