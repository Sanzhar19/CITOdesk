"""Рабочие формы каталога, оплаты, отчётов, истории и сравнения."""

from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QComboBox,
    QSpinBox,
    QDoubleSpinBox,
    QLineEdit,
    QCheckBox,
    QTabWidget,
    QPlainTextEdit,
    QHeaderView,
)
from citodesk.operations import INVOICE_STATUSES
from citodesk.ui.components import button, label, Message, Field, card
from citodesk.ui.clinic import (
    table as clinic_table,
    date_edit,
    form_item,
    EditDialog,
    SortableItem,
    filling,
)


def table(headers):
    widget = clinic_table(headers)
    widget.horizontalHeader().setSectionResizeMode(
        QHeaderView.ResizeMode.ResizeToContents
    )
    widget.horizontalHeader().setMinimumSectionSize(85)
    widget.horizontalHeader().setMaximumSectionSize(420)
    widget.horizontalHeader().setStretchLastSection(True)
    return widget


def readable(invoices):
    """Копия строк чеков с русским названием статуса."""
    return [
        dict(r, status=INVOICE_STATUSES.get(r["status"], r["status"])) for r in invoices
    ]


def fill(widget, records, keys):
    with filling(widget, len(records)):
        _fill_rows(widget, records, keys)


def _fill_rows(widget, records, keys):
    for i, row in enumerate(records):
        for j, key in enumerate(keys):
            value = row.get(key, "")
            display = (
                value.strftime("%d.%m.%Y %H:%M")
                if hasattr(value, "hour")
                else str(value)
            )
            item = SortableItem(display)
            item.setToolTip(display)
            item.setData(Qt.ItemDataRole.UserRole, row.get("id"))
            item.setData(Qt.ItemDataRole.UserRole + 1, value)
            widget.setItem(i, j, item)


def selected_id(widget):
    row = widget.currentRow()
    return (
        widget.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if row >= 0 and widget.item(row, 0)
        else None
    )


class PeriodBar(QWidget):
    def __init__(self):
        super().__init__()
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.start = date_edit(date.today().replace(day=1))
        self.end = date_edit()
        self.refresh = button("Обновить")
        box.addWidget(form_item("С", self.start))
        box.addWidget(form_item("По", self.end))
        box.addWidget(self.refresh)

    def values(self):
        return self.start.date().toPython(), self.end.date().toPython()


class CatalogDialog(EditDialog):
    def __init__(self, parent, item=None):
        super().__init__(
            "Изменить позицию" if item else "Новая услуга или товар", parent
        )
        self.item = item
        self.name = Field("Название *", "Название услуги или товара")
        self.kind = QComboBox()
        self.kind.addItem("Услуга", "service")
        self.kind.addItem("Товар аптеки", "medicine")
        self.price = QDoubleSpinBox()
        self.price.setRange(0, 999999999.99)
        self.price.setSuffix(" ₸")
        self.stock = QSpinBox()
        self.stock.setRange(0, 1000000)
        self.active = QCheckBox("Доступно для новых чеков")
        self.active.setChecked(True)
        self.fields.addWidget(self.name, 0, 0, 1, 2)
        self.fields.addWidget(form_item("Тип", self.kind), 1, 0)
        self.fields.addWidget(form_item("Цена", self.price), 1, 1)
        self.fields.addWidget(form_item("Начальный остаток товара", self.stock), 2, 0)
        self.fields.addWidget(self.active, 2, 1)
        if item:
            self.name.edit.setText(item["name"])
            self.kind.setCurrentIndex(self.kind.findData(item["kind"]))
            self.price.setValue(float(item["price"]))
            self.stock.setValue(item["stock"])
            self.active.setChecked(item["active"])
            self.kind.setEnabled(False)
            self.stock.setEnabled(False)
        self.resize(700, 400)


