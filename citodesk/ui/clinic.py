"""Формы пациентов и расписания в общей теме CITOdesk."""

from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from citodesk.clinic import is_work_day, next_work_day
from citodesk.clinical_models import APPOINTMENT_STATUSES, BLOOD_GROUPS, SEXES
from citodesk.ui.components import Field, Message, button, card, label


def date_edit(value=None):
    widget = QDateEdit(QDate(value or date.today()))
    widget.setDisplayFormat("dd.MM.yyyy")
    widget.setCalendarPopup(True)
    widget.setMinimumDate(QDate(1900, 1, 1))
    return widget


def form_item(title, widget):
    wrapper = QWidget()
    layout = QVBoxLayout(wrapper)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(7)
    layout.setAlignment(Qt.AlignmentFlag.AlignTop)
    caption = label(title, "FieldLabel")
    caption.setBuddy(widget)
    widget.setAccessibleName(title)
    layout.addWidget(caption)
    layout.addWidget(widget)
    return wrapper


def table(headers):
    widget = QTableWidget(0, len(headers))
    widget.setHorizontalHeaderLabels(headers)
    widget.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    widget.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    widget.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    widget.verticalHeader().hide()
    widget.setShowGrid(False)
    widget.setAlternatingRowColors(True)
    widget.setMinimumHeight(300)
    widget.horizontalHeader().setSectionResizeMode(
        QHeaderView.ResizeMode.ResizeToContents
    )
    widget.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
    return widget


class SortableItem(QTableWidgetItem):
    def __lt__(self, other):
        left = self.data(Qt.ItemDataRole.UserRole + 1)
        right = other.data(Qt.ItemDataRole.UserRole + 1)
        return (
            left < right
            if left is not None and right is not None
            else super().__lt__(other)
        )


@contextmanager
def filling(widget, count):
    """Быстрое заполнение: ширина столбцов и сортировка — один раз в конце.

    Иначе Qt пересчитывает все столбцы после каждой ячейки, и список
    из сотен строк открывается десятки секунд.
    """
    header = widget.horizontalHeader()
    modes = [header.sectionResizeMode(i) for i in range(header.count())]
    header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
    widget.setUpdatesEnabled(False)
    widget.setSortingEnabled(False)
    widget.setRowCount(count)
    try:
        yield
    finally:
        widget.setSortingEnabled(True)
        for index, mode in enumerate(modes):
            header.setSectionResizeMode(index, mode)
        widget.setUpdatesEnabled(True)


def fill_table(widget, records, values):
    with filling(widget, len(records)):
        _fill_rows(widget, records, values)


def _fill_rows(widget, records, values):
    for row, record in enumerate(records):
        for column, text in enumerate(values(record)):
            sort_value, display = (
                text if isinstance(text, tuple) else (str(text).casefold(), str(text))
            )
            item = SortableItem(str(display))
            item.setData(Qt.ItemDataRole.UserRole, record.id)
            item.setData(Qt.ItemDataRole.UserRole + 1, sort_value)
            item.setToolTip(str(display))
            widget.setItem(row, column, item)


