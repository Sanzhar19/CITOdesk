"""Экспертная оценка: расчёт, правила и сохранение в SQL Server."""

import os
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace

from citodesk.config import DatabaseConfig
from citodesk.database import Database
from citodesk.errors import ValidationError
from citodesk.expert import (
    ALTERNATIVES,
    CRITERIA,
    ExpertService,
    apply_rules,
    center_facts,
    evaluate,
    recommendation,
)
from citodesk.security import hash_password
from citodesk.services import AuthService

WEIGHTS = [35, 25, 15, 25]
NO_FACTS = dict(visits=0, cancelled=None, peak=None, peak_hour=None)


def same(a, b, c, experts=3):
    """Все эксперты ставят варианту один и тот же балл по всем критериям."""
    return [[[a] * 4, [b] * 4, [c] * 4] for _ in range(experts)]


def codes(rating, facts=NO_FACTS):
    return {code for code, _, _ in apply_rules(rating, facts)}


class ExpertMathTests(unittest.TestCase):
    def test_weighted_average_matches_manual_calculation(self):
        scores = same(5, 5, 5)
        scores[0][0] = [8, 6, 4, 10]
        scores[1][0] = [6, 6, 7, 7]
        scores[2][0] = [7, 9, 4, 7]
        # Средние 7; 7; 5; 8 → 7×0,35 + 7×0,25 + 5×0,15 + 8×0,25 = 6,95
        best = evaluate(scores, WEIGHTS)[0]
        self.assertEqual(best["name"], ALTERNATIVES[0])
        self.assertEqual(best["averages"], [7, 7, 5, 8])
        self.assertAlmostEqual(best["total"], 6.95)

    def test_weights_change_the_winner(self):
        scores = [[[10, 1, 1, 1], [1, 10, 1, 1], [1, 1, 1, 1]] for _ in range(3)]
        self.assertEqual(evaluate(scores, [70, 10, 10, 10])[0]["name"], ALTERNATIVES[0])
        self.assertEqual(evaluate(scores, [10, 70, 10, 10])[0]["name"], ALTERNATIVES[1])

    def test_wrong_input_is_rejected(self):
        for scores, weights in [
            (same(5, 5, 5, experts=2), WEIGHTS),
            (same(0, 5, 5), WEIGHTS),
            (same(11, 5, 5), WEIGHTS),
            (same(5, 5, 5), [35, 25, 15, 20]),
            (same(5, 5, 5), [-10, 50, 35, 25]),
        ]:
            with self.assertRaises(ValidationError):
                evaluate(scores, weights)

    def test_each_rule_fires_on_its_condition(self):
        self.assertEqual(codes(evaluate(same(9, 5, 5), WEIGHTS)), {"П1"})
        self.assertEqual(codes(evaluate(same(8, 8, 5), WEIGHTS)), {"П2"})
        self.assertEqual(codes(evaluate(same(4, 2, 2), WEIGHTS)), {"П3", "П4"})
        split = same(9, 3, 3)
        split[0][0] = [5] * 4
        self.assertIn("П5", codes(evaluate(split, WEIGHTS)))
        facts = dict(visits=50, cancelled=0.2, peak=0.8, peak_hour=10)
        fired = codes(evaluate(same(9, 5, 5), WEIGHTS), facts)
        self.assertEqual(fired, {"П1", "П6", "П7"})

    def test_recommendation_is_cautious_for_low_scores(self):
        rating = evaluate(same(4, 2, 2), WEIGHTS)
        self.assertIn(
            "доработать", recommendation(rating, apply_rules(rating, NO_FACTS))
        )

    def test_facts_need_enough_past_visits(self):
        now = datetime(2026, 12, 23, 12)

        def visits(count):
            return [
                SimpleNamespace(
                    doctor_id=1,
                    starts_at=now - timedelta(days=i + 1, hours=2),
                    status="cancelled" if i % 4 == 0 else "completed",
                )
                for i in range(count)
            ]

        self.assertIsNone(center_facts(visits(5), now)["cancelled"])
        self.assertAlmostEqual(center_facts(visits(40), now)["cancelled"], 0.25)


@unittest.skipUnless(
    os.getenv("CITODESK_FINAL_DB_TESTS") == "1", "Требуется отдельная SQL-база *_test"
)
class ExpertSQLTests(unittest.TestCase):
    def setUp(self):
        name = os.getenv("CITODESK_TEST_DATABASE", "")
        if not name.endswith("_test"):
            raise RuntimeError("Используйте отдельную базу *_test")
        self.db = Database(replace(DatabaseConfig.from_environment(), database=name))
        if not any(u.is_admin for u in self.db.list_users()):
            self.db.create_initial_admin(
                "Тестовый Администратор",
                "admin@clinic.test",
                *hash_password("TestPassword123"),
            )
        auth = AuthService(self.db)
        auth.login("admin@clinic.test", "TestPassword123")
        self.service = ExpertService(auth)

    def count(self, table, session):
        return self.db._query_one(
            f"SELECT COUNT(*) n FROM dbo.{table} WHERE session_id=?", (session,)
        )["n"]

    def test_everything_is_saved_and_visible_in_history(self):
        result = self.service.calculate(
            ["Эксперт Один", "Эксперт Два", "Эксперт Три"], same(9, 5, 4), WEIGHTS
        )
        session = result["id"]
        self.assertEqual(self.count("expert_criteria", session), len(CRITERIA))
        self.assertEqual(self.count("expert_scores", session), 3 * 3 * 4)
        self.assertEqual(self.count("expert_results", session), 3)
        saved = self.service.history()[0]
        self.assertEqual(saved["id"], session)
        self.assertEqual(saved["alternative"], ALTERNATIVES[0])
        self.assertEqual(float(saved["total"]), 9.0)

    def test_same_expert_twice_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.service.calculate(
                ["Эксперт Один", "эксперт один", "Эксперт Три"],
                same(9, 5, 4),
                WEIGHTS,
            )


if __name__ == "__main__":
    unittest.main()
