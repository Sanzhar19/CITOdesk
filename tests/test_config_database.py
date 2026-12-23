from datetime import datetime
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

import pyodbc

from citodesk.config import DatabaseConfig
from citodesk.database import Database, public_user
from citodesk.errors import DatabaseError, DuplicateEmailError


class ConnectionTests(unittest.TestCase):
    def test_reading_settings_does_not_freeze_old_server_in_environment(self):
        with (
            TemporaryDirectory() as directory,
            patch.dict(os.environ, {}, clear=True),
            patch("citodesk.config.PROJECT_ROOT", Path(directory)),
        ):
            env = Path(directory) / ".env"
            env.write_text("MSSQL_SERVER=localhost\n", encoding="utf-8")
            self.assertEqual(DatabaseConfig.from_environment().server, "localhost")
            self.assertNotIn("MSSQL_SERVER", os.environ)
            env.write_text("MSSQL_SERVER=(localdb)\\CITOdesk\n", encoding="utf-8")
            self.assertEqual(
                DatabaseConfig.from_environment().server, r"(localdb)\CITOdesk"
            )

    def test_explicit_environment_server_has_priority(self):
        with (
            TemporaryDirectory() as directory,
            patch.dict(os.environ, {"MSSQL_SERVER": "explicit-host"}, clear=True),
            patch("citodesk.config.PROJECT_ROOT", Path(directory)),
        ):
            (Path(directory) / ".env").write_text(
                "MSSQL_SERVER=localhost\n", encoding="utf-8"
            )
            self.assertEqual(DatabaseConfig.from_environment().server, "explicit-host")

    def test_windows_connection_and_escaping(self):
        text = DatabaseConfig(
            server="host;bad=1", database="CITOdesk"
        ).connection_string()
        self.assertIn("SERVER={host;bad=1}", text)
        self.assertIn("Trusted_Connection=yes", text)
        self.assertNotIn("PWD=", text)

    def test_sql_password_is_escaped_and_not_in_repr(self):
        config = DatabaseConfig(auth="sql", user="user", password="secret;}")
        self.assertIn("PWD={secret;}}}", config.connection_string())
        self.assertNotIn("secret", repr(config))

    def test_sql_auth_requires_credentials(self):
        with self.assertRaises(DatabaseError):
            DatabaseConfig(auth="sql").connection_string()

    def test_duplicate_constraint_is_reported(self):
        with patch(
            "citodesk.database.pyodbc.connect",
            side_effect=pyodbc.IntegrityError("23000", "duplicate (2627)"),
        ):
            with self.assertRaises(DuplicateEmailError):
                Database(DatabaseConfig()).check_connection()

    def test_driver_error_is_actionable(self):
        with patch(
            "citodesk.database.pyodbc.connect",
            side_effect=pyodbc.Error("IM002", "driver missing"),
        ):
            with self.assertRaisesRegex(DatabaseError, "ODBC"):
                Database(DatabaseConfig()).check_connection()

    def test_commit_and_close(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value
        cursor.description = [("id",)]
        cursor.fetchone.return_value = (5,)
        with patch("citodesk.database.pyodbc.connect", return_value=connection):
            result = Database(DatabaseConfig())._query_one(
                "SELECT id FROM dbo.users WHERE id = ?", (5,)
            )
        self.assertEqual(result, {"id": 5})
        cursor.execute.assert_called_once_with(
            "SELECT id FROM dbo.users WHERE id = ?", (5,)
        )
        connection.commit.assert_called_once()
        connection.close.assert_called_once()

    def test_query_error_rolls_back(self):
        connection = MagicMock()
        connection.cursor.return_value.execute.side_effect = pyodbc.Error(
            "42S02", "missing table"
        )
        with patch("citodesk.database.pyodbc.connect", return_value=connection):
            with self.assertRaisesRegex(DatabaseError, "install.cmd"):
                Database(DatabaseConfig()).check_connection()
        connection.rollback.assert_called_once()
        connection.commit.assert_not_called()
        connection.close.assert_called_once()

    def test_public_user_hides_hash_and_adds_utc(self):
        row = dict(
            id=1,
            name="Санжар",
            email="test@example.test",
            phone="",
            position="",
            department="",
            created_at=datetime(2026, 11, 12),
            password_hash="hidden",
            role="employee",
            email_verified=True,
        )
        user = public_user(row)
        self.assertTrue(user.created_at.endswith("+00:00"))
        self.assertFalse(hasattr(user, "password_hash"))
