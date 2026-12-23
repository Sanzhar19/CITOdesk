from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from citodesk.models import User
from citodesk.ui.components import Avatar, brand, button, label
from citodesk.ui.admin import AdminPage
from citodesk.ui.assistant import AssistantPage
from citodesk.ui.dashboard import DashboardPage
from citodesk.ui.profile import ProfilePage
from citodesk.ui.clinic import PatientsPage, AppointmentsPage
from citodesk.ui.operations import OperationsPage, ReportsPage, HistoryPage, ComparePage
from citodesk.ui.expert import ExpertPage
from citodesk.operations import ROLES


class Workspace(QWidget):
    logout_requested = Signal()
    page_requested = Signal(str)

    def __init__(self):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(222)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(18, 18, 18, 10)
        side.setSpacing(3)
        side.addWidget(brand())
        side.addSpacing(12)
        side.addWidget(label("РАБОЧЕЕ ПРОСТРАНСТВО", "Micro"))
        side.addSpacing(4)
        self.summary_nav = button("Сводка", name="Nav")
        self.profile_nav = button("Личный профиль", name="Nav")
        self.admin_nav = button("Администрирование", name="Nav")
        self.ai_nav = button("ИИ-помощник", name="Nav")
        self.admin_nav.hide()
        self.group = QButtonGroup(self)
        for item in [self.summary_nav, self.profile_nav, self.ai_nav, self.admin_nav]:
            item.setCheckable(True)
            self.group.addButton(item)
            side.addWidget(item)
        side.addSpacing(10)
        side.addWidget(label("МЕДИЦИНСКИЙ ЦЕНТР", "Micro"))
        side.addSpacing(4)
        self.patients_nav = button("Пациенты", name="Nav")
        self.appointments_nav = button("Запись на приём", name="Nav")
        for item in (self.patients_nav, self.appointments_nav):
            item.setCheckable(True)
            self.group.addButton(item)
            side.addWidget(item)
        self.extra_nav = {}
        for key, title in [
            ("operations", "Услуги и аптека"),
            ("reports", "Отчёты"),
            ("compare", "Подбор записи"),
            ("expert", "Экспертная оценка"),
            ("history", "История действий"),
        ]:
            item = button(title, name="Nav")
            item.setCheckable(True)
            self.group.addButton(item)
            self.extra_nav[key] = item
            item.clicked.connect(
                lambda checked=False, k=key: self.page_requested.emit(k)
            )
            side.addWidget(item)
        for item in self.group.buttons():
            item.setMinimumHeight(36)  # все разделы видны без прокрутки
        side.addStretch()
        self.side_name = label("", "SidebarName", wrap=True)
        side.addWidget(self.side_name)
        self.side_role = label("", "Micro")
        side.addWidget(self.side_role)
        side.addSpacing(12)
        self.logout_button = button("Выйти из аккаунта", name="Logout")
        side.addWidget(self.logout_button)
        footer = QFrame()
        footer.setObjectName("Sidebar")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(18, 10, 18, 14)
        for item in (self.side_name, self.side_role, self.logout_button):
            side.removeWidget(item)
            footer_layout.addWidget(item)
        side_scroll = QScrollArea()
        side_scroll.setWidgetResizable(True)
        side_scroll.setWidget(self.sidebar)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        side_scroll.setStyleSheet("QScrollArea {border:none;background:#111317;}")
        sidebar_container = QFrame()
        sidebar_container.setObjectName("Sidebar")
        sidebar_container.setFixedWidth(240)
        sidebar_layout = QVBoxLayout(sidebar_container)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)
        sidebar_layout.addWidget(side_scroll, 1)
        sidebar_layout.addWidget(footer)
        layout.addWidget(sidebar_container)

        main = QVBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        header = QFrame()
        header.setObjectName("Header")
        header.setMinimumHeight(82)
        top = QHBoxLayout(header)
        top.setContentsMargins(30, 17, 30, 17)
        self.page_title = label("Сводка", "SectionTitle")
        top.addWidget(self.page_title)
        top.addStretch()
        self.header_name = label("", wrap=True)
        self.header_name.setMaximumWidth(300)
        top.addWidget(self.header_name)
        top.addSpacing(10)
        self.header_avatar = Avatar(38)
        top.addWidget(self.header_avatar)
        main.addWidget(header)

        scroll = QScrollArea()
        self.scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("Root")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(28, 27, 28, 27)
        self.pages = QStackedWidget()
        self.dashboard = DashboardPage()
        self.profile = ProfilePage()
        self.admin = AdminPage()
        self.assistant = AssistantPage()
        self.patients = PatientsPage()
        self.appointments = AppointmentsPage()
        self.operations = OperationsPage()
        self.reports = ReportsPage()
        self.history = HistoryPage()
        self.compare = ComparePage()
        self.expert = ExpertPage()
        self.extra_pages = (
            self.operations,
            self.reports,
            self.history,
            self.compare,
            self.expert,
        )
        for page in self.extra_pages:
            self.pages.addWidget(page)
        self.pages.addWidget(self.dashboard)
        self.pages.addWidget(self.profile)
        self.pages.addWidget(self.admin)
        self.pages.addWidget(self.assistant)
        self.pages.addWidget(self.patients)
        self.pages.addWidget(self.appointments)
        content_layout.addWidget(self.pages)
        scroll.setWidget(content)
        main.addWidget(scroll, 1)
        layout.addLayout(main, 1)
        self.summary_nav.clicked.connect(lambda: self.page_requested.emit("summary"))
        self.profile_nav.clicked.connect(lambda: self.page_requested.emit("profile"))
        self.admin_nav.clicked.connect(lambda: self.page_requested.emit("admin"))
        self.ai_nav.clicked.connect(lambda: self.page_requested.emit("assistant"))
        self.patients_nav.clicked.connect(lambda: self.page_requested.emit("patients"))
        self.appointments_nav.clicked.connect(
            lambda: self.page_requested.emit("appointments")
        )
        self.dashboard.clinic_requested.connect(self.page_requested)
        self.dashboard.profile_requested.connect(
            lambda: self.page_requested.emit("profile")
        )
        self.logout_button.clicked.connect(self.logout_requested)

    def set_user(self, user: User):
        registrar = user.role in ("admin", "employee", "registry")
        booking = registrar or user.role == "callcenter"
        self.patients.add.setVisible(registrar)
        self.patients.edit.setVisible(registrar or user.role == "doctor")
        self.patients.delete.setVisible(registrar)
        self.patients.book.setVisible(booking)
        self.appointments.add.setVisible(booking)
        self.appointments.edit.setVisible(booking)
        self.appointments.complete.setVisible(registrar or user.role == "doctor")
        self.patients_nav.setVisible(user.role != "pharmacy")
        self.appointments_nav.setVisible(user.role != "pharmacy")
        self.side_name.setText(user.name)
        self.header_name.setText(user.name)
        self.header_avatar.setText(user.initials)
        self.dashboard.set_user(user)
        self.profile.set_user(user)
        self.admin_nav.setVisible(user.is_admin)
        self.side_role.setText(ROLES.get(user.role, user.role))
        for key in ("operations", "reports"):
            self.extra_nav[key].setVisible(
                user.role in ("admin", "employee", "registry", "pharmacy")
            )
        self.extra_nav["compare"].setVisible(
            user.role in ("admin", "employee", "registry", "callcenter")
        )
        self.extra_nav["expert"].setVisible(registrar)
        if not user.is_admin:
            self.admin.clear()

    def show_page(self, name: str):
        page = {
            "summary": self.dashboard,
            "profile": self.profile,
            "admin": self.admin,
            "assistant": self.assistant,
            "patients": self.patients,
            "appointments": self.appointments,
        }.get(name, self.dashboard)
        self.pages.setCurrentWidget(page)
        self.page_title.setText(
            {
                "summary": "Сводка",
                "profile": "Личный профиль",
                "admin": "Администрирование",
                "assistant": "ИИ-помощник",
                "patients": "Пациенты",
                "appointments": "Запись на приём",
            }.get(name, "Сводка")
        )
        self.profile_nav.setChecked(name == "profile")
        self.summary_nav.setChecked(name == "summary")
        self.admin_nav.setChecked(name == "admin")
        self.ai_nav.setChecked(name == "assistant")
        self.patients_nav.setChecked(name == "patients")
        self.appointments_nav.setChecked(name == "appointments")
        for key, item in self.extra_nav.items():
            item.setChecked(key == name)
        if name in self.extra_nav:
            self.pages.setCurrentWidget(getattr(self, name))
            self.page_title.setText(self.extra_nav[name].text())
        self.scroll.verticalScrollBar().setValue(0)

    def clear(self):
        self.side_name.clear()
        self.header_name.clear()
        self.header_avatar.clear()
        self.dashboard.clear()
        self.profile.clear()
        self.admin.clear()
        self.assistant.clear()
        self.patients.clear()
        self.appointments.clear()
        for page in self.extra_pages:
            page.clear()
        self.admin_nav.hide()
        self.side_role.clear()
        self.show_page("summary")
