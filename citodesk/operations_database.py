"""Транзакции услуг, склада и страхового баланса. Все суммы — Decimal."""

from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from citodesk.errors import ValidationError
from citodesk.clinic_database import rows


class OperationsRepository:
    def audit(self, user_id, action, details):
        self._query_one(
            "INSERT INTO dbo.audit_log(user_id,action,details) OUTPUT INSERTED.id VALUES(?,?,?)",
            (user_id, action, str(details)[:2000]),
        )

    @staticmethod
    def audit_in(cursor, user_id, action, details):
        cursor.execute(
            "INSERT INTO dbo.audit_log(user_id,action,details) VALUES(?,?,?)",
            user_id,
            action,
            str(details)[:2000],
        )

    def list_catalog(self, search="", active_only=True):
        return self._query_all(
            "SELECT * FROM dbo.catalog WHERE (?=N'' OR CHARINDEX(?,name)>0) AND (?=0 OR active=1) ORDER BY kind,name,id",
            (search, search, int(active_only)),
        )

    def save_catalog(self, values, actor, item_id=None, revision=None):
        with self.connection() as c:
            q = c.cursor()
            try:
                if item_id is None:
                    q.execute(
                        "INSERT INTO dbo.catalog(name,kind,price,stock,active) OUTPUT INSERTED.id VALUES(?,?,?,?,?)",
                        values["name"],
                        values["kind"],
                        values["price"],
                        values["stock"],
                        values["active"],
                    )
                else:
                    q.execute(
                        "UPDATE dbo.catalog SET name=?,price=?,active=?,revision=revision+1 OUTPUT INSERTED.id WHERE id=? AND revision=?",
                        values["name"],
                        values["price"],
                        values["active"],
                        item_id,
                        revision,
                    )
                row = q.fetchone()
                if not row:
                    raise ValidationError("Позиция уже изменена. Обновите каталог.")
                identifier = row[0]
                self.audit_in(q, actor, "catalog_saved", f"Позиция #{identifier}")
                return identifier
            finally:
                q.close()

    def restock(self, item_id, quantity, actor):
        with self.connection() as c:
            q = c.cursor()
            try:
                q.execute(
                    "UPDATE dbo.catalog SET stock=stock+?,revision=revision+1 OUTPUT INSERTED.stock WHERE id=? AND kind=N'medicine' AND active=1 AND stock<=1000000-?",
                    quantity,
                    item_id,
                    quantity,
                )
                row = q.fetchone()
                if not row:
                    raise ValidationError(
                        "Товар не найден, отключён или превышен предел склада."
                    )
                self.audit_in(
                    q,
                    actor,
                    "stock_received",
                    f"Позиция #{item_id}, приход {quantity}, остаток {row[0]}",
                )
            finally:
                q.close()

    def invoice_for(self, appointment_id):
        return self._query_one(
            "SELECT * FROM dbo.invoices WHERE appointment_id=? AND status=N'posted'",
            (appointment_id,),
        )

    def post_invoice(
        self,
        appointment_id,
        selections,
        use_insurance,
        actor,
        request_key,
        expected_prices=None,
        patient_revision=None,
    ):
        """Одна транзакция: проверка приёма → остатки → чек → журнал."""
        UUID(request_key)
        with self.connection() as c:
            q = c.cursor()
            try:
                self._schedule_lock(q)
                q.execute(
                    "SELECT id,appointment_id,created_by FROM dbo.invoices WHERE request_key=?",
                    request_key,
                )
                duplicate = q.fetchone()
                if duplicate:
                    if duplicate[1] != appointment_id or duplicate[2] != actor:
                        raise ValidationError(
                            "Идентификатор операции уже использован для другого чека."
                        )
                    return duplicate[0]  # тот же запрос не списывает второй раз
                q.execute(
                    "SELECT patient_id,status FROM dbo.appointments WITH(UPDLOCK,HOLDLOCK) WHERE id=?",
                    appointment_id,
                )
                appointment = q.fetchone()
                if not appointment or appointment[1] != "completed":
                    raise ValidationError(
                        "Сначала завершите приём. Отменённый или будущий приём оплачивать нельзя."
                    )
                patient_id = appointment[0]
                q.execute(
                    "SELECT id FROM dbo.invoices WHERE appointment_id=? AND status=N'posted'",
                    appointment_id,
                )
                if q.fetchone():
                    raise ValidationError("Этот приём уже оплачен. Откройте его чек.")
                q.execute(
                    "SELECT balance,revision FROM dbo.patients WITH(UPDLOCK,HOLDLOCK) WHERE id=?",
                    patient_id,
                )
                patient = q.fetchone()
                balance = patient[0]
                if patient_revision is not None and patient_revision != patient[1]:
                    raise ValidationError(
                        "Баланс пациента изменился. Закройте чек и обновите данные перед оплатой."
                    )
                lines = []
                for item_id, quantity in sorted(selections.items()):
                    q.execute(
                        "SELECT id,name,kind,price,stock,active FROM dbo.catalog WITH(UPDLOCK,HOLDLOCK) WHERE id=?",
                        item_id,
                    )
                    item = q.fetchone()
                    if not item or not item[5]:
                        raise ValidationError(
                            "Позиция каталога удалена или отключена. Обновите список."
                        )
                    if (
                        expected_prices is not None
                        and expected_prices.get(item_id) != item[3]
                    ):
                        raise ValidationError(
                            "Цена изменилась. Закройте чек и обновите каталог."
                        )
                    if item[2] == "medicine" and item[4] < quantity:
                        raise ValidationError(
                            f"Недостаточно товара «{item[1]}». Остаток: {item[4]}."
                        )
                    lines.append(
                        (
                            item[0],
                            item[1],
                            item[2],
                            quantity,
                            item[3],
                            item[3] * quantity,
                        )
                    )
                total = sum((x[5] for x in lines), Decimal("0"))
                if total > Decimal("999999999.99"):
                    raise ValidationError("Сумма чека слишком велика.")
                insurance = min(balance, total) if use_insurance else Decimal("0")
                cash = total - insurance
                q.execute(
                    "INSERT INTO dbo.invoices(request_key,appointment_id,patient_id,total,insurance,cash,created_by) OUTPUT INSERTED.id VALUES(?,?,?,?,?,?,?)",
                    request_key,
                    appointment_id,
                    patient_id,
                    total,
                    insurance,
                    cash,
                    actor,
                )
                identifier = q.fetchone()[0]
                for line in lines:
                    q.execute(
                        "INSERT INTO dbo.invoice_lines(invoice_id,catalog_id,name,kind,quantity,price,amount) VALUES(?,?,?,?,?,?,?)",
                        identifier,
                        *line,
                    )
                    if line[2] == "medicine":
                        q.execute(
                            "UPDATE dbo.catalog SET stock=stock-?,revision=revision+1 WHERE id=?",
                            line[3],
                            line[0],
                        )
                q.execute(
                    "UPDATE dbo.patients SET balance=balance-?,revision=revision+1 WHERE id=?",
                    insurance,
                    patient_id,
                )
                self.audit_in(
                    q,
                    actor,
                    "invoice_posted",
                    f"Чек #{identifier}; приём #{appointment_id}; сумма {total}; страховая {insurance}; наличные {cash}",
                )
                return identifier
            finally:
                q.close()

    def refund_invoice(self, invoice_id, reason, actor):
        with self.connection() as c:
            q = c.cursor()
            try:
                self._schedule_lock(q)
                q.execute(
                    "SELECT patient_id,insurance FROM dbo.invoices WITH(UPDLOCK,HOLDLOCK) WHERE id=? AND status=N'posted'",
                    invoice_id,
                )
                invoice = q.fetchone()
                if not invoice:
                    raise ValidationError("Чек уже возвращён или не найден.")
                q.execute(
                    "UPDATE dbo.patients SET balance=balance+?,revision=revision+1 OUTPUT INSERTED.id WHERE id=? AND balance+?<=insurance_limit",
                    invoice[1],
                    invoice[0],
                    invoice[1],
                )
                if not q.fetchone():
                    raise ValidationError(
                        "Страховой лимит изменён. Восстановите исходный лимит до возврата."
                    )
                q.execute(
                    "SELECT catalog_id,quantity FROM dbo.invoice_lines WHERE invoice_id=? AND kind=N'medicine'",
                    invoice_id,
                )
                stock = list(q.fetchall())
                for item_id, quantity in stock:
                    q.execute(
                        "UPDATE dbo.catalog SET stock=stock+?,revision=revision+1 WHERE id=?",
                        quantity,
                        item_id,
                    )
                q.execute(
                    "UPDATE dbo.invoices SET status=N'refunded',refund_reason=? WHERE id=?",
                    reason,
                    invoice_id,
                )
                self.audit_in(
                    q,
                    actor,
                    "invoice_refunded",
                    f"Чек #{invoice_id}; причина: {reason}",
                )
            finally:
                q.close()

    def list_invoices(self, start, end):
        return self._query_all(
            """SELECT i.*,p.name patient_name,d.name doctor_name FROM dbo.invoices i
            JOIN dbo.patients p ON p.id=i.patient_id JOIN dbo.appointments a ON a.id=i.appointment_id
            JOIN dbo.doctors d ON d.id=a.doctor_id WHERE i.created_at>=? AND i.created_at<? ORDER BY i.created_at,i.id""",
            (start, end + timedelta(days=1)),
        )

    def invoice_details(self, invoice_id):
        return self._query_all(
            "SELECT * FROM dbo.invoice_lines WHERE invoice_id=? ORDER BY id",
            (invoice_id,),
        )

    def history(self, user_id, start, end, search=""):
        return self._query_all(
            """SELECT l.*,u.name user_name FROM dbo.audit_log l LEFT JOIN dbo.users u ON u.id=l.user_id
            WHERE l.created_at>=? AND l.created_at<? AND (?=0 OR l.user_id=?)
            AND (?=N'' OR CHARINDEX(?,l.action)>0 OR CHARINDEX(?,l.details)>0)
            ORDER BY l.created_at DESC,l.id DESC""",
            (
                start,
                end + timedelta(days=1),
                user_id or 0,
                user_id or 0,
                search,
                search,
                search,
            ),
        )

    def update_password(
        self, user_id, old_hash, digest, salt, iterations, display=None
    ):
        return self._query_one(
            """UPDATE dbo.users SET password_hash=?,password_salt=?,password_iterations=?,password_display=?
            OUTPUT INSERTED.id WHERE id=? AND password_hash=?""",
            (digest, salt, iterations, display, user_id, old_hash),
        )

    def set_staff_role(self, user_id, role, doctor_id, actor):
        with self.connection() as c:
            q = c.cursor()
            try:
                q.execute(
                    "SELECT role FROM dbo.users WITH(UPDLOCK,HOLDLOCK) WHERE id=?",
                    user_id,
                )
                row = q.fetchone()
                if not row:
                    raise ValidationError("Сотрудник не найден.")
                if row[0] == "admin":
                    raise ValidationError(
                        "Роль администратора не меняется из этой формы."
                    )
                if role == "doctor":
                    q.execute("SELECT id FROM dbo.doctors WHERE id=?", doctor_id)
                    if not q.fetchone():
                        raise ValidationError("Выберите врача из справочника.")
                    q.execute(
                        "SELECT id FROM dbo.users WHERE doctor_id=? AND id<>? AND role=N'doctor'",
                        doctor_id,
                        user_id,
                    )
                    if q.fetchone():
                        raise ValidationError("У этого врача уже есть учётная запись.")
                q.execute(
                    "UPDATE dbo.users SET role=?,doctor_id=? WHERE id=?",
                    role,
                    doctor_id if role == "doctor" else None,
                    user_id,
                )
                self.audit_in(q, actor, "role_changed", f"Сотрудник #{user_id}: {role}")
            finally:
                q.close()
