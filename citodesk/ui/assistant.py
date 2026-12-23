from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QPlainTextEdit,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from citodesk.ui.components import Message, button, card, label


class AssistantPage(QWidget):
    submitted = Signal(str)

    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(18)
        box.addWidget(label("ИИ-помощник", "PageTitle"))
        box.addWidget(label("Задайте вопрос по работе с CITOdesk.", muted=True))
        frame, content = card()
        content.addWidget(label("Ваш вопрос", "SectionTitle"))
        content.addWidget(
            label(
                "Текст вопроса отправляется сервису Groq. Не вводите персональные данные пациентов, диагнозы, пароли и коды подтверждения.",
                muted=True,
                wrap=True,
            )
        )
        self.question = QPlainTextEdit()
        self.question.setPlaceholderText("Например: как отредактировать мой профиль?")
        self.question.setMinimumHeight(100)
        self.question.setMaximumHeight(150)
        self.question.setAccessibleName("Вопрос ИИ-помощнику")
        self.question.setStyleSheet(
            "border:1px solid #DCE1E8;border-radius:8px;padding:10px;background:white;"
        )
        content.addWidget(self.question)
        actions = QHBoxLayout()
        self.submit = button("Спросить ИИ", primary=True)
        self.reset = button("Очистить")
        actions.addWidget(self.submit)
        actions.addWidget(self.reset)
        actions.addStretch()
        content.addLayout(actions)
        self.message = Message()
        content.addWidget(self.message)
        content.addWidget(label("Ответ", "SectionTitle"))
        self.answer = QTextBrowser()
        self.answer.setOpenExternalLinks(False)
        self.answer.setMinimumHeight(200)
        self.answer.setStyleSheet(
            "border:1px solid #E6E9EF;border-radius:8px;padding:12px;background:#F8F9FC;"
        )
        content.addWidget(self.answer)
        box.addWidget(frame)
        box.addStretch()
        self.submit.clicked.connect(
            lambda: self.submitted.emit(self.question.toPlainText())
        )
        self.reset.clicked.connect(self.clear)

    def clear(self):
        self.question.clear()
        self.answer.clear()
        self.message.clear()
