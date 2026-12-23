import os, time, unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
from tempfile import TemporaryDirectory
from dataclasses import replace
from datetime import date
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtTest import QTest
from citodesk.app import create_window
from citodesk.config import DatabaseConfig, RESOURCE_ROOT, PROJECT_ROOT
from citodesk.database import Database
from citodesk.reporting import export_report
from citodesk.security import hash_password
from tests.fakes import FakeMailer, FakeAI


@unittest.skipUnless(
    os.getenv("CITODESK_FINAL_DB_TESTS") == "1", "Требуется отдельная SQL-база *_test"
)
class FinalInterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        for font in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf"):
            QFontDatabase.addApplicationFont(
                str(Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / font)
            )
        cls.app.setStyle("Fusion")
        cls.app.setFont(QFont("Segoe UI", 10))
        cls.app.setStyleSheet(
            (RESOURCE_ROOT / "citodesk/ui/theme.qss").read_text(encoding="utf-8")
        )
        name = os.getenv("CITODESK_TEST_DATABASE", "")
        if not name.endswith("_test"):
            raise RuntimeError("Нужна отдельная база *_test")
        cls.db = Database(replace(DatabaseConfig.from_environment(), database=name))
        if not any(u.is_admin for u in cls.db.list_users()):
            cls.db.create_initial_admin(
                "Тестовый Администратор",
                "admin@clinic.test",
                *hash_password("TestPassword123"),
            )

    def setUp(self):
        self.window = create_window(self.db, FakeMailer(), FakeAI())
        self.window.show()
        login = self.window.auth.login
        login.email.edit.setText("admin@clinic.test")
        login.password.edit.setText("TestPassword123")
        QTest.mouseClick(login.submit, Qt.MouseButton.LeftButton)
        self.wait()

    def tearDown(self):
        self.wait()
        self.window.close()
        self.app.processEvents()

    def wait(self):
        until = time.monotonic() + 20
        while self.window.operation_in_progress or self.window.controller.jobs.pending:
            self.app.processEvents()
            QTest.qWait(10)
            if time.monotonic() > until:
                self.fail("Операция не завершилась за 20 секунд")
        self.app.processEvents()

    def shot(self, name):
        if os.getenv("CITODESK_CAPTURE_SCREENSHOTS") == "1":
            folder = PROJECT_ROOT / "docs/screenshots_final"
            folder.mkdir(exist_ok=True)
            self.window.grab().save(str(folder / (name + ".png")))

    def test_working_pages_and_pdf_export(self):
        self.assertIs(self.window.root.currentWidget(), self.window.workspace)
        for name in ("operations", "reports", "history", "compare", "expert"):
            self.window.controller.navigate(name)
            self.wait()
            p = getattr(self.window.workspace, name)
            self.assertIs(self.window.workspace.pages.currentWidget(), p)
            self.assertFalse(p.message.text(), p.message.text())
            self.shot(name)
        page = self.window.workspace.reports
        report = self.window.controller.operations.service.report(
            date.today(), date.today()
        )
        with TemporaryDirectory() as folder:
            for extension in ("csv", "html", "pdf"):
                path = Path(folder) / ("report." + extension)
                export_report(report, path)
                self.assertGreater(path.stat().st_size, 100)
                if extension == "pdf":
                    self.assertTrue(path.read_bytes().startswith(b"%PDF"))

    def test_new_pages_fit_and_logout_stays_visible(self):
        self.window.resize(980, 740)
        for name in ("operations", "reports", "history", "compare", "expert"):
            self.window.controller.navigate(name)
            self.wait()
            p = getattr(self.window.workspace, name)
            for table in p.findChildren(
                __import__("PySide6.QtWidgets", fromlist=["QTableWidget"]).QTableWidget
            ):
                self.assertLessEqual(
                    table.mapTo(p, QPoint(table.width(), 0)).x(), p.width()
                )
        logout = self.window.workspace.logout_button
        self.assertLessEqual(
            logout.mapTo(self.window, QPoint(0, logout.height())).y(),
            self.window.height(),
        )

    def test_role_buttons_follow_available_actions(self):
        from dataclasses import replace

        user = self.window.controller.auth.require_user()
        w = self.window.workspace
        w.set_user(replace(user, role="callcenter"))
        self.assertTrue(w.patients.add.isHidden())
        self.assertTrue(w.appointments.complete.isHidden())
        self.assertFalse(w.appointments.add.isHidden())
        w.set_user(replace(user, role="doctor"))
        self.assertTrue(w.patients.add.isHidden())
        self.assertTrue(w.appointments.add.isHidden())
        self.assertFalse(w.appointments.complete.isHidden())
        w.set_user(replace(user, role="pharmacy"))
        self.assertTrue(w.patients_nav.isHidden())
        self.assertFalse(w.extra_nav["operations"].isHidden())
