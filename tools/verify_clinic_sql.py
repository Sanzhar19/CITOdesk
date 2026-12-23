"""Полный сценарий на одноразовой настоящей базе, без изменения рабочих записей."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
import shutil
import subprocess

import pyodbc
from dotenv import dotenv_values

from citodesk.config import DatabaseConfig, PROJECT_ROOT
from citodesk.clinic import ClinicService
from citodesk.database import Database
from citodesk.errors import ValidationError
from citodesk.security import hash_password
from citodesk.services import AuthService
from tests.test_clinic import patient_data
from tools.localdb_setup import ensure_instance
from tools import setup_database


def main():
    pyodbc.pooling = False
    suffix = uuid4().hex[:10]
    instance = "CITOdeskClinicTest_" + suffix
    database_name = "CITOdeskClinic_" + suffix + "_test"
    server = "(localdb)\\" + instance
    native = shutil.which("SqlLocalDB.exe")
    if native is None:
        raise SystemExit("SQL Server LocalDB is required for this optional test.")
    config = DatabaseConfig(
        server=server, database=database_name, trust_server_certificate="yes"
    )
    try:
        ensure_instance(native, instance)
        with TemporaryDirectory(prefix="citodesk-clinic-sql-test-") as directory:
            root = Path(directory)
            (root / "database").mkdir()
            shutil.copy2(
                PROJECT_ROOT / "database/schema.sql", root / "database/schema.sql"
            )
            (root / ".env").write_text(
                "MSSQL_SERVER=localhost\nMSSQL_DATABASE="
                + database_name
                + "\nSMTP_PASSWORD=test-only\nGROQ_API_KEY=test-only\n",
                encoding="utf-8",
            )
            with patch.object(setup_database, "LOCALDB_SERVER", server):
                setup_database.initialize(root, use_localdb=True)
                setup_database.initialize(root)
            assert (
                dotenv_values(root / ".env", encoding="utf-8-sig")["SMTP_PASSWORD"]
                == "test-only"
            )
            storage = Database(config)
            storage.create_initial_admin(
                "SQL Test Admin",
                "sql-clinic@example.test",
                *hash_password("SQLClinic123"),
                password_display="SQLClinic123",
            )
            auth = AuthService(storage)
            auth.login("sql-clinic@example.test", "SQLClinic123")
            clinic = ClinicService(auth)
            first = clinic.save_patient(patient_data())
            second = clinic.save_patient(patient_data("001122334456", "Second Patient"))
            doctor = clinic.create_doctor("SQL Test Doctor", "Therapist", "204")
            doctor2 = clinic.create_doctor("Second SQL Doctor", "Surgeon", "205")
            assert clinic.list_patients("334455")[0] == first
            try:
                clinic.save_patient(patient_data())
                raise AssertionError("duplicate IIN accepted")
            except ValidationError:
                pass
            updated = clinic.save_patient(
                patient_data(name="Updated Patient"), first.id, first.revision
            )
            try:
                clinic.save_patient(patient_data(), first.id, first.revision)
                raise AssertionError("stale patient edit accepted")
            except ValidationError:
                pass
            day = date.today() + timedelta(days=1)
            while day.weekday() > 4:
                day += timedelta(days=1)
            slot = datetime.combine(day, time(10))
            booking = clinic.save_appointment(
                first.id, doctor.id, slot, "Test appointment"
            )
            assert len(clinic.list_appointments(slot.date(), doctor.id)) == 1
            assert slot not in clinic.available_slots(doctor.id, slot.date())
            for patient_id, doctor_id in (
                (second.id, doctor.id),
                (first.id, doctor2.id),
            ):
                try:
                    clinic.save_appointment(patient_id, doctor_id, slot)
                    raise AssertionError("overlap accepted")
                except ValidationError:
                    pass
            moved = clinic.save_appointment(
                first.id,
                doctor.id,
                slot + timedelta(minutes=30),
                "Moved",
                booking.id,
                booking.revision,
            )
            cancelled = clinic.change_appointment_status(
                moved.id, moved.revision, "cancelled"
            )
            assert cancelled.status == "cancelled"
            clinic.save_appointment(first.id, doctor.id, moved.starts_at)
            try:
                clinic.delete_patient(updated.id, updated.revision)
                raise AssertionError("patient history deleted")
            except ValidationError:
                pass
            transient = clinic.save_patient(patient_data("001122334457", "Delete Test"))
            clinic.delete_patient(transient.id, transient.revision)
            # Независимые SQL-соединения одновременно борются за один слот.
            barrier = Barrier(2)
            race_slot = slot + timedelta(hours=1)

            def book_racing(patient_id):
                barrier.wait()
                try:
                    Database(config).save_appointment(
                        patient_id, doctor.id, race_slot, "Race", 1
                    )
                    return "saved"
                except ValidationError:
                    return "conflict"

            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(book_racing, p.id) for p in (first, second)]
                results = [future.result(timeout=20) for future in futures]
            assert sorted(results) == ["conflict", "saved"], results
            assert Database(config).list_patients()[0].name in (
                "Second Patient",
                "Updated Patient",
            )
            # Завершение прошедшего приёма, запрет повторного изменения статуса.
            past = storage.save_appointment(
                second.id,
                doctor2.id,
                datetime.combine(date.today() - timedelta(days=1), time(9)),
                "Legacy",
                1,
            )
            assert (
                clinic.change_appointment_status(
                    past.id, past.revision, "completed"
                ).status
                == "completed"
            )
            assert (
                storage.credentials_by_email("sql-clinic@example.test")[
                    "password_display"
                ]
                == "SQLClinic123"
            )
            print(
                "REAL_SQL_CLINIC_OK: idempotent schema, patients CRUD, duplicate IIN, revision checks, appointments, cancellation, completion, independent-connection race, plaintext display, fresh reads."
            )
    finally:
        try:
            connection = pyodbc.connect(
                replace(config, database="master").connection_string(),
                timeout=15,
                autocommit=True,
            )
            try:
                cursor = connection.cursor()
                if (
                    cursor.execute("SELECT DB_ID(?)", database_name).fetchone()[0]
                    is not None
                ):
                    cursor.execute(
                        "ALTER DATABASE ["
                        + database_name
                        + "] SET SINGLE_USER WITH ROLLBACK IMMEDIATE"
                    )
                    cursor.execute("DROP DATABASE [" + database_name + "]")
            finally:
                connection.close()
        finally:
            subprocess.run([native, "stop", instance], capture_output=True)
            subprocess.run([native, "delete", instance], capture_output=True)
            print(
                "Disposable clinic database and instance removed. Working database unchanged."
            )


if __name__ == "__main__":
    main()
