"""Собственный прогноз: регуляризованная частота по дню недели и часу.

Цель — вероятность занятого слота, а не медицинское решение. Модель обучается
только прошлым расписанием; точность сравнивается с постоянным прогнозом.
"""

from collections import Counter
from datetime import datetime, timedelta
import math

from citodesk.errors import ValidationError


class LoadModel:
    def fit(self, appointments, until=None):
        until = until or datetime.now()
        past = [
            a for a in appointments if a.starts_at < until and a.status != "cancelled"
        ]
        self.occupied = {(a.doctor_id, a.starts_at) for a in past}
        self.start = min((a.starts_at.date() for a in past), default=until.date())
        self.end = until.date()
        self.counts = Counter((a.starts_at.weekday(), a.starts_at.hour) for a in past)
        self.doctors = {a.doctor_id for a in past}
        # Denominators count opportunities across all observed doctors.
        days = max(1, (self.end - self.start).days)
        self.opportunities = Counter()
        for offset in range(days):
            weekday = (self.start + timedelta(days=offset)).weekday()
            for hour in range(9, 18):
                if hour != 13:
                    self.opportunities[weekday, hour] += 2 * max(1, len(self.doctors))
        self.base = min(
            0.99, max(0.01, len(past) / max(1, sum(self.opportunities.values())))
        )
        self.samples = len(past)
        return self

    def predict(self, slot):
        key = (slot.weekday(), slot.hour)
        # Beta prior: 8 observations around the clinic-wide rate.
        return max(
            0.01,
            min(
                0.99, (self.counts[key] + 8 * self.base) / (self.opportunities[key] + 8)
            ),
        )

    @staticmethod
    def evaluate(appointments, now=None):
        now = now or datetime.now()
        past = sorted(
            (a for a in appointments if a.starts_at < now), key=lambda a: a.starts_at
        )
        if len(past) < 30:
            return {
                "available": False,
                "reason": "Для отложенной проверки нужно не менее 30 прошлых записей.",
            }
        split = past[int(len(past) * 0.8)].starts_at.replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        model = LoadModel().fit(past, split)
        if model.samples < 15:
            return {
                "available": False,
                "reason": "Недостаточно записей до временной границы.",
            }
        actual = {(a.doctor_id, a.starts_at) for a in past if a.status != "cancelled"}
        doctors = {a.doctor_id for a in past if a.starts_at < split}
        errors = []
        baseline = []
        for offset in range(max(1, (now.date() - split.date()).days)):
            day = split.date() + timedelta(days=offset)
            for doctor in doctors:
                for hour in range(9, 18):
                    if hour == 13:
                        continue
                    for minute in (0, 30):
                        slot = datetime.combine(day, datetime.min.time()).replace(
                            hour=hour, minute=minute
                        )
                        if slot >= now:
                            continue
                        y = int((doctor, slot) in actual)
                        errors.append((model.predict(slot) - y) ** 2)
                        baseline.append((model.base - y) ** 2)
        if not errors:
            return {"available": False, "reason": "Нет полного дня для проверки."}
        return {
            "available": True,
            "brier": sum(errors) / len(errors),
            "baseline": sum(baseline) / len(baseline),
            "slots": len(errors),
            "split": split,
        }


def rank_slots(candidates, weights):
    """Взвешенная сумма: ожидание и цена меньше лучше, удобство больше лучше."""
    if (
        len(weights) != 3
        or any(not math.isfinite(float(w)) or w < 0 for w in weights)
        or sum(weights) <= 0
    ):
        raise ValidationError(
            "Веса должны быть неотрицательными, хотя бы один больше нуля."
        )
    if not candidates:
        return []
    weights = [float(w) / sum(weights) for w in weights]
    ranges = []
    for key in ("wait_hours", "price", "convenience"):
        values = [float(c[key]) for c in candidates]
        if not all(math.isfinite(v) for v in values):
            raise ValidationError("Неверные критерии сравнения.")
        ranges.append((min(values), max(values)))
    result = []
    for item in candidates:
        parts = []
        for index, key in enumerate(("wait_hours", "price", "convenience")):
            low, high = ranges[index]
            normalized = 1.0 if high == low else (float(item[key]) - low) / (high - low)
            if index < 2 and high != low:
                normalized = 1 - normalized
            parts.append(normalized)
        score = sum(w * p for w, p in zip(weights, parts))
        result.append(dict(item, score=score, normalized=parts, weights=weights))
    return sorted(result, key=lambda c: (-c["score"], c["starts_at"], c["doctor_id"]))
