from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def label(text: str, name: str = "", muted: bool = False, wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        widget.setObjectName(name)
    widget.setProperty("muted", muted)
    widget.setWordWrap(wrap)
    return widget


def button(text: str, primary: bool = False, name: str = "") -> QPushButton:
    widget = QPushButton(text)
    widget.setObjectName(name or ("Primary" if primary else "Secondary"))
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.setMinimumHeight(44)
    return widget


def card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("Card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(26, 24, 26, 24)
    layout.setSpacing(14)
    return frame, layout


def divider() -> QFrame:
    frame = QFrame()
    frame.setObjectName("Divider")
    frame.setFixedHeight(1)
    return frame


def logo_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#DD2334"))
    painter.drawRoundedRect(1, 1, 62, 62, 16, 16)
    painter.setBrush(QColor("white"))
    painter.drawRoundedRect(18, 28, 28, 8, 1, 1)
    painter.drawRoundedRect(28, 18, 8, 28, 1, 1)
    painter.end()
    return QIcon(pixmap)


def brand(dark: bool = False) -> QWidget:
    widget = QWidget()
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    icon = QLabel()
    icon.setPixmap(logo_icon().pixmap(34, 34))
    layout.addWidget(icon)
    text = QLabel('CITO<span style="color:#ef4654">desk</span>')
    text.setObjectName("LogoDark" if dark else "Logo")
    layout.addWidget(text)
    layout.addStretch()
    return widget


class Message(QLabel):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("Message")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setAccessibleName("Сообщение о результате операции")
        self.hide()

    def display(self, text: str, success: bool = False):
        self.setProperty("kind", "success" if success else "error")
        self.setText(text)
        self.style().unpolish(self)
        self.style().polish(self)
        self.show()
        self.changed.emit()

    def clear(self):
        super().clear()
        self.hide()
        self.changed.emit()


class Field(QWidget):
    def __init__(
        self,
        title: str,
        placeholder: str = "",
        password: bool = False,
        limit: int = 120,
    ):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        caption = label(title, "FieldLabel")
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setMaxLength(limit)
        self.edit.setAccessibleName(title)
        caption.setBuddy(self.edit)
        if password:
            self.edit.setEchoMode(QLineEdit.EchoMode.Password)
            self.toggle_action = QAction(self._eye_icon(), "Показать пароль", self.edit)
            self.edit.addAction(
                self.toggle_action, QLineEdit.ActionPosition.TrailingPosition
            )
            self.toggle_action.triggered.connect(self.toggle_password)
        layout.addWidget(caption)
        layout.addWidget(self.edit)

    @staticmethod
    def _eye_icon() -> QIcon:
        pixmap = QPixmap(22, 22)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#8993A4"), 1.6))
        path = QPainterPath()
        path.moveTo(2, 11)
        path.quadTo(11, 0, 20, 11)
        path.quadTo(11, 22, 2, 11)
        painter.drawPath(path)
        painter.drawEllipse(8, 8, 6, 6)
        painter.end()
        return QIcon(pixmap)

    def toggle_password(self):
        show = self.edit.echoMode() == QLineEdit.EchoMode.Password
        self.edit.setEchoMode(
            QLineEdit.EchoMode.Normal if show else QLineEdit.EchoMode.Password
        )
        self.toggle_action.setText("Скрыть пароль" if show else "Показать пароль")

    def reset_secret(self):
        self.edit.clear()
        self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.toggle_action.setText("Показать пароль")


class Avatar(QLabel):
    def __init__(self, size: int = 64):
        super().__init__()
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(
            f"background:#FCE6E9;color:#C92638;border-radius:{size // 2}px;"
            f"font-size:{size // 3}px;font-weight:700;"
        )
