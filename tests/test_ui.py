"""Тесты собственных Qt-виджетов без взаимодействия с другими приложениями."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
import time
import unittest

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from citodesk.app import create_window
from citodesk.config import PROJECT_ROOT
from citodesk.errors import PermissionDeniedError, SessionRequiredError
from citodesk.security import hash_password
from tests.fakes import FakeAI, FakeMailer, MemoryDatabase


class InterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        # Платформа offscreen на Windows не сканирует системные шрифты.
        # Подключаем их явно только внутри визуальных тестов.
        fonts = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts"
        for filename in ["segoeui.ttf", "segoeuib.ttf", "seguisb.ttf"]:
            if (fonts / filename).exists():
                QFontDatabase.addApplicationFont(str(fonts / filename))
        cls.app.setFont(QFont("Segoe UI", 10))
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(
            (PROJECT_ROOT / "citodesk/ui/theme.qss").read_text(encoding="utf-8")
        )

    def setUp(self):
        self.storage = MemoryDatabase()
        self.mailer = FakeMailer()
        self.window = create_window(self.storage, self.mailer, FakeAI())
        self.window.show()
        QTest.qWait(30)

    def tearDown(self):
        self.wait_operation()
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def wait_operation(self):
        deadline = time.monotonic() + 8
        while self.window.operation_in_progress and time.monotonic() < deadline:
            QTest.qWait(20)
        self.assertFalse(
            self.window.operation_in_progress, "Фоновая операция не завершилась"
        )
        self.app.processEvents()

    def shot(self, name):
        if os.getenv("CITODESK_CAPTURE_SCREENSHOTS") == "1":
            folder = PROJECT_ROOT / "docs/screenshots"
            folder.mkdir(parents=True, exist_ok=True)
            previous_size = self.window.size()
            if name == "08_admin_panel":
                self.window.resize(1180, 1040)
            QTest.qWait(50)
            self.assertTrue(self.window.grab().save(str(folder / f"{name}.png")))
            self.window.resize(previous_size)

    def test_full_account_flow(self):
        auth = self.window.auth
        self.assertIs(self.window.root.currentWidget(), auth)
        self.shot("01_login")
        QTest.mouseClick(auth.login.switch, Qt.MouseButton.LeftButton)
        self.assertIs(auth.forms.currentWidget(), auth.registration)
        form = auth.registration
        self.shot("02_registration")
        for field, text in [
            (form.name, "Бейбитов Санжар"),
            (form.email, "sanzhar@example.test"),
            (form.password, "StudyPass123"),
            (form.confirmation, "StudyPass123"),
        ]:
            field.edit.setText(text)
        QTest.mouseClick(form.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        self.assertIs(auth.forms.currentWidget(), auth.verification)
        self.shot("07_email_code")
        auth.verification.code.edit.setText(self.mailer.messages[-1][1])
        QTest.mouseClick(auth.verification.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        self.assertIs(auth.forms.currentWidget(), auth.login)
        self.assertIn("Почта подтверждена", auth.login.message.text())
        auth.login.password.edit.setText("WrongPass123")
        QTest.mouseClick(auth.login.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        self.assertIn("Неверная", auth.login.message.text())
        self.assertIs(self.window.root.currentWidget(), auth)
        auth.login.password.edit.setText("StudyPass123")
        QTest.mouseClick(auth.login.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        workspace = self.window.workspace
        self.assertIs(self.window.root.currentWidget(), workspace)
        self.assertEqual(auth.login.password.edit.text(), "")
        self.assertTrue(workspace.admin_nav.isHidden())
        self.shot("03_dashboard")
        QTest.mouseClick(workspace.profile_nav, Qt.MouseButton.LeftButton)
        self.wait_operation()
        profile = workspace.profile
        self.assertIs(workspace.pages.currentWidget(), profile)
        self.assertTrue(profile.name.edit.isReadOnly())
        self.shot("04_profile")
        QTest.mouseClick(profile.edit_button, Qt.MouseButton.LeftButton)
        profile.phone.edit.setText("+7 700 123 45 67")
        profile.position.edit.setText("Регистратор")
        profile.department.edit.setText("Регистратура")
        self.shot("05_profile_edit")
        QTest.mouseClick(profile.save_button, Qt.MouseButton.LeftButton)
        self.wait_operation()
        self.assertIn("сохранены", profile.message.text())
        self.assertEqual(
            self.window.controller.profiles.get_profile().department, "Регистратура"
        )
        self.assertTrue(profile.name.edit.isReadOnly())
        self.shot("06_profile_saved")
        QTest.mouseClick(profile.edit_button, Qt.MouseButton.LeftButton)
        profile.name.edit.setText("Несохранённое имя")
        QTest.mouseClick(profile.cancel_button, Qt.MouseButton.LeftButton)
        self.assertEqual(profile.name.edit.text(), "Бейбитов Санжар")
        self.assertFalse(profile.editing)
        QTest.mouseClick(workspace.ai_nav, Qt.MouseButton.LeftButton)
        self.wait_operation()
        workspace.assistant.question.setPlainText("Как изменить профиль?")
        QTest.mouseClick(workspace.assistant.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        self.assertIn("Редактировать профиль", workspace.assistant.answer.toPlainText())
        self.shot("09_ai_assistant")
        QTest.mouseClick(workspace.logout_button, Qt.MouseButton.LeftButton)
        self.assertIs(self.window.root.currentWidget(), auth)
        self.assertEqual(profile.name.edit.text(), "")
        self.assertFalse(self.window.controller.auth.authenticated)
        with self.assertRaises(SessionRequiredError):
            self.window.controller.profiles.get_profile()

    def test_password_visibility_toggle(self):
        password = self.window.auth.login.password
        password.edit.setText("Secret123")
        password.toggle_action.trigger()
        self.assertEqual(password.edit.echoMode(), password.edit.EchoMode.Normal)
        self.window.auth.show_registration()
        self.assertEqual(password.edit.text(), "")
        self.assertEqual(password.edit.echoMode(), password.edit.EchoMode.Password)

    def test_unauthenticated_navigation_does_not_open_workspace(self):
        self.window.controller.navigate("profile")
        self.assertIs(self.window.root.currentWidget(), self.window.auth)

    def test_registration_fields_fit_at_minimum_window_size(self):
        self.window.resize(980, 740)
        self.window.auth.show_registration()
        form = self.window.auth.registration
        form.message.display(
            "Проверка сообщения об ошибке: исправьте данные и повторите регистрацию."
        )
        QTest.qWait(30)
        for field in [form.name, form.email, form.password, form.confirmation]:
            self.assertGreaterEqual(field.height(), field.edit.geometry().bottom())
        self.assertGreaterEqual(form.height(), form.reset.geometry().bottom())

    def test_admin_creates_employee_and_employee_cannot_manage_accounts(self):
        self.storage.create_initial_admin(
            "Администратор", "admin@example.test", *hash_password("AdminPass123")
        )
        auth = self.window.auth
        auth.login.email.edit.setText("admin@example.test")
        auth.login.password.edit.setText("AdminPass123")
        QTest.mouseClick(auth.login.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        workspace = self.window.workspace
        self.assertFalse(workspace.admin_nav.isHidden())
        QTest.mouseClick(workspace.admin_nav, Qt.MouseButton.LeftButton)
        self.wait_operation()
        self.assertIs(workspace.pages.currentWidget(), workspace.admin)
        form = workspace.admin.form
        for field, text in [
            (form.name, "Алим Аманжан"),
            (form.email, "amanzhan@example.test"),
            (form.password, "Employee123"),
            (form.confirmation, "Employee123"),
        ]:
            field.edit.setText(text)
        QTest.mouseClick(form.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        self.assertEqual(workspace.admin.table.rowCount(), 2)
        self.assertIn("создан", form.message.text())
        self.shot("08_admin_panel")
        QTest.mouseClick(workspace.logout_button, Qt.MouseButton.LeftButton)
        auth.login.email.edit.setText("amanzhan@example.test")
        auth.login.password.edit.setText("Employee123")
        QTest.mouseClick(auth.login.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        self.assertIs(auth.forms.currentWidget(), auth.verification)
        auth.verification.code.edit.setText(self.mailer.messages[-1][1])
        QTest.mouseClick(auth.verification.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        auth.login.password.edit.setText("Employee123")
        QTest.mouseClick(auth.login.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        self.assertTrue(workspace.admin_nav.isHidden())
        self.window.controller.navigate("admin")
        self.wait_operation()
        self.assertIsNot(workspace.pages.currentWidget(), workspace.admin)
        with self.assertRaises(PermissionDeniedError):
            self.window.controller.staff.list_users()
