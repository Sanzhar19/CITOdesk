from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from citodesk.ui.components import Field, Message, brand, button, label
from citodesk.ui.admin import EmployeeForm


class BrandPanel(QFrame):
    def __init__(self):
        super().__init__()
        self.setMinimumWidth(340)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(42, 38, 42, 32)
        layout.addWidget(brand())
        layout.addStretch(3)
        eyebrow = label("МЕДИЦИНСКАЯ ИНФОРМАЦИОННАЯ СИСТЕМА")
        eyebrow.setStyleSheet("color:#DDB5BD;font-size:10px;font-weight:600;")
        eyebrow.setWordWrap(True)
        layout.addWidget(eyebrow)
        layout.addSpacing(15)
        title = label("Забота начинается\nс порядка.", wrap=True)
        title.setStyleSheet("color:white;font-size:38px;font-weight:700;")
        layout.addWidget(title)
        layout.addSpacing(13)
        subtitle = label(
            "Пациенты, приёмы и услуги —\nв едином рабочем пространстве.", wrap=True
        )
        subtitle.setStyleSheet("color:#B9AFB5;font-size:15px;line-height:1.6;")
        layout.addWidget(subtitle)
        layout.addStretch(4)
        footer = label("CITOdesk\nРабочее пространство медицинского центра")
        footer.setStyleSheet("color:#A298A1;font-size:11px;")
        layout.addWidget(footer)

    def paintEvent(self, event):
        painter = QPainter(self)
        gradient = QLinearGradient(0, 0, self.width(), self.height())
        gradient.setColorAt(0, QColor("#3A101C"))
        gradient.setColorAt(0.5, QColor("#1B141C"))
        gradient.setColorAt(1, QColor("#101216"))
        painter.fillRect(self.rect(), gradient)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(226, 55, 77, 45), 1))
        painter.drawEllipse(self.width() - 230, -130, 460, 460)
        painter.drawEllipse(self.width() - 270, -170, 540, 540)
        painter.setPen(QPen(QColor(234, 65, 89, 105), 2))
        y = self.height() * 0.78
        w = self.width()
        path = QPainterPath()
        path.moveTo(0, y)
        for x, offset in [
            (0.25, 0),
            (0.3, -8),
            (0.35, 6),
            (0.4, -35),
            (0.45, 32),
            (0.5, -7),
            (0.56, 0),
            (1, 0),
        ]:
            path.lineTo(w * x, y + offset)
        painter.drawPath(path)


class LoginForm(QWidget):
    submitted = Signal(str, str)
    register_requested = Signal()

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(17)
        layout.addWidget(label("ДОСТУП СОТРУДНИКА", "Eyebrow"))
        layout.addWidget(label("Вход в систему", "PageTitle"))
        layout.addWidget(
            label(
                "Рады видеть вас снова. Войдите в свой аккаунт.", muted=True, wrap=True
            )
        )
        layout.addSpacing(10)
        self.email = Field("Электронная почта", "name@example.com", limit=254)
        self.password = Field("Пароль", "Введите пароль", password=True, limit=128)
        layout.addWidget(self.email)
        layout.addWidget(self.password)
        self.message = Message()
        layout.addWidget(self.message)
        self.submit = button("Войти в систему", primary=True)
        layout.addWidget(self.submit)
        self.switch = button("Создать аккаунт", name="Link")
        layout.addWidget(self.switch)
        self.forgot = button("Забыли пароль?", name="Link")
        layout.addWidget(self.forgot)
        layout.addWidget(
            label(
                "Используйте выданные администратором данные или зарегистрируйтесь с подтверждением почты.",
                muted=True,
                wrap=True,
            )
        )
        layout.addSpacing(5)
        layout.addWidget(label("Вход по электронной почте и паролю", "Micro"))
        self.submit.clicked.connect(self._submit)
        self.password.edit.returnPressed.connect(self._submit)
        self.email.edit.returnPressed.connect(self.password.edit.setFocus)
        self.switch.clicked.connect(self.register_requested)

    def _submit(self):
        self.submitted.emit(self.email.edit.text(), self.password.edit.text())

    def set_busy(self, busy: bool):
        for widget in [self.email, self.password, self.submit, self.switch]:
            widget.setEnabled(not busy)
        self.submit.setText("Выполняется вход…" if busy else "Войти в систему")


