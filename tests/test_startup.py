import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from citodesk.app import acquire_instance_lock, prepare_database
from citodesk.errors import DatabaseError


class StartupTests(unittest.TestCase):
    def test_ready_database_is_returned(self):
        with (
            patch("citodesk.app.Database") as storage,
            patch("citodesk.app.QMessageBox") as dialog,
        ):
            self.assertIs(prepare_database(), storage.return_value)
            storage.return_value.check_connection.assert_called_once()
            dialog.assert_not_called()

    def test_missing_database_has_only_close_button_and_install_instruction(self):
        with (
            patch("citodesk.app.Database") as storage,
            patch("citodesk.app.QMessageBox") as dialog,
        ):
            storage.return_value.check_connection.side_effect = DatabaseError("offline")
            dialog.return_value.clickedButton.return_value = None
            self.assertIsNone(prepare_database())
            self.assertIn(
                "install.cmd", dialog.return_value.setInformativeText.call_args.args[0]
            )
            dialog.return_value.addButton.assert_called_once()

    def test_second_launch_does_not_acquire_same_lock(self):
        with (
            TemporaryDirectory() as directory,
            patch("citodesk.app.PROJECT_ROOT", Path(directory)),
            patch("citodesk.app.QMessageBox") as dialog,
        ):
            lock = acquire_instance_lock()
            self.assertIsNotNone(lock)
            self.assertIsNone(acquire_instance_lock())
            dialog.critical.assert_not_called()
            lock.unlock()
            next_lock = acquire_instance_lock()
            self.assertIsNotNone(next_lock)
            next_lock.unlock()
