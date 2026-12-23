"""Экспертная оценка: какое улучшение центра внедрять первым.

Метод — взвешенная балльная оценка:
1) эксперты ставят каждому варианту баллы 1–10 по каждому критерию;
2) по каждому критерию берётся среднее всех экспертов;
3) средние умножаются на веса критериев и складываются — это итог варианта;
4) правила «ЕСЛИ–ТО» превращают числа в понятную рекомендацию.
В модуле нет ни интерфейса, ни SQL, поэтому расчёт легко проверить отдельно.
"""

from datetime import datetime, timedelta

from citodesk.errors import ValidationError
from citodesk.intelligence import LoadModel
from citodesk.operations import require_role
from citodesk.validation import validate_name

REMINDERS = "Напоминания пациентам о приёме"
LONGER_HOURS = "Дополнительные часы приёма"
ONLINE = "Онлайн-запись на сайте"
ALTERNATIVES = (REMINDERS, LONGER_HOURS, ONLINE)

# Во всех критериях больший балл лучше: 10 по затратам означает «очень дёшево».
CRITERIA = (
    ("Сокращение потерь времени", 35),
    ("Низкие затраты", 25),
    ("Быстрота внедрения", 15),
    ("Удобство для пациентов", 25),
)
MIN_EXPERTS = 3
STATS_DAYS = 90
MIN_VISITS = 30


def evaluate(scores, weights):
    """scores[эксперт][вариант][критерий] → рейтинг вариантов, лучший первым."""
    if len(scores) < MIN_EXPERTS:
        raise ValidationError(f"Нужны оценки минимум {MIN_EXPERTS} экспертов.")
    if (
        len(weights) != len(CRITERIA)
        or any(w < 0 for w in weights)
        or sum(weights) != 100
    ):
        raise ValidationError("Сумма весов критериев должна быть равна 100.")
    for sheet in scores:
        if len(sheet) != len(ALTERNATIVES) or any(
            len(line) != len(CRITERIA) for line in sheet
        ):
            raise ValidationError("Заполните оценки по всем вариантам и критериям.")
        if any(type(s) is not int or not 1 <= s <= 10 for line in sheet for s in line):
            raise ValidationError("Каждый эксперт ставит все оценки от 1 до 10.")

    rating = []
    for a, name in enumerate(ALTERNATIVES):
        averages, spreads = [], []
        for c in range(len(CRITERIA)):
            marks = [sheet[a][c] for sheet in scores]
            averages.append(sum(marks) / len(marks))
            spreads.append(max(marks) - min(marks))
        total = sum(avg * w / 100 for avg, w in zip(averages, weights))
        rating.append(dict(name=name, averages=averages, spreads=spreads, total=total))
    rating.sort(key=lambda item: -item["total"])  # при равенстве порядок сохраняется
    for place, item in enumerate(rating, 1):
        item["place"] = place
    return rating


def center_facts(appointments, now=None):
    """Факты из базы за 90 дней: доля отмен и прогноз загрузки в самый занятый час."""
    now = now or datetime.now()
    recent = [
        a for a in appointments if now - timedelta(days=STATS_DAYS) <= a.starts_at < now
    ]
    facts = dict(visits=len(recent), cancelled=None, peak=None, peak_hour=None)
    if len(recent) < MIN_VISITS:
        return facts  # по нескольким записям нельзя делать выводы
    facts["cancelled"] = sum(a.status == "cancelled" for a in recent) / len(recent)
    model = LoadModel().fit(recent, now)
    slots = [
        datetime(2024, 1, day, hour)  # 1 января 2024 — понедельник
        for day in range(1, 6)
        for hour in range(9, 18)
        if hour != 13
    ]
    busiest = max(slots, key=model.predict)
    facts["peak"] = model.predict(busiest)
    facts["peak_hour"] = busiest.hour
    return facts


