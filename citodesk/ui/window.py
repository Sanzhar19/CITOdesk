from PySide6.QtWidgets import QLabel, QMainWindow, QStackedWidget

from citodesk.ui.auth import AuthView
from citodesk.ui.components import logo_icon
from citodesk.ui.workspace import Workspace


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("CITOdesk — медицинская информационная система")
        self.setWindowIcon(logo_icon())
        self.resize(1180, 840)
        self.setMinimumSize(980, 740)
        self.root = QStackedWidget()
        self.root.setObjectName("Root")
        self.auth = AuthView()
        self.workspace = Workspace()
        self.root.addWidget(self.auth)
        self.root.addWidget(self.workspace)
        self.root.setCurrentWidget(self.auth)
        self.setCentralWidget(self.root)
        self.statusBar().showMessage("Войдите по данным, выданным администратором")
        version = QLabel("CITOdesk 1.0  •  SQL Server  ")
        self.statusBar().addPermanentWidget(version)
        self.database_label = version
        self.operation_in_progress = False

    def closeEvent(self, event):
        if self.operation_in_progress:
            self.statusBar().showMessage(
                "Дождитесь завершения операции перед закрытием приложения."
            )
            event.ignore()
            return
        super().closeEvent(event)
