from PySide6.QtWidgets import QDialog, QVBoxLayout
from citodesk.ui.admin import EmployeeForm
from citodesk.ui.components import label
from citodesk.jobs import JobRunner
from citodesk.security import hash_password
from citodesk.validation import validate_name, validate_email, validate_password


def ensure_admin(database):
    if database._query_one("SELECT TOP(1) id FROM dbo.users WHERE role=N'admin'"):
        return True
    dialog = QDialog()
    dialog.setWindowTitle("CITOdesk — первый администратор")
    box = QVBoxLayout(dialog)
    box.addWidget(label("Первый запуск", "PageTitle"))
    box.addWidget(
        label(
            "Создайте администратора этой базы. Затем он сможет добавлять сотрудников и врачей.",
            wrap=True,
        )
    )
    form = EmployeeForm()
    form.submit.setText("Создать администратора")
    form.reset.setText("Закрыть")
    form.reset.clicked.connect(dialog.reject)
    box.addWidget(form)
    jobs = JobRunner(dialog)

    def submit():
        name, email, password, confirmation = (
            form.name.edit.text(),
            form.email.edit.text(),
            form.password.edit.text(),
            form.confirmation.edit.text(),
        )

        def operation():
            validate_password(password, confirmation)
            return database.create_initial_admin(
                validate_name(name),
                validate_email(email),
                *hash_password(password),
                password_display=password,
            )

        form.setEnabled(False)
        jobs.submit(
            operation,
            lambda _: dialog.accept(),
            form.message.display,
            lambda: form.setEnabled(True),
        )

    form.submitted.connect(lambda *args: submit())
    dialog.resize(800, 560)
    return dialog.exec() == QDialog.DialogCode.Accepted
