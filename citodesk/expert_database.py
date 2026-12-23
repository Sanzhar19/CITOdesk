"""SQL экспертной оценки: сессия, веса критериев, баллы экспертов и рейтинг."""


class ExpertRepository:
    def save_expert_session(
        self, user_id, experts, scores, weights, rating, recommendation, explanation
    ):
        """Всё сохраняется одной транзакцией: либо вся оценка, либо ничего."""
        # Импорт здесь, чтобы не создавать цикл database → expert → operations.
        from citodesk.expert import ALTERNATIVES, CRITERIA

        with self.connection() as connection:
            cursor = connection.cursor()
            try:
                cursor.execute(
                    "INSERT INTO dbo.expert_sessions(user_id,recommendation,explanation) OUTPUT INSERTED.id VALUES(?,?,?)",
                    user_id,
                    recommendation,
                    explanation,
                )
                session = cursor.fetchone()[0]
                for (criterion, _), weight in zip(CRITERIA, weights):
                    cursor.execute(
                        "INSERT INTO dbo.expert_criteria(session_id,criterion,weight) VALUES(?,?,?)",
                        session,
                        criterion,
                        weight,
                    )
                for expert, sheet in zip(experts, scores):
                    for alternative, line in zip(ALTERNATIVES, sheet):
                        for (criterion, _), score in zip(CRITERIA, line):
                            cursor.execute(
                                "INSERT INTO dbo.expert_scores(session_id,expert,alternative,criterion,score) VALUES(?,?,?,?,?)",
                                session,
                                expert,
                                alternative,
                                criterion,
                                score,
                            )
                for item in rating:
                    cursor.execute(
                        "INSERT INTO dbo.expert_results(session_id,alternative,place,total) VALUES(?,?,?,?)",
                        session,
                        item["name"],
                        item["place"],
                        round(item["total"], 4),
                    )
                self.audit_in(
                    cursor,
                    user_id,
                    "expert_evaluation",
                    f"Оценка #{session}: {recommendation}",
                )
                return session
            finally:
                cursor.close()

    def list_expert_sessions(self):
        return self._query_all(
            """SELECT TOP (50) s.id,s.created_at,u.name user_name,r.alternative,r.total,
            s.recommendation,s.explanation FROM dbo.expert_sessions s
            JOIN dbo.users u ON u.id=s.user_id
            JOIN dbo.expert_results r ON r.session_id=s.id AND r.place=1
            ORDER BY s.id DESC"""
        )
