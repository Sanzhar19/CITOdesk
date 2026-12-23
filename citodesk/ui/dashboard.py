from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from citodesk.models import User
from citodesk.ui.components import Avatar, button, card, label


class DashboardPage(QWidget):
    profile_requested = Signal()
    clinic_requested = Signal(str)

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(22)
        welcome, content = card()
        top = QHBoxLayout()
        self.avatar = Avatar(68)
        top.addWidget(self.avatar)
        titles = QVBoxLayout()
        titles.setSpacing(6)
        titles.addWidget(label("ЛИЧНЫЙ КАБИНЕТ", "Eyebrow"))
        self.greeting = label("Добро пожаловать", "PageTitle", wrap=True)
        titles.addWidget(self.greeting)
        titles.addWidget(
            label(
                "Ваше рабочее пространство в медицинском центре.", muted=True, wrap=True
            )
        )
        top.addLayout(titles, 1)
        content.addLayout(top)
        content.addSpacing(5)
        row = QHBoxLayout()
        row.addWidget(label("Учётная запись активна", "Badge"))
        row.addStretch()
        self.profile_button = button("Открыть мой профиль", primary=True)
        row.addWidget(self.profile_button)
        content.addLayout(row)
        layout.addWidget(welcome)

        info = QHBoxLayout()
        info.setSpacing(16)
        for title, subtitle, attribute in [
            ("Электронная почта", "Для входа в приложение", "email_label"),
            ("Отделение", "Данные вашего профиля", "department_label"),
        ]:
            frame, box = card()
            box.addWidget(label(title, "FieldLabel"))
            value = label("—", "SectionTitle", wrap=True)
            setattr(self, attribute, value)
            box.addWidget(value)
            box.addWidget(label(subtitle, muted=True))
            info.addWidget(frame)
        layout.addLayout(info)
        layout.addSpacing(3)
        layout.addWidget(label("Разделы медицинского центра", "SectionTitle"))
        layout.addWidget(
            label(
                "Откройте базу пациентов или запишите пациента к врачу.",
                muted=True,
                wrap=True,
            )
        )
        grid = QGridLayout()
        grid.setSpacing(16)
        self.section_cards = []
        for index, (title, description) in enumerate(
            [
                ("Пациенты", "База пациентов и электронные медицинские карты."),
                ("Запись на приём", "Расписание врачей и управление записями."),
                ("Услуги и аптека", "Оказанные услуги и страховой баланс."),
                ("Отчёты", "Результаты работы и статистика центра."),
            ]
        ):
            frame, box = card()
            self.section_cards.append(frame)
            heading = QHBoxLayout()
            heading.addWidget(label(title, "SectionTitle"))
            heading.addStretch()
            heading.addWidget(label("Доступно", "Badge"))
            box.addLayout(heading)
            box.addWidget(label(description, muted=True, wrap=True))
            if index < 4:
                open_button = button("Открыть раздел")
                page_name = ("patients", "appointments", "operations", "reports")[index]
                open_button.clicked.connect(
                    lambda checked=False, page=page_name: self.clinic_requested.emit(
                        page
                    )
                )
                box.addWidget(open_button)
            grid.addWidget(frame, index // 2, index % 2)
        layout.addLayout(grid)
        self.daily_summary = label(
            "Откройте расписание, чтобы начать рабочий день.", "SectionTitle", wrap=True
        )
        layout.addWidget(self.daily_summary)
        layout.addStretch()
        self.profile_button.clicked.connect(self.profile_requested)

    def set_user(self, user: User):
        for index, frame in enumerate(self.section_cards):
            frame.setVisible(
                user.role
                in (
                    ("admin", "employee", "registry", "callcenter", "doctor")
                    if index < 2
                    else ("admin", "employee", "registry", "pharmacy")
                )
            )
        self.avatar.setText(user.initials)
        self.greeting.setText(f"Здравствуйте, {user.name}!")
        self.email_label.setText(user.email)
        self.department_label.setText(user.department or "Не указано")

    def clear(self):
        self.avatar.clear()
        self.greeting.setText("Добро пожаловать")
        self.email_label.clear()
        self.department_label.clear()