class RegistrationForm(EmployeeForm):
    login_requested = Signal()

    def __init__(self):
        super().__init__()
        self.layout().insertWidget(0, label("Регистрация", "PageTitle"))
        self.layout().insertWidget(
            1,
            label(
                "Подтвердите свою почту, чтобы создать аккаунт сотрудника.",
                muted=True,
                wrap=True,
            ),
        )
        # В узкой форме размещаем поля в один столбец.
        grid = self.layout().itemAt(2).layout()
        fields = [self.name, self.email, self.password, self.confirmation]
        for field in fields:
            grid.removeWidget(field)
        for row, field in enumerate(fields):
            grid.addWidget(field, row, 0, 1, 2)
        self.submit.setText("Получить код")
        self.hint.setText(
            "Пароль: от 8 до 128 символов, хотя бы одна буква и одна цифра. На указанную почту придёт код подтверждения."
        )
        self.reset.setText("Назад")
        self.reset.clicked.connect(self.login_requested)

    def set_busy(self, busy):
        self.setEnabled(not busy)
        self.submit.setText("Отправляем код…" if busy else "Получить код")


class VerificationForm(QWidget):
    submitted = Signal(str)
    resend_requested = Signal()
    login_requested = Signal()

    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(18)
        box.addWidget(label("Подтверждение почты", "PageTitle"))
        self.description = label("", muted=True, wrap=True)
        box.addWidget(self.description)
        self.code = Field("Код из письма", "6 цифр", limit=6)
        box.addWidget(self.code)
        box.addWidget(
            label(
                "Код действует 10 минут. Если письма нет, проверьте папку «Спам».",
                "Micro",
                wrap=True,
            )
        )
        self.message = Message()
        box.addWidget(self.message)
        self.submit = button("Подтвердить почту", primary=True)
        self.resend = button("Отправить код повторно")
        self.back = button("Вернуться к входу", name="Link")
        box.addWidget(self.submit)
        box.addWidget(self.resend)
        box.addWidget(self.back)
        self.submit.clicked.connect(lambda: self.submitted.emit(self.code.edit.text()))
        self.code.edit.returnPressed.connect(
            lambda: self.submitted.emit(self.code.edit.text())
        )
        self.resend.clicked.connect(self.resend_requested)
        self.back.clicked.connect(self.login_requested)

    def set_busy(self, busy):
        self.setEnabled(not busy)


class AuthView(QWidget):
    def __init__(self):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.brand_panel = BrandPanel()
        layout.addWidget(self.brand_panel, 5)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right = QWidget()
        right.setStyleSheet("QWidget#AuthRight { background: #FFFFFF; }")
        right.setObjectName("AuthRight")
        area = QVBoxLayout(right)
        area.setContentsMargins(38, 34, 38, 34)
        area.addStretch()
        self.forms = QStackedWidget()
        self.forms.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.forms.setFixedWidth(450)
        self.login = LoginForm()
        self.registration = RegistrationForm()
        self.verification = VerificationForm()
        self.forms.addWidget(self.login)
        self.forms.addWidget(self.registration)
        self.forms.addWidget(self.verification)
        self.login.setFixedWidth(450)
        self.registration.setFixedWidth(450)
        self.verification.setFixedWidth(450)
        self.forms.currentChanged.connect(self._fit_form)
        self.login.message.changed.connect(self._fit_form)
        self.registration.message.changed.connect(self._fit_form)
        self.verification.message.changed.connect(self._fit_form)
        self._fit_form()
        area.addWidget(self.forms, 0, Qt.AlignmentFlag.AlignHCenter)
        area.addStretch()
        scroll.setWidget(right)
        layout.addWidget(scroll, 6)
        self.login.register_requested.connect(self.show_registration)
        self.registration.login_requested.connect(self.show_login)
        self.verification.login_requested.connect(self.show_login)

    def _fit_form(self, index=None):
        current = self.forms.currentWidget()
        current.layout().activate()
        self.forms.setFixedHeight(current.sizeHint().height() + 28)

    def show_login(self):
        self.registration.clear()
        self.verification.code.edit.clear()
        self.verification.message.clear()
        self.login.message.clear()
        self.login.password.reset_secret()
        self.forms.setCurrentWidget(self.login)
        self.login.email.edit.setFocus()

    def show_registration(self):
        self.login.password.reset_secret()
        self.registration.message.clear()
        self.forms.setCurrentWidget(self.registration)
        self.registration.name.edit.setFocus()

    def show_verification(self, email):
        self.registration.clear()
        self.login.password.reset_secret()
        self.verification.description.setText(
            f"Письмо с кодом отправлено на {email}. Введите код, чтобы подтвердить адрес."
        )
        self.verification.code.edit.clear()
        self.verification.message.clear()
        self.forms.setCurrentWidget(self.verification)
        self.verification.code.edit.setFocus()
