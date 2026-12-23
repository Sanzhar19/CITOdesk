from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from citodesk.clinical_models import Patient, Doctor, Appointment
from citodesk.errors import ValidationError


class MemoryClinicRepository:
    def list_patients(self, search="", insurer=""):
        with self.lock:
            return sorted(
                [
                    p
                    for p in self.patients.values()
                    if (
                        not search
                        or any(
                            search.casefold() in value.casefold()
                            for value in (p.name, p.iin, p.phone)
                        )
                    )
                    and (not insurer or p.insurer == insurer)
                ],
                key=lambda p: p.name,
            )

    def save_patient(self, values, patient_id=None, revision=None):
        with self.lock:
            if any(
                p.iin == values["iin"] and p.id != patient_id
                for p in self.patients.values()
            ):
                raise ValidationError("Пациент с таким ИИН уже зарегистрирован.")
            if patient_id is None:
                patient_id = max(self.patients, default=0) + 1
                record = Patient(id=patient_id, **values)
            else:
                previous = self.patients.get(patient_id)
                if previous is None or previous.revision != revision:
                    raise ValidationError("Карточка уже изменена.")
                record = Patient(id=patient_id, revision=revision + 1, **values)
            self.patients[patient_id] = record
            return record

    def delete_patient(self, patient_id, revision):
        with self.lock:
            if any(a.patient_id == patient_id for a in self.appointments.values()):
                raise ValidationError("Есть история записей на приём.")
            if self.patients[patient_id].revision != revision:
                raise ValidationError("Карточка уже изменена.")
            del self.patients[patient_id]

    def list_doctors(self):
        with self.lock:
            return list(self.doctors.values())

    def create_doctor(self, name, specialty, room, consultation_fee=Decimal("5000.00")):
        with self.lock:
            identifier = max(self.doctors, default=0) + 1
            self.doctors[identifier] = Doctor(
                identifier, name, specialty, room, consultation_fee
            )
            return self.doctors[identifier]

    def list_appointments(self, day=None, doctor_id=None, status="", patient_id=None):
        with self.lock:
            return sorted(
                [
                    a
                    for a in self.appointments.values()
                    if (day is None or a.starts_at.date() == day)
                    and (doctor_id is None or a.doctor_id == doctor_id)
                    and (not status or a.status == status)
                    and (patient_id is None or a.patient_id == patient_id)
                ],
                key=lambda a: a.starts_at,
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
        with self.lock:
            if appointment_id is not None:
                old = self.appointments.get(appointment_id)
                if old is None or old.revision != revision or old.status != "scheduled":
                    raise ValidationError("Запись уже изменена.")
            if patient_id not in self.patients or doctor_id not in self.doctors:
                raise ValidationError("Пациент или врач не найден.")
            if any(
                a.id != appointment_id
                and a.status != "cancelled"
                and a.starts_at < starts_at + timedelta(minutes=30)
                and a.starts_at + timedelta(minutes=30) > starts_at
                and (a.doctor_id == doctor_id or a.patient_id == patient_id)
                for a in self.appointments.values()
            ):
                raise ValidationError("Врач или пациент уже занят.")
            identifier = appointment_id or max(self.appointments, default=0) + 1
            p, d = self.patients[patient_id], self.doctors[doctor_id]
            a = Appointment(
                identifier,
                patient_id,
                doctor_id,
                starts_at,
                30,
                reason,
                "scheduled",
                p.name,
                p.iin,
                d.name,
                d.specialty,
                d.room,
                revision + 1 if appointment_id else 1,
            )
            self.appointments[identifier] = a
            return a

    def change_appointment_status(self, appointment_id, revision, status, now):
        with self.lock:
            a = self.appointments[appointment_id]
            if a.revision != revision or a.status != "scheduled":
                raise ValidationError("Запись уже изменена.")
            if status == "completed" and a.starts_at > now:
                raise ValidationError("Будущий приём нельзя завершить.")
            self.appointments[a.id] = replace(a, status=status, revision=a.revision + 1)
            return self.appointments[a.id]
