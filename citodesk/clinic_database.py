"""SQL-операции медицинских разделов, используются только через Database."""

from datetime import timedelta
from decimal import Decimal

from citodesk.clinical_models import Patient, Doctor, Appointment
from citodesk.errors import ValidationError

PATIENT_FIELDS = "id, name, iin, birth_date, sex, phone, insurer, insurance_limit, balance, blood_group, allergies, chronic_conditions, revision"
PATIENT_WRITE = "name iin birth_date sex phone insurer insurance_limit balance blood_group allergies chronic_conditions".split()
APPOINTMENT_QUERY = """SELECT a.id, a.patient_id, a.doctor_id, a.starts_at, a.duration_minutes,
    a.reason, a.status, p.name AS patient_name, p.iin AS patient_iin,
    d.name AS doctor_name, d.specialty, d.room, a.revision
    FROM dbo.appointments a JOIN dbo.patients p ON p.id=a.patient_id JOIN dbo.doctors d ON d.id=a.doctor_id"""


def rows(cursor):
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


class ClinicRepository:
    def _query_all(self, query, parameters=()):
        with self.connection() as connection:
            cursor = connection.cursor()
            try:
                cursor.execute(query, parameters)
                return rows(cursor)
            finally:
                cursor.close()

    def list_patients(self, search="", insurer=""):
        # CHARINDEX ищет буквальный текст, символы %/_ не становятся шаблоном.
        query = f"SELECT {PATIENT_FIELDS} FROM dbo.patients WHERE (?=N'' OR CHARINDEX(?,name)>0 OR CHARINDEX(?,iin)>0 OR CHARINDEX(?,phone)>0) AND (?=N'' OR insurer=?) ORDER BY name,id"
        return [
            Patient(**row)
            for row in self._query_all(
                query, (search, search, search, search, insurer, insurer)
            )
        ]

    def save_patient(self, values, patient_id=None, revision=None):
        if patient_id is not None:
            previous = self._query_one(
                "SELECT insurance_limit,balance FROM dbo.patients WHERE id=?",
                (patient_id,),
            )
            if previous and any(
                values[key] != previous[key] for key in ("insurance_limit", "balance")
            ):
                raise ValidationError(
                    "Страховой остаток существующей карты изменяется только чеками и возвратами. Обновите карточку."
                )
        output = ", ".join("INSERTED." + item for item in PATIENT_FIELDS.split(", "))
        parameters = tuple(values[key] for key in PATIENT_WRITE)
        if patient_id is None:
            query = f"INSERT INTO dbo.patients ({', '.join(PATIENT_WRITE)}) OUTPUT {output} VALUES ({','.join('?' for _ in parameters)})"
        else:
            query = f"UPDATE dbo.patients SET {', '.join(key + '=?' for key in PATIENT_WRITE)}, revision=revision+1 OUTPUT {output} WHERE id=? AND revision=?"
            parameters += (patient_id, revision)
        row = self._query_one(query, parameters)
        if row is None:
            raise ValidationError(
                "Карточка уже изменена или удалена другим сотрудником. Обновите список."
            )
        return Patient(**row)

    def delete_patient(self, patient_id, revision):
        with self.connection() as connection:
            cursor = connection.cursor()
            try:
                cursor.execute(
                    "SELECT TOP (1) id FROM dbo.appointments WHERE patient_id=?",
                    patient_id,
                )
                if cursor.fetchone():
                    raise ValidationError(
                        "У пациента есть история записей на приём. Удаление карточки запрещено, чтобы сохранить историю."
                    )
                cursor.execute(
                    "DELETE FROM dbo.patients OUTPUT DELETED.id WHERE id=? AND revision=?",
                    patient_id,
                    revision,
                )
                if cursor.fetchone() is None:
                    raise ValidationError(
                        "Карточка уже изменена или удалена. Обновите список."
                    )
            finally:
                cursor.close()

    def list_doctors(self):
        return [
            Doctor(**row)
            for row in self._query_all(
                "SELECT id, name, specialty, room, consultation_fee FROM dbo.doctors ORDER BY name,id"
            )
        ]

    def create_doctor(self, name, specialty, room, consultation_fee=Decimal("5000.00")):
        return Doctor(
            **self._query_one(
                "INSERT INTO dbo.doctors (name,specialty,room,consultation_fee) OUTPUT INSERTED.id,INSERTED.name,INSERTED.specialty,INSERTED.room,INSERTED.consultation_fee VALUES (?,?,?,?)",
                (name, specialty, room, consultation_fee),
            )
        )

    def list_appointments(self, day=None, doctor_id=None, status="", patient_id=None):
        where, parameters = ["1=1"], []
        if day is not None:
            where.append("a.starts_at>=? AND a.starts_at<?")
            parameters.extend((day, day + timedelta(days=1)))
        for field, value in [("doctor_id", doctor_id), ("patient_id", patient_id)]:
            if value is not None:
                where.append("a." + field + "=?")
                parameters.append(value)
        if status:
            where.append("a.status=?")
            parameters.append(status)
        return [
            Appointment(**row)
            for row in self._query_all(
                APPOINTMENT_QUERY
                + " WHERE "
                + " AND ".join(where)
                + " ORDER BY a.starts_at,a.id",
                tuple(parameters),
            )
        ]

    @staticmethod
    def _schedule_lock(cursor):
        cursor.execute(
            "DECLARE @result int; EXEC @result=sys.sp_getapplock @Resource=N'CITOdesk:schedule', @LockMode='Exclusive', @LockOwner='Transaction', @LockTimeout=5000; SELECT @result AS result;"
        )
        if cursor.fetchone()[0] < 0:
            raise ValidationError(
                "Расписание сейчас изменяется другим сотрудником. Повторите сохранение."
            )

    def save_appointment(
        self,
        patient_id,
        doctor_id,
        starts_at,
        reason,
        created_by,
        appointment_id=None,
        revision=None,
    ):
        with self.connection() as connection:
            cursor = connection.cursor()
            try:
                self._schedule_lock(cursor)
                if appointment_id is not None:
                    cursor.execute(
                        "SELECT status,revision FROM dbo.appointments WHERE id=?",
                        appointment_id,
                    )
                    previous = cursor.fetchone()
                    if previous is None or previous[1] != revision:
                        raise ValidationError(
                            "Запись уже изменена или удалена. Обновите расписание."
                        )
                    if previous[0] != "scheduled":
                        raise ValidationError(
                            "Изменить можно только активную запись. Создайте новую запись на приём."
                        )
                for table, identifier, caption in [
                    ("patients", patient_id, "Пациент"),
                    ("doctors", doctor_id, "Врач"),
                ]:
                    cursor.execute(
                        f"SELECT id FROM dbo.{table} WITH (HOLDLOCK) WHERE id=?",
                        identifier,
                    )
                    if cursor.fetchone() is None:
                        raise ValidationError(f"{caption} не найден. Обновите список.")
                cursor.execute(
                    """SELECT TOP (1) id FROM dbo.appointments WHERE status<>N'cancelled'
                    AND starts_at<? AND DATEADD(MINUTE,duration_minutes,starts_at)>?
                    AND (doctor_id=? OR patient_id=?) AND id<>?""",
                    starts_at + timedelta(minutes=30),
                    starts_at,
                    doctor_id,
                    patient_id,
                    appointment_id or 0,
                )
                if cursor.fetchone():
                    raise ValidationError(
                        "В это время врач или пациент уже занят. Выберите другой слот."
                    )
                if appointment_id is None:
                    cursor.execute(
                        "INSERT INTO dbo.appointments (patient_id,doctor_id,starts_at,reason,created_by) OUTPUT INSERTED.id VALUES (?,?,?,?,?)",
                        patient_id,
                        doctor_id,
                        starts_at,
                        reason,
                        created_by,
                    )
                    appointment_id = cursor.fetchone()[0]
                else:
                    cursor.execute(
                        "UPDATE dbo.appointments SET patient_id=?,doctor_id=?,starts_at=?,reason=?,revision=revision+1 WHERE id=?",
                        patient_id,
                        doctor_id,
                        starts_at,
                        reason,
                        appointment_id,
                    )
                cursor.execute(APPOINTMENT_QUERY + " WHERE a.id=?", appointment_id)
                return Appointment(**rows(cursor)[0])
            finally:
                cursor.close()

    def change_appointment_status(self, appointment_id, revision, status, now):
        with self.connection() as connection:
            cursor = connection.cursor()
            try:
                self._schedule_lock(cursor)
                cursor.execute(
                    "SELECT status,revision,starts_at FROM dbo.appointments WHERE id=?",
                    appointment_id,
                )
                row = cursor.fetchone()
                if row is None or row[1] != revision:
                    raise ValidationError("Запись уже изменена. Обновите расписание.")
                if row[0] != "scheduled":
                    raise ValidationError("Эта запись уже завершена или отменена.")
                if status == "completed" and row[2] > now:
                    raise ValidationError("Будущий приём нельзя отметить завершённым.")
                cursor.execute(
                    "UPDATE dbo.appointments SET status=?,revision=revision+1 WHERE id=?",
                    status,
                    appointment_id,
                )
                cursor.execute(APPOINTMENT_QUERY + " WHERE a.id=?", appointment_id)
                return Appointment(**rows(cursor)[0])
            finally:
                cursor.close()
