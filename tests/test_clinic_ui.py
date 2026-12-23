import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QDate, QLocale, QPoint, Qt
from PySide6.QtTest import QTest

from tests import test_ui as ui_tests
from tests.test_clinic import patient_data
from citodesk.security import hash_password


class ClinicalInterfaceTests(ui_tests.InterfaceTests):
    # Не наследуем тестовые сценарии учётной записи повторно.
    test_full_account_flow = None
    test_password_visibility_toggle = None
    test_unauthenticated_navigation_does_not_open_workspace = None
    test_registration_fields_fit_at_minimum_window_size = None
    test_admin_creates_employee_and_employee_cannot_manage_accounts = None

    def login_admin(self):
        self.storage.create_initial_admin(
            "Тестовый Администратор",
            "admin@example.test",
            *hash_password("ClinicPass123"),
        )
        self.window.auth.login.email.edit.setText("admin@example.test")
        self.window.auth.login.password.edit.setText("ClinicPass123")
        QTest.mouseClick(self.window.auth.login.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()

    def test_patient_and_appointment_flow(self):
        self.login_admin()
        workspace = self.window.workspace
        self.window.controller.clinic.service.create_doctor(
            "Тестовый Врач", "Терапевт", "204"
        )
        QTest.mouseClick(workspace.patients_nav, Qt.MouseButton.LeftButton)
        self.wait_operation()
        QTest.mouseClick(workspace.patients.add, Qt.MouseButton.LeftButton)
        dialog = self.window.controller.clinic.dialog
        self.assertIsNotNone(dialog)
        dialog.name.edit.setText("Тестовая Пациентка")
        dialog.iin.edit.setText("001122334455")
        dialog.phone.edit.setText("+7 700 123 45 67")
        dialog.insurer.edit.setText("Тестовая страховая")
        dialog.sex.setCurrentText("Женский")
        dialog.insurance_limit.setValue(100000)
        dialog.balance.setValue(100000)
        QTest.mouseClick(dialog.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        self.assertEqual(workspace.patients.table.rowCount(), 1)
        self.shot("10_patients")
        workspace.patients.table.selectRow(0)
        QTest.mouseClick(workspace.patients.edit, Qt.MouseButton.LeftButton)
        dialog = self.window.controller.clinic.dialog
        dialog.phone.edit.setText("+7 777 111 22 33")
        self.shot_dialog(dialog, "11_patient_card")
        QTest.mouseClick(dialog.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        workspace.patients.table.selectRow(0)
        QTest.mouseClick(workspace.patients.book, Qt.MouseButton.LeftButton)
        self.wait_operation()
        dialog = self.window.controller.clinic.dialog
        dialog.day.setDate(QDate.currentDate().addDays(1))
        self.wait_operation()
        self.assertGreater(dialog.slot.count(), 0)
        self.shot_dialog(dialog, "12_booking")
        QTest.mouseClick(dialog.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        self.assertIs(workspace.pages.currentWidget(), workspace.appointments)
        self.assertEqual(workspace.appointments.table.rowCount(), 1)
        self.shot("13_appointments")
        QTest.mouseClick(workspace.logout_button, Qt.MouseButton.LeftButton)
        self.assertEqual(workspace.patients.table.rowCount(), 0)
        self.assertEqual(workspace.appointments.table.rowCount(), 0)

    def shot_dialog(self, dialog, name):
        if os.getenv("CITODESK_CAPTURE_SCREENSHOTS") == "1":
            QTest.qWait(50)
            folder = Path(__file__).resolve().parent.parent / "docs/screenshots"
            self.assertTrue(dialog.grab().save(str(folder / (name + ".png"))))

    def test_patient_form_error_does_not_close_or_save(self):
        self.login_admin()
        self.window.controller.navigate("patients")
        self.wait_operation()
        self.window.controller.clinic.open_patient()
        dialog = self.window.controller.clinic.dialog
        dialog.name.edit.setText("Тестовый Пациент")
        dialog.iin.edit.setText("12")
        QTest.mouseClick(dialog.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        self.assertIn("12 цифр", dialog.message.text())
        self.assertEqual(len(self.storage.patients), 0)
        dialog.reject()

    def test_money_fields_remain_visible_and_keyboard_input_is_saved(self):
        self.login_admin()
        self.window.controller.navigate("patients")
        self.wait_operation()
        self.window.controller.clinic.open_patient()
        dialog = self.window.controller.clinic.dialog
        dialog.name.edit.setText("Тестовый Пациент")
        dialog.iin.edit.setText("001122334455")
        for widget, text in (
            (dialog.insurance_limit, "125000,50"),
            (dialog.balance, "100000,25"),
        ):
            widget.setLocale(
                QLocale(QLocale.Language.Russian, QLocale.Country.Kazakhstan)
            )
            QTest.qWait(20)
            # Ранее при NoButtons внутренний редактор имел ширину 1 пиксель:
            # setValue проходил тесты, но введённая человеком сумма была невидима.
            self.assertGreater(widget.lineEdit().width(), 100)
            self.assertTrue(widget.lineEdit().isVisible())
            QTest.mouseClick(widget.lineEdit(), Qt.MouseButton.LeftButton)
            QTest.keyClick(widget, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
            QTest.keyClicks(widget, text)
            QTest.keyClick(widget, Qt.Key.Key_Tab)
        self.assertEqual(dialog.insurance_limit.value(), 125000.50)
        self.assertEqual(dialog.balance.value(), 100000.25)
        self.shot_dialog(dialog, "14_patient_money")
        QTest.mouseClick(dialog.submit, Qt.MouseButton.LeftButton)
        self.wait_operation()
        patient = next(iter(self.storage.patients.values()))
        self.assertEqual(str(patient.insurance_limit), "125000.5")
        self.assertEqual(str(patient.balance), "100000.25")

    def test_clinic_pages_fit_at_minimum_window_size(self):
        self.login_admin()
        self.window.resize(980, 740)
        service = self.window.controller.clinic.service
        service.save_patient(patient_data())
        service.create_doctor("Очень Длинное Имя Врача", "Терапевт", "204")
        for name in ("patients", "appointments"):
            self.window.controller.navigate(name)
            self.wait_operation()
            page = getattr(self.window.workspace, name)
            widgets = (
                (page.table, page.find, page.reset)
                if name == "patients"
                else (page.table, page.refresh, page.new_doctor)
            )
            for widget in widgets:
                self.assertLessEqual(
                    widget.mapTo(page, QPoint(widget.width(), 0)).x(), page.width()
                )
        logout = self.window.workspace.logout_button
        self.assertLessEqual(
            logout.mapTo(self.window, QPoint(0, logout.height())).y(),
            self.window.height(),
        )