def apply_rules(rating, facts):
    """База правил. Возвращает только сработавшие: (номер, условие, вывод)."""
    best, second = rating[0], rating[1]
    gap = round(best["total"] - second["total"], 6)
    weakest = min(range(len(CRITERIA)), key=lambda c: best["averages"][c])
    rules = [
        (
            "П1",
            best["total"] >= 7 and gap >= 0.5,
            f"итог лидера {best['total']:.2f} ≥ 7 И отрыв {gap:.2f} ≥ 0,5",
            f"внедрять первым «{best['name']}»",
        ),
        (
            "П2",
            gap < 0.5,
            f"отрыв от второго места {gap:.2f} < 0,5",
            f"сначала проверить на практике и «{best['name']}», и «{second['name']}»",
        ),
        (
            "П3",
            best["total"] < 6,
            f"итог лидера {best['total']:.2f} < 6",
            "не внедрять сразу, доработать варианты",
        ),
        (
            "П4",
            best["averages"][weakest] < 5,
            f"у лидера средний балл «{CRITERIA[weakest][0]}» = {best['averages'][weakest]:.2f} < 5",
            "заранее подготовить меры по этому слабому месту",
        ),
        (
            "П5",
            max(best["spreads"]) >= 4,
            f"оценки экспертов по лидеру расходятся на {max(best['spreads'])} ≥ 4 балла",
            "обсудить расхождение и повторить оценку",
        ),
        (
            "П6",
            facts["cancelled"] is not None and facts["cancelled"] >= 0.15,
            f"доля отмен в базе {(facts['cancelled'] or 0):.0%} ≥ 15%",
            f"данные центра говорят в пользу варианта «{REMINDERS}»",
        ),
        (
            "П7",
            facts["peak"] is not None and facts["peak"] >= 0.7,
            f"прогноз загрузки в {facts['peak_hour']}:00 = {(facts['peak'] or 0):.0%} ≥ 70%",
            f"данные центра говорят в пользу варианта «{LONGER_HOURS}»",
        ),
    ]
    return [(code, why, then) for code, fired, why, then in rules if fired]


def recommendation(rating, fired):
    best = rating[0]
    codes = {code for code, _, _ in fired}
    if "П3" in codes:
        return f"Лидер — «{best['name']}», но оценка низкая: сначала доработать варианты."
    if "П2" in codes:
        return f"Небольшой перевес у «{best['name']}»: нужна пробная проверка двух лучших вариантов."
    if "П1" in codes:
        return f"Рекомендуется внедрить первым: «{best['name']}»."
    return f"Предпочтителен вариант «{best['name']}», оценка средняя: решение принимает руководитель."


def explain(rating, weights, fired, facts):
    best = rating[0]
    lines = [
        "Расчёт лидера: "
        + " + ".join(
            f"{avg:.2f}×{w / 100:.2f}" for avg, w in zip(best["averages"], weights)
        )
        + f" = {best['total']:.2f}"
    ]
    lines += [f"{code}: ЕСЛИ {why}, ТО {then}." for code, why, then in fired]
    if facts["cancelled"] is None:
        lines.append(
            f"Данные центра не учтены: за {STATS_DAYS} дней записей {facts['visits']}, нужно минимум {MIN_VISITS}."
        )
    else:
        lines.append(
            f"Факты из базы за {STATS_DAYS} дней: записей {facts['visits']}, "
            f"отмен {facts['cancelled']:.0%}, пик загрузки в {facts['peak_hour']}:00 — {facts['peak']:.0%}."
        )
    return "\n".join(lines)


class ExpertService:
    """Проверяет роль, считает результат и передаёт его на сохранение."""

    ROLES = ("registry", "employee")

    def __init__(self, auth):
        self.auth = auth
        self.db = auth.database

    def calculate(self, experts, scores, weights):
        with self.auth._lock:
            user = require_role(self.auth, *self.ROLES)
            if not all(name.strip() for name in experts):
                raise ValidationError("Укажите имя и фамилию каждого эксперта.")
            experts = [validate_name(name) for name in experts]
            if len({name.casefold() for name in experts}) != len(experts):
                raise ValidationError("Имена экспертов должны различаться.")
            if len(experts) != len(scores):
                raise ValidationError("У каждого эксперта должна быть своя таблица.")
            rating = evaluate(scores, weights)
            facts = center_facts(self.db.list_appointments())
            fired = apply_rules(rating, facts)
            text = recommendation(rating, fired)
            details = explain(rating, weights, fired, facts)
            identifier = self.db.save_expert_session(
                user.id, experts, scores, weights, rating, text, details
            )
            return dict(
                id=identifier, rating=rating, recommendation=text, explanation=details
            )

    def history(self):
        require_role(self.auth, *self.ROLES)
        return self.db.list_expert_sessions()