class ChargeDialog(EditDialog):
    def __init__(self, parent, appointments, catalog, patients):
        super().__init__("Услуги и оплата завершённого приёма", parent)
        self.request_key = str(uuid4())
        self.lines = []
        self.catalog = {r["id"]: r for r in catalog}
        self.patients = {p.id: p for p in patients}
        self.appointments = {a.id: a for a in appointments}
        self.appointment = QComboBox()
        for a in appointments:
            self.appointment.addItem(
                f"#{a.id} · {a.patient_name} · {a.starts_at:%d.%m %H:%M} · {a.doctor_name}",
                a.id,
            )
        self.item = QComboBox()
        for r in catalog:
            self.item.addItem(
                f"{r['name']} — {r['price']} ₸"
                + (f" · осталось {r['stock']}" if r["kind"] == "medicine" else ""),
                r["id"],
            )
        self.quantity = QSpinBox()
        self.quantity.setRange(1, 999)
        self.add = button("Добавить в чек")
        self.remove = button("Убрать выбранную")
        self.table = table(["Позиция", "Кол-во", "Цена", "Сумма"])
        self.table.setMinimumHeight(170)
        self.insurance = QCheckBox(
            "Использовать страховой остаток; остальное — наличными"
        )
        self.insurance.setChecked(True)
        self.total = label("Добавьте услуги, которые фактически оказаны.", wrap=True)
        self.fields.addWidget(
            form_item("Завершённый приём *", self.appointment), 0, 0, 1, 3
        )
        self.fields.addWidget(form_item("Услуга или товар", self.item), 1, 0)
        self.fields.addWidget(form_item("Количество", self.quantity), 1, 1)
        self.fields.addWidget(self.add, 1, 2)
        self.fields.addWidget(self.table, 2, 0, 1, 3)
        self.fields.addWidget(self.remove, 3, 0)
        self.fields.addWidget(self.insurance, 4, 0, 1, 3)
        self.fields.addWidget(self.total, 5, 0, 1, 3)
        self.submit.setText("Подтвердить оказание и оплату")
        self.add.clicked.connect(self.add_line)
        self.remove.clicked.connect(self.remove_line)
        self.insurance.toggled.connect(self.update_total)
        self.appointment.currentIndexChanged.connect(self.update_total)
        self.resize(950, 720)

    def add_line(self):
        identifier = self.item.currentData()
        if identifier is None:
            return
        self.lines.append((identifier, self.quantity.value()))
        self.update_total()

    def remove_line(self):
        index = self.table.currentRow()
        if index >= 0:
            self.lines.pop(index)
            self.update_total()

    def update_total(self):
        entries = []
        total = Decimal("0")
        for index, (identifier, quantity) in enumerate(self.lines):
            r = self.catalog[identifier]
            amount = r["price"] * quantity
            total += amount
            entries.append(
                dict(
                    id=index,
                    name=r["name"],
                    quantity=quantity,
                    price=r["price"],
                    amount=amount,
                )
            )
        fill(self.table, entries, ["name", "quantity", "price", "amount"])
        # Preserve cart row order so remove-by-row remains unambiguous.
        self.table.setSortingEnabled(False)
        a = self.appointments.get(self.appointment.currentData())
        p = self.patients.get(a.patient_id) if a else None
        covered = (
            min(p.balance, total) if p and self.insurance.isChecked() else Decimal("0")
        )
        self.total.setText(
            f"Итого: {total:.2f} ₸. Страховка: {covered:.2f} ₸. Принять наличными: {total - covered:.2f} ₸.\nСуммы будут перепроверены при сохранении. Повторный клик не создаёт второй чек."
        )


