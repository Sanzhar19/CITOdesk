from PySide6.QtCore import QObject, QDate
from PySide6.QtWidgets import QMessageBox
from decimal import Decimal

from citodesk.clinic import ClinicService
from citodesk.ui.clinic import PatientDialog, AppointmentDialog, DoctorDialog


class ClinicController(QObject):
    def __init__(self, controller):
        super().__init__(controller)
        self.controller = controller
        self.window = controller.window
        self.service = ClinicService(controller.auth)
        self.dialog = None
        self.recommended = None
        patients = self.window.workspace.patients
        patients.refresh_requested.connect(self.refresh_patients)
        patients.add_requested.connect(lambda: self.open_patient())
        patients.edit_requested.connect(lambda: self.open_patient(patients.selected()))
        patients.view_requested.connect(
            lambda: self.open_patient(patients.selected(), True)
        )
        patients.delete_requested.connect(self.delete_patient)
        patients.book_requested.connect(
            lambda: (
                self.open_appointment(patient_id=patients.selected().id)
                if patients.selected()
                else None
            )
        )
        page = self.window.workspace.appointments
        page.refresh_requested.connect(self.refresh_appointments)
        page.add_requested.connect(lambda: self.open_appointment())
        page.edit_requested.connect(
            lambda: self.open_appointment(page.selected()) if page.selected() else None
        )
        page.cancel_requested.connect(lambda: self.change_status("cancelled"))
        page.complete_requested.connect(lambda: self.change_status("completed"))
        page.doctor_requested.connect(self.open_doctor)

    def start(self, operation, success, message, form=None):
        message.clear()
        self.controller._start(operation, success, message.display, form)

    def open_dialog(self, dialog):
        self.dialog = dialog
        dialog.finished.connect(lambda: setattr(self, "dialog", None))
        dialog.open()

    def refresh_patients(self, show=False):
        page = self.window.workspace.patients
        query, insurer = page.search.text(), page.insurer.currentData() or ""

        def loaded(result):
            patients, all_patients = result
            page.set_patients(patients, [p.insurer for p in all_patients if p.insurer])
            if show:
                self.window.workspace.show_page("patients")

        self.start(
            lambda: (
                self.service.list_patients(query, insurer),
                self.service.list_patients(),
            ),
            loaded,
            page.message,
        )

    def open_patient(self, patient=None, readonly=False):
        if self.window.operation_in_progress or not self.controller.auth.authenticated:
            return
        dialog = PatientDialog(self.window, patient, readonly)
        if not readonly:

            def save():
                values = dialog.values()

                def saved(record):
                    dialog.accept()
                    self.refresh_patients()
                    self.window.statusBar().showMessage(
                        f"Пациент сохранён. Карта {record.card_number}", 7000
                    )

                self.start(
                    lambda: self.service.save_patient(
                        values,
                        patient.id if patient else None,
                        patient.revision if patient else None,
                    ),
                    saved,
                    dialog.message,
                    dialog,
                )

            dialog.submitted.connect(save)
        self.open_dialog(dialog)

    def delete_patient(self):
        page = self.window.workspace.patients
        patient = page.selected()
        if patient is None:
            return
        answer = QMessageBox.question(
            self.window,
            "Удаление пациента",
            f"Удалить карточку пациента «{patient.name}»?\nКарточка с историей приёмов не будет удалена.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.start(
            lambda: self.service.delete_patient(patient.id, patient.revision),
            lambda _: self.refresh_patients(),
            page.message,
        )

    def refresh_appointments(self, show=False):
        page = self.window.workspace.appointments
        day = None if page.all_dates.isChecked() else page.day.date().toPython()
        doctor, status = page.doctor.currentData(), page.status.currentData() or ""

        def loaded(result):
            records, doctors, user = result
            page.set_appointments(records, doctors, user.is_admin)
            if not doctors:
                page.message.display(
                    "Список врачей пока пуст. Администратор может добавить врача кнопкой «+ Врач»."
                )
            if show:
                self.window.workspace.show_page("appointments")

        self.start(
            lambda: (
                self.service.list_appointments(day, doctor, status),
                self.service.list_doctors(),
                self.controller.auth.require_user(),
            ),
            loaded,
            page.message,
        )

    def open_appointment(self, appointment=None, patient_id=None):
        page = self.window.workspace.appointments

        def loaded(result):
            patients, doctors, user = result
            if not patients:
                self.window.workspace.show_page("patients")
                self.window.workspace.patients.message.display(
                    "Сначала добавьте пациента, затем создайте запись на приём."
                )
                return
            if not doctors:
                self.window.workspace.show_page("appointments")
                page.message.display(
                    "Сначала администратору нужно добавить врача кнопкой «+ Врач»."
                )
                page.new_doctor.setVisible(user.is_admin)
                return
            dialog = AppointmentDialog(
                self.window, patients, doctors, appointment, patient_id
            )
            dialog.refresh_slots_requested.connect(self.refresh_slots)
            dialog.submitted.connect(self.save_appointment)
            self.open_dialog(dialog)
            if self.recommended:
                selected = self.recommended
                self.recommended = None
                dialog.doctor.blockSignals(True)
                dialog.doctor.setCurrentIndex(
                    dialog.doctor.findData(selected["doctor_id"])
                )
                dialog.doctor.blockSignals(False)
                dialog.day.blockSignals(True)
                dialog.day.setDate(QDate(selected["starts_at"].date()))
                dialog.day.blockSignals(False)
                dialog.recommended_slot = selected["starts_at"]
            self.refresh_slots()

        self.start(
            lambda: (
                self.service.list_patients(),
                self.service.list_doctors(),
                self.controller.auth.require_user(),
            ),
            loaded,
            page.message,
        )

    def refresh_slots(self):
        dialog = self.dialog
        if not isinstance(dialog, AppointmentDialog):
            return
        doctor_id, day = dialog.doctor.currentData(), dialog.day.date().toPython()
        if doctor_id is None:
            dialog.set_slots([])
            return
        exclude = dialog.appointment.id if dialog.appointment else None
        self.start(
            lambda: self.service.available_slots(doctor_id, day, exclude),
            dialog.set_slots,
            dialog.message,
            dialog,
        )

    def save_appointment(self):
        dialog = self.dialog
        if not isinstance(dialog, AppointmentDialog):
            return
        record = dialog.appointment
        patient_id, doctor_id = dialog.patient_id(), dialog.doctor.currentData()
        starts_at, reason = dialog.slot.currentData(), dialog.reason.toPlainText()

        def saved(appointment):
            dialog.accept()
            page = self.window.workspace.appointments
            page.day.blockSignals(True)
            page.day.setDate(QDate(appointment.starts_at.date()))
            page.day.blockSignals(False)
            page.status.setCurrentIndex(0)
            page.doctor.setCurrentIndex(0)
            self.refresh_appointments(show=True)
            self.window.statusBar().showMessage("Запись на приём сохранена", 6000)

        self.start(
            lambda: self.service.save_appointment(
                patient_id,
                doctor_id,
                starts_at,
                reason,
                record.id if record else None,
                record.revision if record else None,
            ),
            saved,
            dialog.message,
            dialog,
        )

    def change_status(self, status):
        page = self.window.workspace.appointments
        record = page.selected()
        if record is None:
            return
        title = "Отменить запись" if status == "cancelled" else "Завершить приём"
        if (
            QMessageBox.question(
                self.window,
                title,
                f"{title} для пациента «{record.patient_name}»?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.start(
            lambda: self.service.change_appointment_status(
                record.id, record.revision, status
            ),
            lambda _: self.refresh_appointments(),
            page.message,
        )

    def open_doctor(self):
        page = self.window.workspace.appointments

        def allowed(_):
            dialog = DoctorDialog(self.window)

            def save():
                values = (
                    dialog.name.edit.text(),
                    dialog.specialty.edit.text(),
                    dialog.room.edit.text(),
                    Decimal(str(dialog.fee.value())),
                )

                def saved(_):
                    dialog.accept()
                    self.refresh_appointments()

                self.start(
                    lambda: self.service.create_doctor(*values),
                    saved,
                    dialog.message,
                    dialog,
                )

            dialog.submitted.connect(save)
            self.open_dialog(dialog)

        self.start(self.controller.auth.require_admin, allowed, page.message)
