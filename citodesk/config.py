from dataclasses import dataclass, field
import os
import sys
from pathlib import Path

from dotenv import dotenv_values

from citodesk.errors import DatabaseError

PROJECT_ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent.parent
)
RESOURCE_ROOT = Path(getattr(sys, "_MEIPASS", PROJECT_ROOT))


def odbc_value(value: str) -> str:
    """Экранируем в том числе ; и } внутри пароля или имени экземпляра."""
    return "{" + value.replace("}", "}}") + "}"


@dataclass(frozen=True)
class DatabaseConfig:
    server: str = "localhost"
    database: str = "CITOdesk"
    driver: str = "ODBC Driver 18 for SQL Server"
    auth: str = "windows"
    user: str = ""
    password: str = field(default="", repr=False)
    encrypt: str = "yes"
    trust_server_certificate: str = "no"

    @classmethod
    def from_environment(cls):
        # Чтение не меняет окружение: дочерний установщик должен видеть
        # обновлённый .env после настройки LocalDB, а не старый localhost.
        settings = {
            key: value
            for key, value in dotenv_values(
                PROJECT_ROOT / ".env", encoding="utf-8-sig"
            ).items()
            if value is not None
        }
        settings.update(os.environ)
        config = cls(
            server=settings.get("MSSQL_SERVER", "localhost"),
            database=settings.get("MSSQL_DATABASE", "CITOdesk"),
            driver=settings.get("MSSQL_DRIVER", "ODBC Driver 18 for SQL Server"),
            auth=settings.get("MSSQL_AUTH", "windows").strip().lower(),
            user=settings.get("MSSQL_USER", ""),
            password=settings.get("MSSQL_PASSWORD", ""),
            encrypt=settings.get("MSSQL_ENCRYPT", "yes").strip().lower(),
            trust_server_certificate=settings.get(
                "MSSQL_TRUST_SERVER_CERTIFICATE", "no"
            )
            .strip()
            .lower(),
        )
        if config.auth not in {"windows", "sql"}:
            raise DatabaseError(
                "MSSQL_AUTH должен быть windows или sql. Проверьте файл .env."
            )
        if config.encrypt not in {
            "yes",
            "no",
        } or config.trust_server_certificate not in {"yes", "no"}:
            raise DatabaseError(
                "MSSQL_ENCRYPT и MSSQL_TRUST_SERVER_CERTIFICATE должны быть yes или no."
            )
        return config

    def connection_string(self) -> str:
        if self.auth == "sql" and (not self.user or not self.password):
            raise DatabaseError(
                "Для входа SQL Server заполните MSSQL_USER и MSSQL_PASSWORD в файле .env."
            )
        parts = [
            f"DRIVER={odbc_value(self.driver)}",
            f"SERVER={odbc_value(self.server)}",
            f"DATABASE={odbc_value(self.database)}",
            f"Encrypt={self.encrypt}",
            f"TrustServerCertificate={self.trust_server_certificate}",
            "APP=CITOdesk",
        ]
        if self.auth == "windows":
            parts.append("Trusted_Connection=yes")
        else:
            parts.extend(
                [f"UID={odbc_value(self.user)}", f"PWD={odbc_value(self.password)}"]
            )
        return ";".join(parts) + ";"