class EditDialog(QDialog):
    submitted = Signal()

    def __init__(self, title, parent):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setObjectName("Root")
        self.busy = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(15)
        layout.addWidget(label(title, "SectionTitle"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.content = QWidget()
        self.fields = QGridLayout(self.content)
        self.fields.setContentsMargins(0, 0, 8, 0)
        self.fields.setSpacing(15)
        scroll.setWidget(self.content)
        layout.addWidget(scroll, 1)
        self.message = Message()
        layout.addWidget(self.message)
        actions = QHBoxLayout()
        actions.addStretch()
        self.cancel = button("Отмена")
        self.submit = button("Сохранить", primary=True)
        actions.addWidget(self.cancel)
        actions.addWidget(self.submit)
        layout.addLayout(actions)
        self.cancel.clicked.connect(self.reject)
        self.submit.clicked.connect(self.submitted)
        self.resize(840, 670)

    def set_busy(self, busy):
        self.busy = busy
        self.setEnabled(not busy)

    def reject(self):
        if not self.busy:
            super().reject()


class PatientDialog(EditDialog):
    def __init__(self, parent, patient=None, readonly=False):
        super().__init__(
            "Карточка пациента"
            if readonly
            else ("Редактирование пациента" if patient else "Новый пациент"),
            parent,
        )
        self.patient = patient
        self.name = Field("ФИО пациента *", "Фамилия, имя и отчество")
        self.iin = Field("ИИН *", "12 цифр", limit=12)
        self.birth_date = date_edit(date(2000, 1, 1))
        self.birth_date.setMaximumDate(QDate.currentDate())
        self.sex = QComboBox()
        self.sex.addItems(SEXES)
        self.phone = Field("Телефон", "+7 700 123 45 67", limit=40)
        self.insurer = Field("Страховая компания", "Название компании")
        self.insurance_limit = QDoubleSpinBox()
        self.balance = QDoubleSpinBox()
        for widget in (self.insurance_limit, self.balance):
            widget.setRange(0, 999999999.99)
            widget.setDecimals(2)
            widget.setSuffix(" ₸")
            widget.setGroupSeparatorShown(True)
        self.blood_group = QComboBox()
        self.blood_group.addItems(BLOOD_GROUPS)
        self.allergies = QPlainTextEdit()
        self.allergies.setMaximumHeight(85)
        self.chronic_conditions = QPlainTextEdit()
        self.chronic_conditions.setMaximumHeight(85)
        entries = [
            self.name,
            self.iin,
            form_item("Дата рождения *", self.birth_date),
            form_item("Пол", self.sex),
            self.phone,
            self.insurer,
            form_item("Страховой лимит", self.insurance_limit),
            form_item("Остаток баланса", self.balance),
            form_item("Группа крови", self.blood_group),
            form_item("Аллергии", self.allergies),
            form_item("Хронические заболевания", self.chronic_conditions),
        ]
        for index, entry in enumerate(entries):
            self.fields.addWidget(entry, index // 2, index % 2)
        self.fields.setColumnStretch(0, 1)
        self.fields.setColumnStretch(1, 1)
        if patient:
            for key in ("name", "iin", "phone", "insurer"):
                getattr(self, key).edit.setText(getattr(patient, key))
            self.birth_date.setDate(QDate(patient.birth_date))
            self.sex.setCurrentText(patient.sex)
            self.blood_group.setCurrentText(patient.blood_group)
            self.insurance_limit.setValue(float(patient.insurance_limit))
            self.balance.setValue(float(patient.balance))
            self.balance.setReadOnly(True)
            self.insurance_limit.setReadOnly(True)
            self.balance.setToolTip(
                "Остаток изменяется при оплате услуг и возврате чека."
            )
            self.insurance_limit.setToolTip(
                "Начальные условия страховки задаются при создании карты."
            )
            self.allergies.setPlainText(patient.allergies)
            self.chronic_conditions.setPlainText(patient.chronic_conditions)
        if readonly:
            self.content.setEnabled(False)
            self.submit.hide()
            self.cancel.setText("Закрыть")
            self.message.display(
                f"Карта {patient.card_number}. Для изменения данных нажмите «Изменить» в списке пациентов.",
                success=True,
            )

    def values(self):
        return dict(
            name=self.name.edit.text(),
            iin=self.iin.edit.text(),
            birth_date=self.birth_date.date().toPython(),
            sex=self.sex.currentText(),
            phone=self.phone.edit.text(),
            insurer=self.insurer.edit.text(),
            insurance_limit=Decimal(str(self.insurance_limit.value())),
            balance=Decimal(str(self.balance.value())),
            blood_group=self.blood_group.currentText(),
            allergies=self.allergies.toPlainText(),
            chronic_conditions=self.chronic_conditions.toPlainText(),
        )


class PatientsPage(QWidget):
    refresh_requested = Signal()
    add_requested = Signal()
    edit_requested = Signal()
    view_requested = Signal()
    delete_requested = Signal()
    book_requested = Signal()

    def __init__(self):
        super().__init__()
        self.records = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)
        heading = QHBoxLayout()
        heading.addWidget(label("Пациенты", "PageTitle"))
        heading.addStretch()
        self.add = button("+ Новый пациент", primary=True)
        heading.addWidget(self.add)
        layout.addLayout(heading)
        layout.addWidget(
            label(
                "Карточки пациентов, контактные данные и сведения медкарты.",
                muted=True,
                wrap=True,
            )
        )
        self.message = Message()
        layout.addWidget(self.message)
        frame, box = card()
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("ФИО, ИИН или телефон")
        self.insurer = QComboBox()
        self.insurer.addItem("Все страховые компании", "")
        self.insurer.setMaximumWidth(210)
        self.find = button("Найти")
        self.reset = button("Сброс")
        for widget in (self.search, self.insurer, self.find, self.reset):
            filters.addWidget(widget)
        box.addLayout(filters)
        self.count = label("Пациентов: 0", "Micro")
        box.addWidget(self.count)
        self.table = table(
            ["№ карты", "ФИО", "ИИН", "Телефон", "Страховая", "Баланс, ₸"]
        )
        box.addWidget(self.table)
        actions = QHBoxLayout()
        for name, text, signal in [
            ("view", "Карточка", self.view_requested),
            ("edit", "Изменить", self.edit_requested),
            ("delete", "Удалить", self.delete_requested),
            ("book", "Записать на приём", self.book_requested),
        ]:
            widget = button(text)
            setattr(self, name, widget)
            actions.addWidget(widget)
            widget.clicked.connect(signal)
        actions.addStretch()
        box.addLayout(actions)
        layout.addWidget(frame)
        layout.addStretch()
        self.add.clicked.connect(self.add_requested)
        self.find.clicked.connect(self.refresh_requested)
        self.search.returnPressed.connect(self.refresh_requested)
        self.insurer.activated.connect(lambda: self.refresh_requested.emit())
        self.reset.clicked.connect(self.reset_filters)
        self.table.itemSelectionChanged.connect(self.update_actions)
        self.table.doubleClicked.connect(lambda: self.view_requested.emit())
        self.update_actions()

    def selected(self):
        item = self.table.item(self.table.currentRow(), 0)
        return next(
            (
                record
                for record in self.records
                if item and record.id == item.data(Qt.ItemDataRole.UserRole)
            ),
            None,
        )

    def update_actions(self):
        for widget in (self.view, self.edit, self.delete, self.book):
            widget.setEnabled(self.selected() is not None)

    def set_patients(self, records, insurers=None):
        self.records = records
        fill_table(
            self.table,
            records,
            lambda p: (
                p.card_number,
                p.name,
                p.iin,
                p.phone or "—",
                p.insurer or "—",
                (p.balance, f"{p.balance:,.2f}"),
            ),
        )
        self.count.setText(f"Найдено пациентов: {len(records)}")
        if insurers is not None:
            current = self.insurer.currentData()
            self.insurer.clear()
            self.insurer.addItem("Все страховые компании", "")
            for name in sorted(set(insurers)):
                self.insurer.addItem(name, name)
            self.insurer.setCurrentIndex(max(0, self.insurer.findData(current)))
        self.update_actions()

    def reset_filters(self):
        self.search.clear()
        self.insurer.setCurrentIndex(0)
        self.refresh_requested.emit()

    def clear(self):
        self.search.clear()
        self.insurer.clear()
        self.insurer.addItem("Все страховые компании", "")
        self.set_patients([])
        self.message.clear()


class AppointmentsPage(QWidget):
    refresh_requested = Signal()
    add_requested = Signal()
    edit_requested = Signal()
    cancel_requested = Signal()
    complete_requested = Signal()
    doctor_requested = Signal()

    def __init__(self):
        super().__init__()
        self.records = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)
        heading = QHBoxLayout()
        heading.addWidget(label("Запись на приём", "PageTitle"))
        heading.addStretch()
        self.add = button("+ Записать пациента", primary=True)
        heading.addWidget(self.add)
        layout.addLayout(heading)
        layout.addWidget(
            label(
                "Приёмы по 30 минут: пн–пт 09:00–18:00, перерыв 13:00–14:00. Суббота и воскресенье — выходные.",
                muted=True,
                wrap=True,
            )
        )
        self.message = Message()
        layout.addWidget(self.message)
        frame, box = card()
        filters = QGridLayout()
        self.day = date_edit()
        self.day.setMaximumWidth(160)
        self.all_dates = QCheckBox("Все даты")
        self.doctor = QComboBox()
        self.doctor.addItem("Все врачи", None)
        self.status = QComboBox()
        self.status.addItem("Все статусы", "")
        for key, text in APPOINTMENT_STATUSES.items():
            self.status.addItem(text, key)
        self.refresh = button("Обновить")
        filters.addWidget(self.day, 0, 0)
        filters.addWidget(self.all_dates, 0, 1)
        filters.addWidget(self.refresh, 0, 2)
        filters.addWidget(self.doctor, 1, 0, 1, 2)
        filters.addWidget(self.status, 1, 2)
        filters.setColumnStretch(1, 1)
        box.addLayout(filters)
        self.count = label("Записей: 0", "Micro")
        box.addWidget(self.count)
        self.table = table(["Дата и время", "Пациент", "Врач", "Кабинет", "Статус"])
        box.addWidget(self.table)
        actions = QHBoxLayout()
        for name, text, signal in [
            ("edit", "Изменить", self.edit_requested),
            ("cancel", "Отменить запись", self.cancel_requested),
            ("complete", "Приём завершён", self.complete_requested),
            ("new_doctor", "+ Врач", self.doctor_requested),
        ]:
            widget = button(text)
            setattr(self, name, widget)
            actions.addWidget(widget)
            widget.clicked.connect(signal)
        actions.addStretch()
        box.addLayout(actions)
        layout.addWidget(frame)
        layout.addStretch()
        self.add.clicked.connect(self.add_requested)
        self.refresh.clicked.connect(self.refresh_requested)
        self.day.dateChanged.connect(lambda: self.refresh_requested.emit())
        self.all_dates.toggled.connect(
            lambda checked: (
                self.day.setEnabled(not checked),
                self.refresh_requested.emit(),
            )
        )
        self.doctor.activated.connect(lambda: self.refresh_requested.emit())
        self.status.activated.connect(lambda: self.refresh_requested.emit())
        self.table.itemSelectionChanged.connect(self.update_actions)
        self.update_actions()

    def selected(self):
        item = self.table.item(self.table.currentRow(), 0)
        return next(
            (
                record
                for record in self.records
                if item and record.id == item.data(Qt.ItemDataRole.UserRole)
            ),
            None,
        )

    def update_actions(self):
        item = self.selected()
        active = item is not None and item.status == "scheduled"
        self.edit.setEnabled(active and item.starts_at > datetime.now())
        self.cancel.setEnabled(active)
        self.complete.setEnabled(active and item.starts_at <= datetime.now())

    def set_appointments(self, records, doctors, is_admin):
        self.records = records
        fill_table(
            self.table,
            records,
            lambda a: (
                (a.starts_at, a.starts_at.strftime("%d.%m.%Y %H:%M")),
                a.patient_name,
                f"{a.doctor_name} · {a.specialty}",
                a.room or "—",
                APPOINTMENT_STATUSES[a.status],
            ),
        )
        self.count.setText(f"Записей: {len(records)}")
        current = self.doctor.currentData()
        self.doctor.clear()
        self.doctor.addItem("Все врачи", None)
        for doctor in doctors:
            self.doctor.addItem(doctor.caption, doctor.id)
        self.doctor.setCurrentIndex(max(0, self.doctor.findData(current)))
        self.new_doctor.setVisible(is_admin)
        self.update_actions()

    def clear(self):
        self.day.blockSignals(True)
        self.day.setDate(QDate.currentDate())
        self.day.blockSignals(False)
        self.all_dates.blockSignals(True)
        self.all_dates.setChecked(False)
        self.all_dates.blockSignals(False)
        self.day.setEnabled(True)
        self.status.setCurrentIndex(0)
        self.set_appointments([], [], False)
        self.message.clear()


class AppointmentDialog(EditDialog):
    refresh_slots_requested = Signal()

    def __init__(self, parent, patients, doctors, appointment=None, patient_id=None):
        super().__init__(
            "Изменение записи" if appointment else "Запись пациента на приём", parent
        )
        self.appointment = appointment
        self.patient = QComboBox()
        self.doctor = QComboBox()
        for patient in patients:
            self.patient.addItem(f"{patient.name} · {patient.iin}", patient.id)
        for doctor in doctors:
            self.doctor.addItem(doctor.caption, doctor.id)
        self.patient.setEditable(True)
        self.patient.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.patient.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.day = date_edit(next_work_day(datetime.now()))
        self.day.setDateRange(QDate.currentDate(), QDate.currentDate().addYears(1))
        self.slot = QComboBox()
        self.reason = QPlainTextEdit()
        self.reason.setPlaceholderText(
            "Причина обращения или организационное примечание"
        )
        self.reason.setMaximumHeight(120)
        for index, (title, widget) in enumerate(
            [
                ("Пациент: поиск по ФИО или ИИН *", self.patient),
                ("Врач *", self.doctor),
                ("Дата *", self.day),
                ("Свободное время *", self.slot),
            ]
        ):
            self.fields.addWidget(form_item(title, widget), index // 2, index % 2)
        self.fields.addWidget(form_item("Примечание", self.reason), 2, 0, 1, 2)
        self.fields.addWidget(
            label(
                "30 минут на приём. Если подходящего времени нет, выберите другую дату или врача.",
                "Micro",
                wrap=True,
            ),
            3,
            0,
            1,
            2,
        )
        self.fields.setColumnStretch(0, 1)
        self.fields.setColumnStretch(1, 1)
        if appointment:
            patient_id = appointment.patient_id
            self.doctor.setCurrentIndex(self.doctor.findData(appointment.doctor_id))
            self.day.setDate(QDate(appointment.starts_at.date()))
            self.reason.setPlainText(appointment.reason)
        if patient_id is not None:
            self.patient.setCurrentIndex(self.patient.findData(patient_id))
        self.doctor.currentIndexChanged.connect(
            lambda: self.refresh_slots_requested.emit()
        )
        self.day.dateChanged.connect(lambda: self.refresh_slots_requested.emit())
        self.resize(820, 510)

    def set_slots(self, slots):
        preferred = (
            self.appointment.starts_at
            if self.appointment
            else getattr(self, "recommended_slot", None) or self.slot.currentData()
        )
        self.slot.clear()
        for value in slots:
            self.slot.addItem(value.strftime("%H:%M"), value)
        index = self.slot.findData(preferred)
        if index >= 0:
            self.slot.setCurrentIndex(index)
        self.submit.setEnabled(
            bool(slots) and self.patient.count() > 0 and self.doctor.count() > 0
        )
        if not slots:
            self.message.display(
                "На эту дату нет свободных слотов. Выберите другую дату или врача."
                if is_work_day(self.day.date().toPython())
                else "В субботу и воскресенье центр не работает. Выберите будний день."
            )
        else:
            self.message.clear()

    def patient_id(self):
        index = self.patient.currentIndex()
        return (
            self.patient.currentData()
            if index >= 0 and self.patient.currentText() == self.patient.itemText(index)
            else None
        )


class DoctorDialog(EditDialog):
    def __init__(self, parent):
        super().__init__("Добавить врача", parent)
        self.name = Field("ФИО врача *")
        self.specialty = Field("Специализация *", "Например, терапевт")
        self.room = Field("Кабинет", "Например, 204")
        self.fee = QDoubleSpinBox()
        self.fee.setRange(0, 999999999.99)
        self.fee.setValue(5000)
        self.fee.setSuffix(" ₸")
        for index, widget in enumerate((self.name, self.specialty, self.room)):
            self.fields.addWidget(widget, index, 0)
        self.fields.addWidget(
            form_item("Ориентир цены консультации для сравнения", self.fee), 3, 0
        )
        self.resize(560, 460)
