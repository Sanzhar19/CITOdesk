from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from dotenv import dotenv_values
import pyodbc

from citodesk.config import DatabaseConfig, PROJECT_ROOT
from citodesk.errors import DatabaseError
from tools.setup_database import (
    LOCALDB_SERVER,
    initialize,
    is_default_local,
    probe,
    select_driver,
)


class DatabaseSetupTests(unittest.TestCase):
    def test_missing_driver(self):
        with patch("tools.setup_database.pyodbc.drivers", return_value=[]):
            self.assertEqual(probe(DatabaseConfig())["status"], "missing_driver")

    def test_installed_driver_17_can_be_selected(self):
        config = select_driver(DatabaseConfig(), ["ODBC Driver 17 for SQL Server"])
        self.assertEqual(config.driver, "ODBC Driver 17 for SQL Server")

    def test_ready_server_does_not_request_localdb(self):
        with (
            patch(
                "tools.setup_database.pyodbc.drivers",
                return_value=["ODBC Driver 18 for SQL Server"],
            ),
            patch("tools.setup_database.Database.check_connection"),
        ):
            self.assertEqual(probe(DatabaseConfig())["status"], "ready")

    def test_missing_default_server_requests_localdb(self):
        with (
            patch(
                "tools.setup_database.pyodbc.drivers",
                return_value=["ODBC Driver 18 for SQL Server"],
            ),
            patch(
                "tools.setup_database.Database.check_connection",
                side_effect=DatabaseError("offline"),
            ),
            patch(
                "tools.setup_database.pyodbc.connect",
                side_effect=pyodbc.Error("08001", "offline"),
            ),
        ):
            self.assertEqual(probe(DatabaseConfig())["status"], "localdb_needed")

    def test_remote_server_is_never_replaced(self):
        config = replace(DatabaseConfig(), server="clinic.example.test")
        self.assertFalse(is_default_local(config))
        with (
            patch(
                "tools.setup_database.pyodbc.drivers",
                return_value=["ODBC Driver 18 for SQL Server"],
            ),
            patch(
                "tools.setup_database.Database.check_connection",
                side_effect=DatabaseError("offline"),
            ),
            patch(
                "tools.setup_database.pyodbc.connect",
                side_effect=pyodbc.Error("08001", "offline"),
            ),
        ):
            self.assertEqual(probe(config)["status"], "remote_error")

    def test_initialization_preserves_smtp_and_ai_secrets(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            env = folder / ".env"
            env.write_text(
                "MSSQL_SERVER=localhost\nMSSQL_AUTH=windows\nSMTP_PASSWORD=example-test-secret\nGROQ_API_KEY=example-test-key\n",
                encoding="utf-8",
            )
            with (
                patch.dict("os.environ", {}, clear=True),
                patch(
                    "tools.setup_database.pyodbc.drivers",
                    return_value=["ODBC Driver 18 for SQL Server"],
                ),
                patch("tools.setup_database.Database.check_connection") as check,
                patch("tools.setup_database.pyodbc.connect") as connect,
            ):
                initialize(folder, use_localdb=True)
            values = dotenv_values(env, encoding="utf-8-sig")
            self.assertEqual(values["MSSQL_SERVER"], LOCALDB_SERVER)
            self.assertEqual(values["SMTP_PASSWORD"], "example-test-secret")
            self.assertEqual(values["GROQ_API_KEY"], "example-test-key")
            self.assertEqual(check.call_count, 2)
            connect.assert_not_called()

    def test_missing_schema_uses_non_destructive_script(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "database").mkdir()
            (folder / ".env").write_text("MSSQL_SERVER=localhost\n", encoding="utf-8")
            (folder / "database/schema.sql").write_bytes(
                (PROJECT_ROOT / "database/schema.sql").read_bytes()
            )
            connection = MagicMock()
            connection.cursor.return_value.nextset.return_value = False
            with (
                patch.dict("os.environ", {}, clear=True),
                patch(
                    "tools.setup_database.pyodbc.drivers",
                    return_value=["ODBC Driver 18 for SQL Server"],
                ),
                patch(
                    "tools.setup_database.Database.check_connection",
                    side_effect=[DatabaseError("missing"), None],
                ),
                patch("tools.setup_database.pyodbc.connect", return_value=connection),
            ):
                initialize(folder, use_localdb=True)
            queries = [
                call.args[0]
                for call in connection.cursor.return_value.execute.call_args_list
            ]
            self.assertTrue(any("CREATE DATABASE" in query for query in queries))
            # Role migration replaces a CHECK constraint; it never drops data.
            self.assertFalse(
                any(
                    "DROP TABLE" in query
                    or "DROP DATABASE" in query
                    or "DELETE " in query
                    or "TRUNCATE " in query
                    for query in queries
                )
            )
            connection.close.assert_called_once()
