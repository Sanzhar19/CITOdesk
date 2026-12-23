"""Настройка SQL Server для install.cmd без необходимости запускать SSMS."""

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import re

from dotenv import dotenv_values, set_key
import pyodbc

from citodesk.config import DatabaseConfig, PROJECT_ROOT
from citodesk.database import Database
from citodesk.errors import AppError

LOCALDB_SERVER = r"(localdb)\CITOdesk"
DEFAULT_LOCAL_SERVERS = {
    "localhost",
    ".",
    "127.0.0.1",
    r"(localdb)\citodesk",
    r"(localdb)\mssqllocaldb",
}


def read_config(project_root: Path) -> DatabaseConfig:
    values = dotenv_values(project_root / ".env", encoding="utf-8-sig")
    defaults = DatabaseConfig()
    options = {}
    for field in DatabaseConfig.__dataclass_fields__:
        key = "MSSQL_" + field.upper()
        options[field] = os.getenv(key, values.get(key) or getattr(defaults, field))
    return DatabaseConfig(**options)


def select_driver(
    config: DatabaseConfig, installed: list[str]
) -> DatabaseConfig | None:
    if config.driver in installed:
        return config
    for name in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server"):
        if name in installed:
            return replace(config, driver=name)
    return None


def is_default_local(config: DatabaseConfig) -> bool:
    return (
        config.auth.casefold() == "windows"
        and config.server.strip().casefold() in DEFAULT_LOCAL_SERVERS
    )


def probe(config: DatabaseConfig) -> dict:
    selected = select_driver(config, pyodbc.drivers())
    if selected is None:
        return {
            "status": "missing_driver",
            "message": "Нужен 64-разрядный ODBC Driver 18 for SQL Server.",
        }
    try:
        Database(selected).check_connection()
        return {"status": "ready", "message": "SQL Server доступен."}
    except AppError:
        pass
    try:
        connection = pyodbc.connect(
            replace(selected, database="master").connection_string(),
            timeout=4,
            autocommit=True,
        )
        connection.close()
        return {
            "status": "create_schema",
            "message": "Сервер доступен. Нужно подготовить базу или таблицу.",
        }
    except (AppError, pyodbc.Error):
        if is_default_local(selected):
            return {
                "status": "localdb_needed",
                "message": "Нужен отдельный локальный экземпляр SQL Server LocalDB.",
            }
        return {
            "status": "remote_error",
            "message": "Указанный SQL Server недоступен. Проверьте MSSQL_SERVER, способ входа и права в .env. Пользовательский сервер автоматически не заменяется.",
        }


def initialize(project_root: Path = PROJECT_ROOT, use_localdb: bool = False) -> None:
    config = read_config(project_root)
    selected = select_driver(config, pyodbc.drivers())
    if selected is None:
        raise ValueError("ODBC Driver для SQL Server не установлен.")
    if use_localdb:
        if not is_default_local(selected):
            raise ValueError(
                "Автоматическая замена пользовательского сервера запрещена. Настройте подключение в .env вручную."
            )
        selected = replace(
            selected,
            server=LOCALDB_SERVER,
            auth="windows",
            user="",
            password="",
            trust_server_certificate="yes",
        )
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", selected.database):
        raise ValueError(
            "Для автоматической настройки имя базы должно содержать только латинские буквы, цифры и _."
        )

    ready = False
    try:
        Database(selected).check_connection()
        ready = True
    except AppError:
        pass
    if not ready:
        sql = (project_root / "database/schema.sql").read_text(encoding="utf-8-sig")
        # Имя базы проверено выше; структура скрипта остаётся исходной.
        sql = sql.replace("CITOdesk", selected.database)
        connection = pyodbc.connect(
            replace(selected, database="master").connection_string(),
            timeout=15,
            autocommit=True,
        )
        try:
            cursor = connection.cursor()
            try:
                for batch in re.split(
                    r"^\s*GO\s*$", sql, flags=re.MULTILINE | re.IGNORECASE
                ):
                    if batch.strip():
                        cursor.execute(batch)
                        while cursor.nextset():
                            pass
            finally:
                cursor.close()
        finally:
            connection.close()
    Database(selected).check_connection()
    path = project_root / ".env"
    updates = {"MSSQL_DRIVER": selected.driver}
    if use_localdb:
        updates.update(
            MSSQL_SERVER=selected.server,
            MSSQL_AUTH="windows",
            MSSQL_USER="",
            MSSQL_PASSWORD="",
            MSSQL_TRUST_SERVER_CERTIFICATE="yes",
        )
    for key, value in updates.items():
        set_key(path, key, value, quote_mode="always", encoding="utf-8-sig")
    print(
        "SQL Server: сотрудники, пациенты, врачи и приёмы готовы. Настройки почты и ИИ сохранены."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--use-localdb", action="store_true")
    args = parser.parse_args()
    try:
        if args.probe:
            print(json.dumps(probe(read_config(PROJECT_ROOT)), ensure_ascii=True))
        elif args.initialize:
            initialize(use_localdb=args.use_localdb)
        else:
            parser.error("Выберите --probe или --initialize")
        return 0
    except (AppError, ValueError, OSError, pyodbc.Error):
        # Не печатаем строку подключения или содержимое .env.
        print(
            "Не удалось подготовить SQL Server. Проверьте доступность экземпляра, права пользователя и настройки .env. Подробности установки компонентов: .setup/install.log."
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
