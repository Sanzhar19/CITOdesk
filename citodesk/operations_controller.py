"""Связывает рабочие формы с сервисами. Долгие операции идут через JobRunner."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QFileDialog,
    QInputDialog,
    QMessageBox,
    QDialog,
    QVBoxLayout,
    QTextBrowser,
)

from citodesk.operations import ACTIONS, OperationsService, require_role
from citodesk.expert import ExpertService
from citodesk.intelligence import LoadModel, rank_slots
from citodesk.reporting import csv_bytes, html_text, export_report
from citodesk.ui.operations import CatalogDialog, ChargeDialog, fill, selected_id


class OperationsController:
    def __init__(self, parent):
        self.parent = parent
        self.window = parent.window
        self.service = OperationsService(parent.auth)
        self.experts = ExpertService(parent.auth)
        self.dialog = None
        w = self.window.workspace
        p = w.operations
        p.refresh.clicked.connect(self.load_operations)
        p.search.returnPressed.connect(self.load_operations)
        p.period.refresh.clicked.connect(self.load_operations)
        p.add.clicked.connect(lambda: self.catalog_dialog())
        p.edit.clicked.connect(lambda: self.catalog_dialog(True))
        p.restock.clicked.connect(self.restock)
        p.charge.clicked.connect(self.charge_dialog)
        p.refund.clicked.connect(self.refund)
        p.details.clicked.connect(self.invoice_details)
        p = w.reports
        p.period.refresh.clicked.connect(self.load_reports)
        p.export.clicked.connect(self.export)
        p.preview.clicked.connect(self.preview)
        p.send.clicked.connect(self.send)
        w.history.period.refresh.clicked.connect(self.load_history)
        w.history.search.returnPressed.connect(self.load_history)
        w.compare.refresh.clicked.connect(self.compare)
        w.compare.book.clicked.connect(self.book_recommended)
        w.expert.calculate.clicked.connect(self.expert_calculate)
        w.expert.history.clicked.connect(self.expert_history)

    def start(self, operation, success, page, form=None):
        page.message.clear()
        self.parent._start(operation, success, page.message.display, form)

    def open(self, dialog):
        self.dialog = dialog
        dialog.finished.connect(lambda: setattr(self, "dialog", None))
        dialog.open()

    def navigate(self, name):
        workspace = self.window.workspace
        workspace.show_page(name)
        {
            "operations": self.load_operations,
            "reports": self.load_reports,
            "history": self.load_history,
            "compare": self.compare,
            "expert": lambda: None,  # данные вводит пользователь
        }[name]()

    def load_operations(self):
        p = self.window.workspace.operations
        start, end = p.period.values()
        search = p.search.text()

        def operation():
            user = require_role(self.parent.auth, "registry", "employee", "pharmacy")
            return (
                self.service.catalog(search, False),
                self.service.report(start, end)["invoices"],
                user,
            )

        self.start(operation, lambda r: p.set_data(*r), p)

    def catalog_dialog(self, edit=False):
        p = self.window.workspace.operations
        item = None
        if edit:
            item = next(
                (r for r in p.records if r["id"] == selected_id(p.catalog)), None
            )
            if not item:
                p.message.display("Выберите позицию каталога.")
                return
        dialog = CatalogDialog(self.window, item)

        def save():
            args = (
                dialog.name.edit.text(),
                dialog.kind.currentData(),
                Decimal(str(dialog.price.value())),
                dialog.stock.value(),
                item["id"] if item else None,
                item["revision"] if item else None,
                dialog.active.isChecked(),
            )
            self.start(
                lambda: self.service.save_catalog(*args),
                lambda _: self.close_refresh(dialog),
                dialog,
                dialog,
            )

        dialog.submitted.connect(save)
        self.open(dialog)

    def close_refresh(self, dialog):
        dialog.accept()
        self.load_operations()

    def restock(self):
        p = self.window.workspace.operations
        identifier = selected_id(p.catalog)
        if identifier is None:
            p.message.display("Выберите товар аптеки.")
            return
        quantity, ok = QInputDialog.getInt(
            self.window,
            "Приход товара",
            "Количество поступивших единиц:",
            1,
            1,
            1000000,
        )
        if ok:
            self.start(
                lambda: self.service.restock(identifier, quantity),
                lambda _: self.load_operations(),
                p,
            )

    def charge_dialog(self):
        p = self.window.workspace.operations

        def load():
            require_role(self.parent.auth, "registry", "employee", "pharmacy")
            appointments = [
                a
                for a in self.parent.clinic.service.list_appointments(
                    status="completed"
                )
                if not self.service.db.invoice_for(a.id)
            ]
            return (
                appointments,
                self.service.catalog(),
                self.parent.clinic.service.list_patients(),
            )

        def loaded(result):
            appointments, catalog, patients = result
            if not appointments:
                p.message.display(
                    "Нет неоплаченных завершённых приёмов. Сначала завершите приём в расписании."
                )
                return
            if not catalog:
                p.message.display("Сначала добавьте услугу или товар в каталог.")
                return
            dialog = ChargeDialog(self.window, appointments, catalog, patients)

            def charge():
                identifier = dialog.appointment.currentData()
                lines = list(dialog.lines)
                insured = dialog.insurance.isChecked()
                appointment = dialog.appointments.get(identifier)
                patient = (
                    dialog.patients.get(appointment.patient_id) if appointment else None
                )
                prices = {key: r["price"] for key, r in dialog.catalog.items()}
                self.start(
                    lambda: self.service.charge(
                        identifier,
                        lines,
                        insured,
                        dialog.request_key,
                        prices,
                        patient.revision if patient else None,
                    ),
                    lambda _: self.close_refresh(dialog),
                    dialog,
                    dialog,
                )

            dialog.submitted.connect(charge)
            self.open(dialog)

        self.start(load, loaded, p)

    def refund(self):
        p = self.window.workspace.operations
        identifier = selected_id(p.invoices)
        if identifier is None:
            p.message.display("Выберите оплаченный чек.")
            return
        reason, ok = QInputDialog.getText(
            self.window,
            "Возврат чека",
            "Причина возврата (восстановятся страховка и товары):",
        )
        if ok:
            self.start(
                lambda: self.service.refund(identifier, reason),
                lambda _: self.load_operations(),
                p,
            )

    def invoice_details(self):
        p = self.window.workspace.operations
        identifier = selected_id(p.invoices)
        if identifier is None:
            p.message.display("Выберите чек.")
            return

        def show(lines):
            text = "\n".join(
                f"{r['name']} — {r['quantity']} × {r['price']} = {r['amount']} ₸"
                for r in lines
            )
            self.text_dialog(f"Чек #{identifier}", text)

        self.start(
            lambda: (
                self.parent.auth.require_user(),
                self.service.db.invoice_details(identifier),
            )[1],
            show,
            p,
        )

    def load_reports(self):
        p = self.window.workspace.reports
        start, end = p.period.values()
        self.start(lambda: self.service.report(start, end), p.set_report, p)

    def load_history(self):
        p = self.window.workspace.history
        start, end = p.period.values()
        query = p.search.text()
        self.start(
            lambda: self.service.history(start, end, query),
            lambda rows: fill(
                p.table,
                [dict(r, action=ACTIONS.get(r["action"], r["action"])) for r in rows],
                ["id", "created_at", "user_name", "action", "details"],
            ),
            p,
        )

    def text_dialog(self, title, content, is_html=False):
        dialog = QDialog(self.window)
        dialog.setWindowTitle(title)
        box = QVBoxLayout(dialog)
        view = QTextBrowser()
        view.setOpenExternalLinks(False)
        if is_html:
            view.setHtml(content)
        else:
            view.setPlainText(content)
        box.addWidget(view)
        dialog.resize(1000, 700)
        self.open(dialog)

    def preview(self):
        p = self.window.workspace.reports
        if p.report:
            self.text_dialog(
                "Просмотр сформированного отчёта", html_text(p.report), True
            )
        else:
            p.message.display("Сначала сформируйте отчёт кнопкой «Обновить».")

    def export(self):
        p = self.window.workspace.reports
        if not p.report:
            p.message.display("Сначала сформируйте отчёт.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self.window,
            "Сохранить отчёт",
            "CITOdesk.csv",
            "CSV (*.csv);;HTML (*.html);;PDF (*.pdf)",
        )
        if not path:
            return
        try:
            require_role(self.parent.auth, "registry", "employee", "pharmacy")
            export_report(p.report, path)
        except (OSError, ValueError) as error:
            p.message.display(
                "Не удалось сохранить файл. Проверьте путь и доступ к папке."
            )
            return
        p.message.display(f"Отчёт сохранён: {path}", True)
        self.start(
            lambda: self.service.log(
                "report_exported", f"Период {p.report['start']} — {p.report['end']}"
            ),
            lambda _: None,
            p,
        )

    def send(self):
        p = self.window.workspace.reports
        if not p.report:
            p.message.display("Сначала сформируйте отчёт.")
            return
        recipient, ok = QInputDialog.getText(
            self.window, "Отправить отчёт", "Электронная почта получателя:"
        )
        if not ok:
            return
        report = p.report

        def operation():
            require_role(self.parent.auth, "registry", "employee", "pharmacy")
            self.parent.verification.mailer.send_text(
                recipient,
                "CITOdesk — отчёт центра",
                f"Отчёт за {report['start']} — {report['end']} во вложении.",
                csv_bytes(report),
                "CITOdesk.csv",
            )
            self.service.log(
                "report_emailed",
                f"Отправлен отчёт за {report['start']} — {report['end']}",
            )

        self.start(
            operation,
            lambda _: p.message.display(
                "Почтовый сервер принял письмо с отчётом.", True
            ),
            p,
        )

    def compare(self):
        p = self.window.workspace.compare
        day = p.day.date().toPython()
        specialty = p.specialty.text().strip().casefold()
        preferred = p.preferred.value()
        weights = [s.value() for s in p.weights]

        def operation():
            require_role(self.parent.auth, "registry", "employee", "callcenter")
            if day < date.today() or day > date.today() + timedelta(days=365):
                from citodesk.errors import ValidationError

                raise ValidationError("Выберите дату в пределах ближайшего года.")
            service = self.parent.clinic.service
            doctors = [
                d for d in service.list_doctors() if specialty in d.specialty.casefold()
            ]
            appointments = service.list_appointments()
            model = LoadModel().fit(appointments)
            evaluation = LoadModel.evaluate(appointments)
            busy = {
                (a.doctor_id, a.starts_at)
                for a in appointments
                if a.status != "cancelled"
            }
            candidates = []
            now = datetime.now()
            for d in doctors:
                for offset in range(7):
                    for slot in service.day_slots(day + timedelta(days=offset)):
                        if slot <= now or (d.id, slot) in busy:
                            continue
                        candidates.append(
                            dict(
                                id=len(candidates),
                                doctor_id=d.id,
                                doctor=d.name,
                                specialty=d.specialty,
                                starts_at=slot,
                                price=d.consultation_fee,
                                wait_hours=(slot - now).total_seconds() / 3600,
                                convenience=max(
                                    0,
                                    1
                                    - abs(slot.hour + slot.minute / 60 - preferred) / 8,
                                ),
                                load=100 * model.predict(slot),
                            )
                        )
            result = rank_slots(candidates, weights)[:40]
            self.service.log(
                "slots_compared",
                f"Вариантов {len(candidates)}; веса {weights}; записей обучения {model.samples}; лучшие: "
                + "; ".join(
                    f"врач #{r['doctor_id']}, {r['starts_at']:%d.%m %H:%M}, оценка {r['score']:.4f}"
                    for r in result[:3]
                ),
            )
            return result, model.samples, evaluation

        def loaded(result):
            candidates, samples, evaluation = result
            p.results = candidates
            fill(
                p.table,
                [
                    dict(
                        r,
                        wait_hours=round(r["wait_hours"], 1),
                        convenience=round(r["convenience"], 2),
                        load=round(r["load"], 1),
                        score=round(r["score"], 4),
                    )
                    for r in candidates
                ],
                [
                    "doctor",
                    "specialty",
                    "starts_at",
                    "price",
                    "wait_hours",
                    "convenience",
                    "load",
                    "score",
                ],
            )
            quality = (
                f"Brier на отложенных слотах: {evaluation['brier']:.4f}, постоянный прогноз: {evaluation['baseline']:.4f}. Меньше — лучше."
                if evaluation["available"]
                else evaluation["reason"]
            )
            from PySide6.QtCore import Qt

            p.table.sortItems(7, Qt.SortOrder.DescendingOrder)
            p.explanation.setText(
                f"Показано {len(candidates)} лучших вариантов. Оценка = ожидание × вес + цена × вес + удобство × вес после нормализации.\nЛокальная модель: {samples} прошлых записей; загрузка — вероятность занятого слота, а не гарантия. {quality}"
            )

        self.start(operation, loaded, p)

    def expert_calculate(self):
        p = self.window.workspace.expert
        experts, scores, weights = p.values()
        self.start(
            lambda: self.experts.calculate(experts, scores, weights), p.show_result, p
        )

    def expert_history(self):
        p = self.window.workspace.expert

        def show(sessions):
            text = "\n\n".join(
                f"Оценка #{r['id']} · {r['created_at']:%d.%m.%Y %H:%M} · {r['user_name']}\n"
                f"Лидер: {r['alternative']} — {r['total']:.2f}\n"
                f"{r['recommendation']}\n{r['explanation']}"
                for r in sessions
            )
            self.text_dialog("История экспертных оценок", text or "Оценок пока нет.")

        self.start(self.experts.history, show, p)

    def book_recommended(self):
        p = self.window.workspace.compare
        identifier = selected_id(p.table)
        choice = next((r for r in p.results if r["id"] == identifier), None)
        if not choice:
            p.message.display("Выберите вариант в таблице.")
            return
        self.parent.clinic.recommended = choice
        self.parent.clinic.open_appointment()
