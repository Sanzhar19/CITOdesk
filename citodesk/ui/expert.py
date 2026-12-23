"""Страница «Экспертная оценка»: веса, баллы экспертов, рейтинг и объяснение."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QProgressBar,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from citodesk.expert import ALTERNATIVES, CRITERIA, MIN_EXPERTS
from citodesk.ui.clinic import form_item
from citodesk.ui.components import Message, button, card, label


class ExpertSheet(QWidget):
    """Бланк одного эксперта: строки — варианты, столбцы — критерии."""

    def __init__(self, number):
        super().__init__()
        grid = QGridLayout(self)
        self.name = QLineEdit()
        self.name.setMaxLength(120)
        self.name.setPlaceholderText("Имя и фамилия эксперта")
        self.name.setAccessibleName(f"Эксперт {number}")
        grid.addWidget(self.name, 0, 0, 1, len(CRITERIA) + 1)
        for column, (criterion, _) in enumerate(CRITERIA, 1):
            grid.addWidget(label(criterion, "FieldLabel", wrap=True), 1, column)
        self.marks = []
        for row, alternative in enumerate(ALTERNATIVES, 2):
            grid.addWidget(label(alternative, wrap=True), row, 0)
            line = []
            for column, (criterion, _) in enumerate(CRITERIA, 1):
                spin = QSpinBox()
                spin.setRange(0, 10)
                spin.setSpecialValueText("—")  # 0 = оценка ещё не поставлена
                spin.setAccessibleName(f"{alternative}: {criterion}")
                grid.addWidget(spin, row, column)
                line.append(spin)
            self.marks.append(line)
        grid.setColumnStretch(0, 2)

    def values(self):
        return [[spin.value() for spin in line] for line in self.marks]

    def clear(self):
        self.name.clear()
        for line in self.marks:
            for spin in line:
                spin.setValue(0)


class ExpertPage(QWidget):
    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(label("Экспертная оценка", "PageTitle"))
        box.addWidget(
            label(
                "Что улучшить в центре первым? Три эксперта ставят баллы от 1 до 10 (больше — лучше), "
                "программа считает рейтинг и сверяет его с данными базы.",
                muted=True,
                wrap=True,
            )
        )
        self.message = Message()
        box.addWidget(self.message)

        weights = QHBoxLayout()
        self.weights = []
        for criterion, value in CRITERIA:
            spin = QSpinBox()
            spin.setRange(0, 100)
            spin.setValue(value)
            spin.setSuffix(" %")
            self.weights.append(spin)
            weights.addWidget(form_item(criterion, spin))
        box.addLayout(weights)

        self.tabs = QTabWidget()
        self.sheets = [ExpertSheet(i + 1) for i in range(MIN_EXPERTS)]
        for number, sheet in enumerate(self.sheets, 1):
            self.tabs.addTab(sheet, f"Эксперт {number}")
        box.addWidget(self.tabs)

        actions = QHBoxLayout()
        self.calculate = button("Рассчитать", primary=True)
        self.history = button("История")
        self.reset = button("Очистить")
        for widget in (self.calculate, self.history, self.reset):
            actions.addWidget(widget)
        actions.addStretch()
        box.addLayout(actions)

        frame, inner = card()
        inner.addWidget(label("Рейтинг и рекомендации", "SectionTitle"))
        self.rows = []
        for _ in ALTERNATIVES:
            line = QHBoxLayout()
            name = label("", wrap=True)
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setTextVisible(False)
            bar.setStyleSheet(
                "QProgressBar{border:none;border-radius:6px;background:#F0F2F6;max-height:14px;}"
                "QProgressBar::chunk{border-radius:6px;background:#DA2132;}"
            )
            total = label("")
            total.setMinimumWidth(80)
            total.setAlignment(Qt.AlignmentFlag.AlignRight)
            line.addWidget(name, 2)
            line.addWidget(bar, 3)
            line.addWidget(total)
            inner.addLayout(line)
            self.rows.append((name, bar, total))
        self.recommendation = label("", "SectionTitle", wrap=True)
        self.explanation = label("", wrap=True)
        inner.addWidget(self.recommendation)
        inner.addWidget(self.explanation)
        box.addWidget(frame)
        box.addStretch()
        self.reset.clicked.connect(self.clear)
        self.clear()

    def values(self):
        return (
            [sheet.name.text() for sheet in self.sheets],
            [sheet.values() for sheet in self.sheets],
            [spin.value() for spin in self.weights],
        )

    def show_result(self, result):
        for (name, bar, total), item in zip(self.rows, result["rating"]):
            name.setText(f"{item['place']}. {item['name']}")
            bar.setValue(round(item["total"] * 100))
            total.setText(f"{item['total']:.2f}")
        self.recommendation.setText(result["recommendation"])
        self.explanation.setText(result["explanation"])
        self.message.display(f"Оценка #{result['id']} сохранена в базе данных.", True)

    def clear(self):
        for sheet in self.sheets:
            sheet.clear()
        for spin, (_, value) in zip(self.weights, CRITERIA):
            spin.setValue(value)
        for name, bar, total in self.rows:
            name.setText("—")
            bar.setValue(0)
            total.setText("")
        self.recommendation.setText("Рекомендация появится после расчёта.")
        self.explanation.setText("")
        self.message.clear()
