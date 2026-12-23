import logging
import sys

from PySide6.QtCore import QLibraryInfo, QLocale, QLockFile, Qt, QTranslator
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox

from citodesk.config import DatabaseConfig, PROJECT_ROOT, RESOURCE_ROOT
from citodesk.controller import Controller
from citodesk.database import Database
from citodesk.errors import AppError
from citodesk.services import AuthService
from citodesk.ui.window import MainWindow


def create_window(database=None, mailer=None, ai_client=None):
    """Точка сборки приложения; подмена хранилища используется только тестами."""
    storage = (
        database
        if database is not None
        else Database(DatabaseConfig.from_environment())
    )
    window = MainWindow()
    if hasattr(storage, "config"):
        window.database_label.setText(
            f"CITOdesk 1.0 · {storage.config.server} · {storage.config.database}  "
        )
    window.controller = Controller(window, AuthService(storage), mailer, ai_client)
    return window


def prepare_database():
    """Не открывать рабочие формы до проверки реального хранилища."""
    try:
        database = Database(DatabaseConfig.from_environment())
        database.check_connection()
        return database
    except AppError as error:
        dialog = QMessageBox()
        dialog.setWindowTitle("Настройка базы CITOdesk")
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setText("База SQL Server пока недоступна.")
        dialog.setInformativeText(
            "Закройте это окно и дважды щёлкните START_DEMO.cmd в папке проекта: он подготовит учебную базу и откроет программу. Для рабочей базы запустите install.cmd."
        )
        dialog.setDetailedText(str(error))
        dialog.addButton("Закрыть", QMessageBox.ButtonRole.RejectRole)
        dialog.exec()
        return None


def acquire_instance_lock():
    folder = PROJECT_ROOT / ".setup"
    try:
        folder.mkdir(exist_ok=True)
    except OSError:
        QMessageBox.critical(
            None,
            "CITOdesk",
            "Нет доступа к папке проекта. Распакуйте архив в свою папку и повторите запуск.",
        )
        return None
    lock = QLockFile(str(folder / "app.lock"))
    if lock.tryLock(0):
        return lock
    if lock.error() != QLockFile.LockError.LockFailedError:
        QMessageBox.critical(
            None,
            "CITOdesk",
            "Не удалось создать файл запуска в папке .setup. Проверьте права доступа к папке проекта.",
        )
    return None


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    app = QApplication(sys.argv)
    app.setApplicationName("CITOdesk")
    app.setOrganizationName("CITOdesk")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyle("Fusion")
    # Оформление светлое: в тёмной теме Windows текст окон сливался с фоном.
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    QLocale.setDefault(QLocale(QLocale.Language.Russian, QLocale.Country.Kazakhstan))
    # Стандартные кнопки Qt («Да», «Отмена») тоже на русском.
    translator = QTranslator(app)
    if translator.load(
        "qtbase_ru", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    ):
        app.installTranslator(translator)
    app.setStyleSheet(
        (RESOURCE_ROOT / "citodesk/ui/theme.qss").read_text(encoding="utf-8")
    )
    instance_lock = acquire_instance_lock()
    if instance_lock is None:
        return 0
    database = prepare_database()
    if database is None:
        return 0
    if "--smoke-test" not in sys.argv:
        from citodesk.ui.setup import ensure_admin

        if not ensure_admin(database):
            return 0
    try:
        window = create_window(database)
    except AppError as error:
        QMessageBox.critical(None, "Настройки CITOdesk", str(error))
        return 1
    window.show()
    if "--smoke-test" in sys.argv:
        from PySide6.QtCore import QTimer

        def capture():
            window.grab().save(str(PROJECT_ROOT / ".setup/smoke.png"))
            app.quit()

        QTimer.singleShot(1200, capture)
    return app.exec()
