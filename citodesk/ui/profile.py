from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from citodesk.models import User
from citodesk.ui.components import Avatar, Field, Message, button, card, divider, label


class ProfilePage(QWidget):
    submitted = Signal(str, str, str, str, str)

    def __init__(self):
        super().__init__()
        self.user: User | None = None
        self.editing = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(20)
        layout.addWidget(label("Личный профиль", "PageTitle"))
        layout.addWidget(
            label("Контактная информация и данные сотрудника.", muted=True)
        )
        self.change_password = button("Сменить пароль")
        layout.addWidget(self.change_password)
        row = QHBoxLayout()
        row.setSpacing(20)
        summary, summary_box = card()
        summary.setFixedWidth(242)
        self.avatar = Avatar(80)
        summary_box.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignHCenter)
        self.display_name = label("", "SectionTitle", wrap=True)
        self.display_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        summary_box.addWidget(self.display_name)
        self.display_position = label("", muted=True, wrap=True)
        self.display_position.setAlignment(Qt.AlignmentFlag.AlignCenter)
        summary_box.addWidget(self.display_position)
        summary_box.addWidget(
            label("Аккаунт активен", "Badge"), 0, Qt.AlignmentFlag.AlignHCenter
        )
        summary_box.addSpacing(8)
        summary_box.addWidget(divider())
        summary_box.addWidget(label("Зарегистрирован", "FieldLabel"))
        self.created_label = label("")
        summary_box.addWidget(self.created_label)
        summary_box.addSpacing(10)
        summary_box.addWidget(
            label(
                "Укажите должность и отделение, чтобы дополнить профиль.",
                muted=True,
                wrap=True,
            )
        )
        summary_box.addStretch()
        row.addWidget(summary, 0, Qt.AlignmentFlag.AlignTop)

        details, box = card()
        heading = QHBoxLayout()
        heading.addWidget(label("Данные сотрудника", "SectionTitle"))
        heading.addStretch()
        self.mode = label("Просмотр", "Soon")
        heading.addWidget(self.mode)
        box.addLayout(heading)
        box.addWidget(divider())
        self.name = Field("Имя и фамилия *", "Имя и фамилия")
        self.email = Field("Электронная почта *", "name@example.com", limit=254)
        self.phone = Field("Телефон", "+7 700 000 00 00", limit=40)
        self.position = Field("Должность", "Например, регистратор")
        self.department = Field("Отделение", "Например, регистратура")
        self.fields = [
            self.name,
            self.email,
            self.phone,
            self.position,
            self.department,
        ]
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(17)
        grid.addWidget(self.name, 0, 0, 1, 2)
        grid.addWidget(self.email, 1, 0, 1, 2)
        grid.addWidget(self.phone, 2, 0)
        grid.addWidget(self.position, 2, 1)
        grid.addWidget(self.department, 3, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        box.addLayout(grid)
        box.addWidget(
            label(
                "* Обязательные поля. Почта используется для входа.", "Micro", wrap=True
            )
        )
        self.message = Message()
        box.addWidget(self.message)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.edit_button = button("Редактировать профиль", primary=True)
        self.save_button = button("Сохранить изменения", primary=True)
        self.cancel_button = button("Отмена")
        actions.addWidget(self.edit_button)
        actions.addWidget(self.save_button)
        actions.addWidget(self.cancel_button)
        actions.addStretch()
        box.addLayout(actions)
        row.addWidget(details, 1, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(row)
        layout.addStretch()
        self.edit_button.clicked.connect(self.start_edit)
        self.cancel_button.clicked.connect(self.cancel_edit)
        self.save_button.clicked.connect(self._submit)
        self._set_editing(False)

    def set_user(self, user: User):
        self.user = user
        self.avatar.setText(user.initials)
        self.display_name.setText(user.name)
        self.display_position.setText(user.position or "Сотрудник медицинского центра")
        self.created_label.setText(
            datetime.fromisoformat(user.created_at.replace("Z", "+00:00")).strftime(
                "%d.%m.%Y"
            )
        )
        for field, value in zip(
            self.fields,
            [user.name, user.email, user.phone, user.position, user.department],
        ):
            field.edit.setText(value)
        self._set_editing(False)

    def _set_editing(self, editing: bool):
        self.editing = editing
        for field in self.fields:
            field.edit.setReadOnly(not editing)
            field.edit.setStyleSheet(
                ""
                if editing
                else "background:#F7F8FA;color:#414A59;border-color:#E9ECF1;"
            )
        self.email.edit.setReadOnly(True)
        self.email.edit.setToolTip(
            "Подтверждённая почта используется для входа. Изменение адреса требует отдельного подтверждения."
        )
        self.edit_button.setVisible(not editing)
        self.save_button.setVisible(editing)
        self.cancel_button.setVisible(editing)
        self.mode.setText("Редактирование" if editing else "Просмотр")

    def start_edit(self):
        self.message.clear()
        self._set_editing(True)
        self.name.edit.setFocus()

    def cancel_edit(self):
        if self.user:
            self.set_user(self.user)
        self.message.clear()

    def _submit(self):
        self.submitted.emit(*(field.edit.text() for field in self.fields))

    def clear(self):
        self.user = None
        for field in self.fields:
            field.edit.clear()
        self.avatar.clear()
        self.display_name.clear()
        self.display_position.clear()
        self.created_label.clear()
        self.message.clear()
        self._set_editing(False)
