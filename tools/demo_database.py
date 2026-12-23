"""Вымышленный медцентр в отдельной SQL-базе *_demo. Рабочая база не меняется."""

from datetime import date, datetime, timedelta
from decimal import Decimal
import os
from uuid import uuid4
from citodesk.config import DatabaseConfig
from citodesk.database import Database
from citodesk.security import hash_password
from citodesk.services import AuthService
from citodesk.clinic import ClinicService, is_work_day, next_work_day
from citodesk.operations import OperationsService
from tools.setup_database import initialize

DEMO_PASSWORD = "DemoClinic123"


def demo_name():
    name = DatabaseConfig.from_environment().database
    return name if name.lower().endswith("_demo") else name + "_demo"


def top_up(db):
    """Довести учебную историю до вчерашнего дня и добавить записи на завтра.

    Повторный запуск безопасен: заполняются только дни после последней записи.
    Каждый пятый учебный приём отменён, чтобы было видно работу статистики.
    """
    today = date.today()
    admin = next(u for u in db.list_users() if u.is_admin)
    doctors = [d for d in db.list_doctors() if d.name.startswith("Учебный врач")]
    patients = db.list_patients("Учебный Пациент")
    catalog = {r["name"]: r for r in db.list_catalog("Учебн")}
    service = catalog["Учебная консультация"]["id"]
    goods = catalog["Учебный перевязочный набор"]
    if goods["stock"] < 200:
        db.restock(goods["id"], 300, admin.id)

    def book(patient, doctor, day, hour, reason):
        slot = datetime.combine(day, datetime.min.time()).replace(hour=hour)
        return db.save_appointment(patient.id, doctor.id, slot, reason, admin.id)

    def close(visit, status):
        db.change_appointment_status(visit.id, visit.revision, status, datetime.now())

    past = [
        a.starts_at.date() for a in db.list_appointments() if a.starts_at.date() < today
    ]
    day = max(past, default=today - timedelta(days=57)) + timedelta(days=1)
    count = 0
    while day < today:
        if day.weekday() < 5:
            hours = (10, 11, 15) if day.weekday() < 3 else (11,)
            for d, doctor in enumerate(doctors[:2]):
                for h, hour in enumerate(hours):
                    patient = patients[(d * 3 + h + day.toordinal()) % len(patients)]
                    visit = book(patient, doctor, day, hour, "Учебный приём")
                    count += 1
                    if count % 5 == 0:
                        close(visit, "cancelled")
                        continue
                    close(visit, "completed")
                    invoice = db.post_invoice(
                        visit.id,
                        {service: 1, goods["id"]: 1},
                        True,
                        admin.id,
                        str(uuid4()),
                    )
                    # Дата оплаты переносится в прошлое только в учебной базе.
                    db._query_one(
                        "UPDATE dbo.invoices SET created_at=? OUTPUT INSERTED.id WHERE id=?",
                        (visit.starts_at + timedelta(minutes=30), invoice),
                    )
        day += timedelta(days=1)

    # Для показа оплаты нужен завершённый, но ещё не оплаченный приём.
    if not any(
        not db.invoice_for(a.id) for a in db.list_appointments(status="completed")
    ):
        # Ищем свободное время: прошлый показ мог уже занять часть слотов.
        busy = {a.starts_at for a in db.list_appointments()}
        slot = next(
            moment
            for back in range(1, 60)
            if is_work_day(today - timedelta(days=back))
            for hour in (16, 17, 14, 12, 9)
            if (
                moment := datetime.combine(
                    today - timedelta(days=back), datetime.min.time()
                ).replace(hour=hour)
            )
            not in busy
        )
        visit = book(
            patients[0],
            doctors[2],
            slot.date(),
            slot.hour,
            "Учебный неоплаченный приём",
        )
        close(visit, "completed")
    tomorrow = next_work_day(datetime.combine(today + timedelta(days=1), datetime.min.time()))
    if not db.list_appointments(tomorrow):
        for index, doctor in enumerate(doctors[:2]):
            book(
                patients[index], doctor, tomorrow, 10 + index, "Учебная будущая запись"
            )
    return count


def seed():
    name = demo_name()
    original = os.environ.get("MSSQL_DATABASE")
    try:
        os.environ["MSSQL_DATABASE"] = name
        initialize()
        db = Database(DatabaseConfig.from_environment())
        if db._query_one("SELECT TOP(1) id FROM dbo.users"):
            return {
                "status": "ready",
                "message": "Демобаза дополнена свежими датами; прежние записи сохранены.",
                "database": name,
                "visits": top_up(db),
            }
        admin = db.create_initial_admin(
            "Демо Администратор",
            "admin@demo.test",
            *hash_password(DEMO_PASSWORD),
            password_display=DEMO_PASSWORD,
        )
        auth = AuthService(db)
        auth.login(admin.email, DEMO_PASSWORD)
        clinic, ops = ClinicService(auth), OperationsService(auth)
        doctors = [
            clinic.create_doctor(
                "Учебный врач " + str(i + 1), specialty, str(200 + i), fee
            )
            for i, (specialty, fee) in enumerate(
                [("Терапевт", 5000), ("Терапевт", 7000), ("Кардиолог", 9000)]
            )
        ]
        for i in range(18):
            (
                clinic.save_patient(
                    dict(
                        name=f"Учебный Пациент {i + 1:02}",
                        iin=f"00000000{i + 1:04}",
                        birth_date=date(2000, 1, 1),
                        sex="Не указано",
                        phone="",
                        insurer="Учебная страховка",
                        insurance_limit=Decimal("100000"),
                        balance=Decimal("100000"),
                        blood_group="Не указана",
                        allergies="",
                        chronic_conditions="",
                    )
                )
            )
        ops.save_catalog("Учебная консультация", "service", 5000)
        ops.save_catalog("Учебный перевязочный набор", "medicine", 500, 300)
        ops.save_catalog("Учебное УЗИ", "service", 8000)
        for role, email, caption in [
            ("registry", "registry", "Демо Регистратура"),
            ("callcenter", "call", "Демо Колл-центр"),
            ("doctor", "doctor", "Демо Врач"),
            ("pharmacy", "pharmacy", "Демо Аптека"),
        ]:
            user = db.add_user(
                caption,
                email + "@demo.test",
                *hash_password(DEMO_PASSWORD),
                password_display=DEMO_PASSWORD,
            )
            db.verify_email(user.id, user.email)
            ops.assign_role(user.id, role, doctors[0].id if role == "doctor" else None)
        count = top_up(db)
        return {
            "status": "ready",
            "message": "Создана отдельная SQL-демобаза.",
            "database": name,
            "visits": count,
        }
    finally:
        if original is None:
            os.environ.pop("MSSQL_DATABASE", None)
        else:
            os.environ["MSSQL_DATABASE"] = original


if __name__ == "__main__":
    print(seed()["message"])
