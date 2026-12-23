import os
import io
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from tools.localdb_setup import decode_output, ensure_instance, native, print_error_log

PIPE = r"np:\\.\pipe\LOCALDB#TEST\tsql\query"


class LocalDBSetupTests(unittest.TestCase):
    def test_disk_crash_is_explained_and_full_dump_is_saved_outside_console(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            instance = (
                folder / "Microsoft/Microsoft SQL Server Local DB/Instances/CITOdesk"
            )
            instance.mkdir(parents=True)
            raw = b"There have been 256 misaligned log IOs\nDumpCallbackSOS is executing...\n"
            (instance / "error.log").write_bytes(raw)
            output = io.StringIO()
            with (
                patch.dict(os.environ, {"LOCALAPPDATA": directory}),
                patch("tools.localdb_setup.PROJECT_ROOT", folder),
                redirect_stdout(output),
            ):
                print_error_log("CITOdesk")
            self.assertEqual((folder / ".setup/localdb-error.log").read_bytes(), raw)
            self.assertIn("install.cmd -CheckDisk", output.getvalue())
            self.assertNotIn("DumpCallbackSOS", output.getvalue())

    def test_creates_missing_instance_even_when_info_returns_success(self):
        # Реальный SqlLocalDB info MissingInstance возвращает 0 при ошибке.
        with (
            patch(
                "tools.localdb_setup.native",
                side_effect=[
                    "MSSQLLocalDB",
                    "created",
                    "MSSQLLocalDB\nCITOdesk",
                    "started",
                    "Pipe: " + PIPE,
                ],
            ) as command,
            patch(
                "tools.localdb_setup.pyodbc.drivers",
                return_value=["ODBC Driver 18 for SQL Server"],
            ),
            patch("tools.localdb_setup.pyodbc.connect") as connect,
        ):
            ensure_instance("SqlLocalDB.exe")
        self.assertIn(
            ("SqlLocalDB.exe", "create", "CITOdesk"),
            [call.args for call in command.call_args_list],
        )
        connect.return_value.close.assert_called_once()

    def test_existing_instance_is_preserved(self):
        with (
            patch(
                "tools.localdb_setup.native",
                side_effect=["CITOdesk", "started", "Pipe: " + PIPE],
            ) as command,
            patch(
                "tools.localdb_setup.pyodbc.drivers",
                return_value=["ODBC Driver 18 for SQL Server"],
            ),
            patch("tools.localdb_setup.pyodbc.connect"),
        ):
            ensure_instance("SqlLocalDB.exe")
        self.assertEqual(
            [call.args[1] for call in command.call_args_list], ["info", "start", "info"]
        )

    def test_false_success_during_create_does_not_proceed(self):
        with (
            patch(
                "tools.localdb_setup.native",
                side_effect=["MSSQLLocalDB", "creation failed", "MSSQLLocalDB"],
            ),
            patch("tools.localdb_setup.pyodbc.connect") as connect,
        ):
            with self.assertRaisesRegex(RuntimeError, "не создал"):
                ensure_instance("SqlLocalDB.exe")
        connect.assert_not_called()

    def test_crashed_start_does_not_trigger_second_automatic_start(self):
        with (
            patch(
                "tools.localdb_setup.native",
                side_effect=["CITOdesk", "start failed", "State: Stopped"],
            ),
            patch("tools.localdb_setup.pyodbc.connect") as connect,
        ):
            with self.assertRaisesRegex(RuntimeError, "Повторный запуск"):
                ensure_instance("SqlLocalDB.exe")
        connect.assert_not_called()

    def test_running_instance_requires_connection_to_existing_pipe(self):
        import pyodbc

        with (
            patch(
                "tools.localdb_setup.native",
                side_effect=["CITOdesk", "started", "Pipe: " + PIPE],
            ),
            patch(
                "tools.localdb_setup.pyodbc.drivers",
                return_value=["ODBC Driver 18 for SQL Server"],
            ),
            patch(
                "tools.localdb_setup.pyodbc.connect",
                side_effect=pyodbc.Error("08001", "offline"),
            ) as connect,
        ):
            with self.assertRaisesRegex(RuntimeError, "не принимает"):
                ensure_instance("SqlLocalDB.exe")
        self.assertIn("SERVER={" + PIPE + "}", connect.call_args.args[0])

    def test_russian_ansi_output_survives_utf8_console(self):
        text = "Экземпляр LocalDB не существует!"
        with patch("tools.localdb_setup.ctypes") as windows:
            windows.windll.kernel32.GetACP.return_value = 1251
            self.assertEqual(decode_output(text.encode("cp1251")), text)
        self.assertEqual(decode_output(text.encode("utf-16")), text)

    def test_nonzero_exit_reports_failure(self):
        process = MagicMock(returncode=1, stdout=b"failed", stderr=b"")
        with patch("tools.localdb_setup.subprocess.run", return_value=process):
            with self.assertRaises(RuntimeError):
                native("SqlLocalDB.exe", "start", "CITOdesk")
