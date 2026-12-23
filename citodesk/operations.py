"""Правила работы центра. Не содержит кода виджетов и SQL."""

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import UUID

from citodesk.errors import PermissionDeniedError, ValidationError
from citodesk.validation import validate_optional_text

ROLES = {
    "admin": "Администратор",
    "registry": "Регистратура",
    "callcenter": "Колл-центр",
    "doctor": "Врач",
    "pharmacy": "Аптека",
    "employee": "Сотрудник (регистратура)",
}


# В базе хранятся короткие коды, пользователю показываются русские названия.
INVOICE_STATUSES = {"posted": "Оплачен", "refunded": "Возвращён"}
ACTIONS = {
    "patient_saved": "Карточка сохранена",
    "patient_deleted": "Карточка удалена",
    "doctor_created": "Добавлен врач",
    "appointment_saved": "Запись на приём",
    "appointment_status": "Статус приёма",
    "catalog_saved": "Каталог изменён",
    "stock_received": "Приход товара",
    "invoice_posted": "Чек оплачен",
    "invoice_refunded": "Возврат чека",
    "slots_compared": "Сравнение вариантов",
    "expert_evaluation": "Экспертная оценка",
    "report_exported": "Отчёт сохранён",
    "report_emailed": "Отчёт отправлен",
    "role_changed": "Роль изменена",
    "password_changed": "Пароль изменён",
    "password_reset": "Пароль восстановлен",
}


def require_role(auth, *roles):
    user = auth.require_user()
    if user.role != "admin" and user.role not in roles:
        raise PermissionDeniedError("Эта операция недоступна для вашей роли.")
    return user


def money(value):
    try:
        amount = Decimal(str(value).replace(",", "."))
        if (
            not amount.is_finite()
            or amount < 0
            or amount > Decimal("999999999.99")
            or amount != amount.quantize(Decimal(".01"))
        ):
            raise ValueError
        return amount
    except (InvalidOperation, ValueError):
        raise ValidationError(
            "Укажите сумму от 0 до 999 999 999,99 с двумя знаками после запятой."
        ) from None


def period(start, end):
    if (
        type(start) is not date
        or type(end) is not date
        or end < start
        or (end - start).days > 366
    ):
        raise ValidationError(
            "Выберите период не более 367 дней, начало не позже конца."
        )


class OperationsService:
    def __init__(self, auth):
        self.auth = auth
        self.db = auth.database

    def catalog(self, search="", active_only=True):
        self.auth.require_user()
        return self.db.list_catalog(search.strip()[:120], active_only)

    def save_catalog(
        self, name, kind, price, stock=0, item_id=None, revision=None, active=True
    ):
        with self.auth._lock:
            user = require_role(self.auth, "pharmacy")
            name = validate_optional_text(name, "Название")
            if not name or kind not in ("service", "medicine"):
                raise ValidationError("Укажите название и тип позиции.")
            if type(stock) is not int or not 0 <= stock <= 1000000:
                raise ValidationError("Остаток склада: от 0 до 1 000 000.")
            return self.db.save_catalog(
                dict(
                    name=name,
                    kind=kind,
                    price=money(price),
                    stock=stock if kind == "medicine" else 0,
                    active=bool(active),
                ),
                user.id,
                item_id,
                revision,
            )

    def restock(self, item_id, quantity):
        with self.auth._lock:
            user = require_role(self.auth, "pharmacy")
            if type(quantity) is not int or not 1 <= quantity <= 1000000:
                raise ValidationError("Количество прихода: от 1 до 1 000 000.")
            self.db.restock(item_id, quantity, user.id)

    def charge(
        self,
        appointment_id,
        lines,
        use_insurance,
        request_key,
        expected_prices=None,
        patient_revision=None,
    ):
        with self.auth._lock:
            user = require_role(self.auth, "registry", "employee", "pharmacy")
            if not lines or len(lines) > 100:
                raise ValidationError("Добавьте от 1 до 100 позиций в чек.")
            selections = {}
            for item_id, quantity in lines:
                if (
                    type(item_id) is not int
                    or type(quantity) is not int
                    or not 1 <= quantity <= 999
                ):
                    raise ValidationError("Количество каждой позиции: от 1 до 999.")
                selections[item_id] = selections.get(item_id, 0) + quantity
                if selections[item_id] > 999:
                    raise ValidationError(
                        "Суммарное количество одной позиции не больше 999."
                    )
            try:
                UUID(request_key)
            except (ValueError, TypeError, AttributeError):
                raise ValidationError(
                    "Недействительный идентификатор операции."
                ) from None
            return self.db.post_invoice(
                appointment_id,
                selections,
                bool(use_insurance),
                user.id,
                request_key,
                expected_prices,
                patient_revision,
            )

    def refund(self, invoice_id, reason):
        with self.auth._lock:
            user = self.auth.require_admin()
            reason = reason.strip()
            if not 5 <= len(reason) <= 1000:
                raise ValidationError("Укажите причину возврата от 5 до 1000 символов.")
            self.db.refund_invoice(invoice_id, reason, user.id)

    def report(self, start, end):
        with self.auth._lock:
            user = require_role(self.auth, "registry", "employee", "pharmacy")
            period(start, end)
            invoices = self.db.list_invoices(start, end)
            appointments = self.db.list_appointments()
            appointments = [
                a for a in appointments if start <= a.starts_at.date() <= end
            ]
            posted = [r for r in invoices if r["status"] == "posted"]
            daily = {
                start + timedelta(days=i): Decimal("0")
                for i in range((end - start).days + 1)
            }
            for row in posted:
                daily[row["created_at"].date()] += row["total"]
            return dict(
                start=start,
                end=end,
                invoices=invoices,
                appointments=appointments,
                total=sum((r["total"] for r in posted), Decimal("0")),
                insurance=sum((r["insurance"] for r in posted), Decimal("0")),
                cash=sum((r["cash"] for r in posted), Decimal("0")),
                completed=sum(a.status == "completed" for a in appointments),
                cancelled=sum(a.status == "cancelled" for a in appointments),
                daily=daily,
                author=user.name,
            )

    def history(self, start, end, search=""):
        user = self.auth.require_user()
        period(start, end)
        return self.db.history(
            None if user.is_admin else user.id, start, end, search.strip()[:120]
        )

    def assign_role(self, user_id, role, doctor_id=None):
        with self.auth._lock:
            actor = self.auth.require_admin()
            if role not in ("registry", "employee", "callcenter", "doctor", "pharmacy"):
                raise ValidationError("Выберите роль сотрудника.")
            self.db.set_staff_role(user_id, role, doctor_id, actor.id)

    def log(self, action, details):
        user = self.auth.require_user()
        self.db.audit(user.id, action, details)
