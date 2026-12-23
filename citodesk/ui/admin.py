from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QComboBox,
)

from citodesk.models import User
from citodesk.ui.components import Field, Message, button, card, label
from citodesk.operations import ROLES


class EmployeeForm(QWidget):
    submitted = Signal(str, str, str, str)

    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(16)
        self.name = Field("Имя и фамилия *", "Имя и фамилия сотрудника")
        self.email = Field("Электронная почта *", "name@example.com", limit=254)
        self.password = Field(
            "Пароль *", "Не менее 8 символов", password=True, limit=128
        )
        self.confirmation = Field(
            "Подтвердите пароль *", "Повторите пароль", password=True, limit=128
        )
        grid = QGridLayout()
        grid.setSpacing(16)
        for index, field in enumerate(
            [self.name, self.email, self.password, self.confirmation]
        ):
            grid.addWidget(field, index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        box.addLayout(grid)
        self.hint = label(
            "Пароль: от 8 до 128 символов, хотя бы одна буква и одна цифра. Данные для входа передайте сотруднику лично.",
            "Micro",
            wrap=True,
        )
        box.addWidget(self.hint)
        self.message = Message()
        box.addWidget(self.message)
        actions = QHBoxLayout()
        self.submit = button("Создать сотрудника", primary=True)
        self.reset = button("Очистить")
        actions.addWidget(self.submit)
        actions.addWidget(self.reset)
        actions.addStretch()
        box.addLayout(actions)
        self.submit.clicked.connect(self._submit)
        self.confirmation.edit.returnPressed.connect(self._submit)
        self.reset.clicked.connect(self.clear)

    def _submit(self):
        self.submitted.emit(
            self.name.edit.text(),
            self.email.edit.text(),
            self.password.edit.text(),
            self.confirmation.edit.text(),
        )

    def clear(self):
        self.name.edit.clear()
        self.email.edit.clear()
        self.password.reset_secret()
        self.confirmation.reset_secret()
        self.message.clear()


class AdminPage(QWidget):
    refresh_requested = Signal()

    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(18)
        box.addWidget(label("Администрирование", "PageTitle"))
        box.addWidget(
            label(
                "Создавайте учётные записи и выдавайте сотрудникам данные для входа.",
                muted=True,
                wrap=True,
            )
        )
        self.message = Message()
        box.addWidget(self.message)
        users_card, users_box = card()
        heading = QHBoxLayout()
        self.count = label("Учётные записи", "SectionTitle")
        heading.addWidget(self.count)
        heading.addStretch()
        self.refresh = button("Обновить список")
        heading.addWidget(self.refresh)
        users_box.addLayout(heading)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(
            ["Имя и фамилия", "Электронная почта", "Роль"]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self.table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.setMinimumHeight(164)
        self.table.setMaximumHeight(224)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet(
            "QTableWidget {border:1px solid #E6E9EF;border-radius:8px;background:white;alternate-background-color:#F8F9FC;selection-background-color:#FCE6E9;selection-color:#202735;} QHeaderView::section {background:#F3F5F8;color:#606979;border:none;padding:10px;font-size:12px;font-weight:600;} QTableWidget::item {padding:8px;}"
        )
        users_box.addWidget(self.table)
        actions = QHBoxLayout()
        self.roles = QComboBox()
        self.doctors = QComboBox()
        for role in ("registry", "callcenter", "doctor", "pharmacy"):
            self.roles.addItem(ROLES[role], role)
        self.assign = button("Назначить выбранному сотруднику")
        actions.addWidget(self.roles)
        actions.addWidget(self.doctors)
        actions.addWidget(self.assign)
        users_box.addWidget(
            label(
                "Роль врача связывается с врачом из справочника. Остальным ролям связь не нужна.",
                muted=True,
                wrap=True,
            )
        )
        users_box.addLayout(actions)
        box.addWidget(users_card)
        form_card, form_box = card()
        form_box.addWidget(label("Новый сотрудник", "SectionTitle"))
        self.form = EmployeeForm()
        form_box.addWidget(self.form)
        box.addWidget(form_card)
        box.addStretch()
        self.refresh.clicked.connect(self.refresh_requested)

    def set_users(self, users: list[User]):
        self.table.setRowCount(len(users))
        for index, user in enumerate(users):
            for column, value in enumerate(
                [user.name, user.email, ROLES.get(user.role, user.role)]
            ):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, user.id)
                self.table.setItem(index, column, item)
            self.table.setRowHeight(index, 42)
        self.count.setText(f"Учётные записи · {len(users)}")

    def set_doctors(self, doctors):
        self.doctors.clear()
        self.doctors.addItem("Связь с врачом не выбрана", None)
        for doctor in doctors:
            self.doctors.addItem(doctor.caption, doctor.id)

    def clear(self):
        self.form.clear()
        self.message.clear()
        self.table.setRowCount(0)
        self.count.setText("Учётные записи")