class OperationsPage(QWidget):
    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(label("Услуги и аптека", "PageTitle"))
        box.addWidget(
            label(
                "Каталог → завершённый приём → чек → страховой остаток и склад.",
                muted=True,
                wrap=True,
            )
        )
        self.message = Message()
        box.addWidget(self.message)
        self.tabs = QTabWidget()
        box.addWidget(self.tabs)
        catalog = QWidget()
        lay = QVBoxLayout(catalog)
        actions = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Название услуги или товара")
        self.refresh = button("Найти")
        self.add = button("+ Позиция", primary=True)
        self.edit = button("Изменить / отключить")
        self.restock = button("Приход товара")
        for w in (self.search, self.refresh):
            actions.addWidget(w)
        lay.addLayout(actions)
        edit_actions = QHBoxLayout()
        for w in (self.add, self.edit, self.restock):
            edit_actions.addWidget(w)
        edit_actions.addStretch()
        lay.addLayout(edit_actions)
        self.catalog = table(["№", "Название", "Тип", "Цена, ₸", "Склад", "Доступно"])
        lay.addWidget(self.catalog)
        bills = QWidget()
        lay = QVBoxLayout(bills)
        self.period = PeriodBar()
        lay.addWidget(self.period)
        actions = QHBoxLayout()
        self.charge = button("+ Оказанные услуги / оплата", primary=True)
        self.refund = button("Возврат чека")
        self.details = button("Позиции чека")
        for w in (self.charge, self.refund, self.details):
            actions.addWidget(w)
        actions.addStretch()
        lay.addLayout(actions)
        self.invoices = table(
            [
                "Чек",
                "Дата",
                "Пациент",
                "Всего, ₸",
                "Страховка, ₸",
                "Наличные, ₸",
                "Статус",
            ]
        )
        lay.addWidget(self.invoices)
        self.tabs.addTab(catalog, "Каталог и склад")
        self.tabs.addTab(bills, "Оказанные услуги и чеки")
        self.records = []
        self.bills = []

    def set_data(self, catalog, invoices, user):
        self.records = catalog
        self.bills = invoices
        fill(
            self.catalog,
            [
                dict(
                    r,
                    kind={"service": "Услуга", "medicine": "Товар"}[r["kind"]],
                    active="Да" if r["active"] else "Нет",
                )
                for r in catalog
            ],
            ["id", "name", "kind", "price", "stock", "active"],
        )
        fill(
            self.invoices,
            readable(invoices),
            [
                "id",
                "created_at",
                "patient_name",
                "total",
                "insurance",
                "cash",
                "status",
            ],
        )
        for w in (self.add, self.edit, self.restock):
            w.setVisible(user.role in ("admin", "pharmacy"))
        self.charge.setVisible(
            user.role in ("admin", "pharmacy", "registry", "employee")
        )
        self.refund.setVisible(user.is_admin)

    def clear(self):
        self.catalog.setRowCount(0)
        self.invoices.setRowCount(0)
        self.records = []
        self.bills = []
        self.message.clear()


