from PySide6.QtCore import QObject
from PySide6.QtWidgets import QMessageBox

from citodesk.jobs import JobRunner
from citodesk.services import AuthService, ProfileService, StaffService
from citodesk.errors import EmailNotVerifiedError
from citodesk.verification import (
    RegistrationService,
    VerificationService,
    VerificationTicket,
)
from citodesk.mail import MailSender
from citodesk.ai import AIClient
from citodesk.ui.window import MainWindow
from citodesk.clinic_controller import ClinicController
from citodesk.operations_controller import OperationsController
from citodesk.passwords import PasswordService
from citodesk.ui.passwords import PasswordDialog
from datetime import date


class Controller(QObject):
    def __init__(
        self, window: MainWindow, auth: AuthService, mailer=None, ai_client=None
    ):
        super().__init__(window)
        self.window = window
        self.auth = auth
        self.profiles = ProfileService(auth)
        self.staff = StaffService(auth)
        self.verification = VerificationService(auth.database, mailer or MailSender())
        self.registration = RegistrationService(auth.database, self.verification)
        self.ai = ai_client or AIClient()
        self.ticket = None
        self.jobs = JobRunner(self)
        self.clinic = ClinicController(self)
        self.operations = OperationsController(self)
        self.passwords = PasswordService(auth, self.verification.mailer)
        window.auth.login.forgot.clicked.connect(lambda: self.password_dialog(True))
        window.workspace.profile.change_password.clicked.connect(
            lambda: self.password_dialog(False)
        )
        window.workspace.admin.assign.clicked.connect(self.assign_role)
        window.auth.login.submitted.connect(self.login)
        window.auth.registration.submitted.connect(self.register)
        window.auth.verification.submitted.connect(self.confirm_email)
        window.auth.verification.resend_requested.connect(self.resend_code)
        window.workspace.assistant.submitted.connect(self.ask_ai)
        window.workspace.admin.form.submitted.connect(self.create_employee)
        window.workspace.admin.refresh_requested.connect(lambda: self.navigate("admin"))
        window.workspace.profile.submitted.connect(self.update_profile)
        window.workspace.logout_requested.connect(self.logout)
        window.workspace.page_requested.connect(self.navigate)

    def _start(self, operation, success, failure, form=None):
        if self.window.operation_in_progress:
            return
        self.window.operation_in_progress = True
        if form:
            form.set_busy(True)
        else:
            self.window.workspace.setEnabled(False)

        def finished():
            self.window.operation_in_progress = False
            if form:
                form.set_busy(False)
            else:
                self.window.workspace.setEnabled(True)

        self.jobs.submit(operation, success, failure, finished)

    def create_employee(self, name, email, password, confirmation):
        form = self.window.workspace.admin.form
        form.message.clear()

        def created(user):
            form.clear()
            form.message.display(
                f"Сотрудник {user.name} создан. Передайте ему данные для входа. При первом входе на {user.email} придёт код подтверждения.",
                success=True,
            )
            # Успех создания не зависит от повторной загрузки списка.
            self._start(
                self.staff.list_users,
                self.window.workspace.admin.set_users,
                self.window.workspace.admin.message.display,
            )

        self._start(
            lambda: self.staff.create_employee(name, email, password, confirmation),
            created,
            form.message.display,
        )

    def _show_ticket(self, ticket):
        self.ticket = ticket
        self.window.auth.show_verification(ticket.email)

    def register(self, name, email, password, confirmation):
        form = self.window.auth.registration
        form.message.clear()
        self._start(
            lambda: self.registration.register(name, email, password, confirmation),
            self._show_ticket,
            form.message.display,
            form,
        )

    def confirm_email(self, code):
        if self.ticket is None:
            return
        form = self.window.auth.verification
        form.message.clear()

        def confirmed(user):
            self.ticket = None
            self.window.auth.show_login()
            self.window.auth.login.email.edit.setText(user.email)
            self.window.auth.login.message.display(
                "Почта подтверждена. Войдите с вашим паролем.", success=True
            )

        self._start(
            lambda: self.verification.confirm(self.ticket, code),
            confirmed,
            form.message.display,
            form,
        )

    def resend_code(self):
        if self.ticket is None:
            return
        form = self.window.auth.verification
        self._start(
            lambda: self.verification.resend(self.ticket),
            self._show_ticket,
            form.message.display,
            form,
        )

    def ask_ai(self, question):
        page = self.window.workspace.assistant
        page.message.clear()

        def operation():
            self.auth.require_user()
            return self.ai.answer(question)

        self._start(operation, page.answer.setMarkdown, page.message.display)

    def login(self, email, password):
        form = self.window.auth.login
        form.message.clear()

        def entered(user):
            if isinstance(user, VerificationTicket):
                self._show_ticket(user)
                return
            form.password.reset_secret()
            self.window.workspace.set_user(user)
            self.window.workspace.show_page("summary")
            self.window.root.setCurrentWidget(self.window.workspace)
            self.window.statusBar().showMessage("Вход выполнен")
            self.refresh_summary()

        def failure(message):
            form.password.reset_secret()
            form.message.display(message)
            form.password.edit.setFocus()

        def operation():
            try:
                return self.auth.login(email, password)
            except EmailNotVerifiedError as error:
                return self.verification.issue(error.user)

        self._start(operation, entered, failure, form)

    def _confirm_discard(self):
        profile = self.window.workspace.profile
        if not profile.editing:
            return True
        answer = QMessageBox.question(
            self.window,
            "Несохранённые изменения",
            "Выйти из редактирования без сохранения изменений?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            profile.cancel_edit()
            return True
        return False

    def navigate(self, page):
        if not self.auth.authenticated or self.window.operation_in_progress:
            return
        if page not in {
            "summary",
            "profile",
            "admin",
            "assistant",
            "patients",
            "appointments",
            "operations",
            "reports",
            "history",
            "compare",
            "expert",
        }:
            return
        if page != "profile" and not self._confirm_discard():
            self.window.workspace.profile_nav.setChecked(True)
            return

        if page == "admin":

            def loaded_admin(result):
                user, users, doctors = result
                self.window.workspace.set_user(user)
                self.window.workspace.admin.message.clear()
                self.window.workspace.admin.set_users(users)
                self.window.workspace.admin.set_doctors(doctors)
                self.window.workspace.show_page("admin")

            def denied(message):
                self.window.workspace.admin.clear()
                self.window.workspace.show_page("profile")
                self.window.workspace.profile.message.display(message)

            self._start(
                lambda: (
                    self.auth.require_admin(),
                    self.staff.list_users(),
                    self.clinic.service.list_doctors(),
                ),
                loaded_admin,
                denied,
            )
            return

        self.window.workspace.admin.clear()
        if page in ("operations", "reports", "history", "compare", "expert"):
            self.operations.navigate(page)
            return
        if page == "summary":
            self.window.workspace.show_page(page)
            self.refresh_summary()
            return

        if page in ("patients", "appointments"):
            # Показываем страницу сразу: ошибки загрузки видны на ней.
            self.window.workspace.show_page(page)
            if page == "patients":
                self.clinic.refresh_patients(show=True)
            else:
                self.clinic.refresh_appointments(show=True)
            return

        def loaded(user):
            self.window.workspace.set_user(user)
            self.window.workspace.show_page(page)
            self.window.workspace.profile.message.clear()

        def failure(message):
            self.window.workspace.profile.message.display(message)
            self.window.workspace.show_page("profile")

        self._start(self.profiles.get_profile, loaded, failure)

    def refresh_summary(self):
        page = self.window.workspace.dashboard

        def loaded(appointments):
            page.daily_summary.setText(
                f"Сегодня: записей {len(appointments)} · завершено {sum(a.status == 'completed' for a in appointments)} · отменено {sum(a.status == 'cancelled' for a in appointments)}"
            )

        self._start(
            lambda: self.clinic.service.list_appointments(date.today()),
            loaded,
            lambda error: page.daily_summary.setText(error),
        )

    def assign_role(self):
        from citodesk.ui.operations import selected_id

        p = self.window.workspace.admin
        identifier = selected_id(p.table)
        if identifier is None:
            p.message.display("Выберите сотрудника в таблице.")
            return
        role = p.roles.currentData()
        doctor = p.doctors.currentData()
        self._start(
            lambda: self.operations.service.assign_role(identifier, role, doctor),
            lambda _: self.navigate("admin"),
            p.message.display,
        )

    def password_dialog(self, recovery):
        dialog = PasswordDialog(self.window, recovery)
        if recovery:

            def request():
                email = dialog.email.edit.text()

                def issued(token):
                    dialog.token = token
                    dialog.message.display(
                        "Если адрес зарегистрирован и подтверждён, на него отправлен код. Повторный запрос — через 60 секунд.",
                        True,
                    )

                self._start(
                    lambda: self.passwords.request(email),
                    issued,
                    dialog.message.display,
                    dialog,
                )

            dialog.request.clicked.connect(request)

        def submit():
            old = dialog.old.edit.text()
            password = dialog.password.edit.text()
            confirmation = dialog.confirmation.edit.text()

            def saved(_):
                dialog.accept()
                if not recovery:
                    self.logout()
                self.window.auth.show_login()
                self.window.auth.login.message.display(
                    "Пароль изменён. Войдите с новым паролем.", True
                )

            operation = (
                (
                    lambda: self.passwords.confirm(
                        dialog.token, old, password, confirmation
                    )
                )
                if recovery
                else (lambda: self.passwords.change(old, password, confirmation))
            )
            self._start(operation, saved, dialog.message.display, dialog)

        dialog.submitted.connect(submit)
        self.operations.open(dialog)

    def update_profile(self, name, email, phone, position, department):
        page = self.window.workspace.profile
        page.message.clear()

        def saved(user):
            self.window.workspace.set_user(user)
            page.message.display("Изменения профиля сохранены.", success=True)
            self.window.statusBar().showMessage("Профиль обновлён", 5000)

        self._start(
            lambda: self.profiles.update_profile(
                name, email, phone, position, department
            ),
            saved,
            page.message.display,
        )

    def logout(self):
        if self.window.operation_in_progress or not self._confirm_discard():
            return
        self.auth.logout()
        self.ticket = None
        self.window.workspace.clear()
        self.window.auth.login.email.edit.clear()
        self.window.auth.show_login()
        self.window.root.setCurrentWidget(self.window.auth)
        self.window.auth.login.message.display("Вы вышли из аккаунта.", success=True)
        self.window.statusBar().showMessage("Сеанс завершён")
