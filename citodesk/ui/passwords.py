from citodesk.ui.clinic import EditDialog
from citodesk.ui.components import Field, button, label


class PasswordDialog(EditDialog):
    def __init__(self, parent, recovery=False):
        super().__init__(
            "Восстановление пароля" if recovery else "Смена пароля", parent
        )
        self.recovery = recovery
        self.token = None
        self.old = Field(
            "Код из письма *" if recovery else "Старый пароль *", password=not recovery
        )
        self.password = Field("Новый пароль *", password=True, limit=128)
        self.confirmation = Field("Повторите новый пароль *", password=True, limit=128)
        row = 0
        if recovery:
            self.email = Field(
                "Подтверждённая электронная почта *", "name@example.com", limit=254
            )
            self.request = button("Получить код", primary=True)
            self.fields.addWidget(self.email, row, 0)
            row += 1
            self.fields.addWidget(self.request, row, 0)
            row += 1
        for field in (self.old, self.password, self.confirmation):
            self.fields.addWidget(field, row, 0)
            row += 1
        self.fields.addWidget(
            label(
                "После смены пароля нужно войти заново. Код действует 10 минут и допускает 5 попыток. Пароль: 8–128 символов, буква и цифра.",
                muted=True,
                wrap=True,
            ),
            row,
            0,
        )
        self.resize(620, 650)