class RevenueChart(QWidget):
    def __init__(self):
        super().__init__()
        self.data = []
        self.setMinimumHeight(210)

    def set_data(self, daily):
        self.data = list(daily.items())
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("white"))
        painter.setPen(QColor("#445066"))
        painter.drawText(16, 24, "Выручка по дням, ₸ (возвращённые чеки исключены)")
        if not self.data or max(float(v) for _, v in self.data) == 0:
            painter.drawText(16, 65, "За этот период оплаченных услуг нет.")
            return
        # Aggregate to at most 31 bars for longer periods.
        group = max(1, (len(self.data) + 30) // 31)
        points = []
        for i in range(0, len(self.data), group):
            points.append(
                (self.data[i][0], sum(float(v) for _, v in self.data[i : i + group]))
            )
        maximum = max(v for _, v in points)
        width = max(1, (self.width() - 100) / len(points))
        height = self.height() - 80
        for i, (day, value) in enumerate(points):
            bar = int(height * value / maximum)
            x = int(75 + i * width)
            painter.fillRect(
                x,
                self.height() - 40 - bar,
                max(1, int(width) - 4),
                bar,
                QColor("#df1933"),
            )
            if i % max(1, len(points) // 8) == 0:
                painter.drawText(x, self.height() - 15, day.strftime("%d.%m"))
        painter.drawText(8, 50, f"{maximum:,.0f}")
        painter.drawText(20, self.height() - 40, "0")


class ReportsPage(QWidget):
    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(label("Отчёты центра", "PageTitle"))
        self.message = Message()
        box.addWidget(self.message)
        self.period = PeriodBar()
        box.addWidget(self.period)
        self.metrics = label(
            "Выберите период и обновите отчёт.", "SectionTitle", wrap=True
        )
        box.addWidget(self.metrics)
        self.chart = RevenueChart()
        box.addWidget(self.chart)
        self.table = table(
            [
                "Чек",
                "Дата",
                "Пациент",
                "Врач",
                "Всего, ₸",
                "Страховка",
                "Наличные",
                "Статус",
            ]
        )
        box.addWidget(self.table)
        actions = QHBoxLayout()
        self.export = button("Сохранить CSV / HTML / PDF", primary=True)
        self.preview = button("Просмотр отчёта")
        self.send = button("Отправить на почту")
        for w in (self.export, self.preview, self.send):
            actions.addWidget(w)
        actions.addStretch()
        box.insertLayout(3, actions)
        self.report = None

    def set_report(self, report):
        self.report = report
        self.metrics.setText(
            f"Выручка: {report['total']:,.2f} ₸ · страховая: {report['insurance']:,.2f} ₸ · наличные: {report['cash']:,.2f} ₸\nЗавершено: {report['completed']} · отменено: {report['cancelled']} · чеков с учётом возвратов: {len(report['invoices'])}"
        )
        fill(
            self.table,
            readable(report["invoices"]),
            [
                "id",
                "created_at",
                "patient_name",
                "doctor_name",
                "total",
                "insurance",
                "cash",
                "status",
            ],
        )
        self.chart.set_data(report["daily"])

    def clear(self):
        self.report = None
        self.table.setRowCount(0)
        self.chart.set_data({})
        self.metrics.setText("Выберите период.")
        self.message.clear()


class HistoryPage(QWidget):
    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(label("История действий", "PageTitle"))
        box.addWidget(
            label("Администратор видит все действия, сотрудник — свои.", muted=True)
        )
        self.message = Message()
        box.addWidget(self.message)
        self.period = PeriodBar()
        box.addWidget(self.period)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Действие или номер операции")
        box.addWidget(self.search)
        self.table = table(["№", "Дата", "Сотрудник", "Действие", "Подробности"])
        box.addWidget(self.table)

    def clear(self):
        self.table.setRowCount(0)
        self.search.clear()
        self.message.clear()


class ComparePage(QWidget):
    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(label("Сравнение вариантов записи", "PageTitle"))
        box.addWidget(
            label(
                "Выберите врача и время по ожиданию, цене консультации и удобству. Прогноз загрузки обучается на прошлых записях.",
                muted=True,
                wrap=True,
            )
        )
        self.message = Message()
        box.addWidget(self.message)
        options = QHBoxLayout()
        self.day = date_edit(date.today() + timedelta(days=1))
        self.specialty = QLineEdit()
        self.specialty.setPlaceholderText("Например, терапевт; пусто — все")
        self.preferred = QSpinBox()
        self.preferred.setRange(9, 17)
        self.preferred.setValue(10)
        options.addWidget(form_item("Начиная с даты (7 дней)", self.day))
        options.addWidget(form_item("Специальность", self.specialty))
        options.addWidget(form_item("Удобный час", self.preferred))
        box.addLayout(options)
        weights = QHBoxLayout()
        self.weights = []
        for title, value in [
            ("Вес ожидания", 50),
            ("Вес цены", 20),
            ("Вес удобства", 30),
        ]:
            spin = QSpinBox()
            spin.setRange(0, 100)
            spin.setValue(value)
            self.weights.append(spin)
            weights.addWidget(form_item(title, spin))
        self.refresh = button("Сравнить варианты", primary=True)
        weights.addWidget(self.refresh)
        box.addLayout(weights)
        self.explanation = label(
            "Оценка — сумма нормализованных критериев с указанными весами. При равенстве сначала более ранний слот.",
            wrap=True,
        )
        box.addWidget(self.explanation)
        self.table = table(
            [
                "Врач",
                "Специальность",
                "Дата и время",
                "Цена, ₸",
                "Ожидание, ч",
                "Удобство",
                "Загрузка, %",
                "Оценка",
            ]
        )
        box.addWidget(self.table)
        self.book = button("Записать на выбранный вариант", primary=True)
        box.insertWidget(box.count() - 1, self.book)
        self.results = []

    def clear(self):
        self.results = []
        self.table.setRowCount(0)
        self.message.clear()
        self.explanation.setText("Сравните доступные варианты.")
