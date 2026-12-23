"""Groq Chat Completions. Только текст вопроса и справка о программе."""

from dataclasses import dataclass, field
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv

from citodesk.config import PROJECT_ROOT
from citodesk.errors import AIError, ValidationError

HELP_CONTEXT = """Ты помощник по настольной программе CITOdesk. Отвечай кратко по-русски.
Доступны вход по электронной почте и паролю, подтверждение почты кодом, личный профиль.
В профиле кнопка «Редактировать профиль» позволяет изменить имя, телефон, должность, отделение.
Администратор видит «Администрирование» и создаёт сотрудников.
В разделе «Пациенты» доступны поиск по ФИО, ИИН, телефону, фильтр страховки, добавление, карточка, изменение и удаление без истории приёмов.
В разделе «Запись на приём» кнопка «+ Записать пациента» открывает форму: пациент и врач выбираются из списков, затем дата и свободное время; доступны свободные слоты, изменение, отмена и завершение приёма.
Администратор добавляет врачей кнопкой «+ Врач». Приёмы по 30 минут с понедельника по пятницу с 09:00 до 18:00, суббота и воскресенье выходные, перерыв 13:00–14:00.
В «Услугах и аптеке» ведутся каталог, склад и чеки завершённых приёмов. Страховой остаток и склад списываются вместе, повторная оплата запрещена; возврат делает администратор.
В «Отчётах» доступны период, выручка и график, CSV/HTML/PDF, отправка отчёта по почте. В «Истории» сотрудник видит свои операции.
В «Подборе записи» сравниваются свободные слоты по ожиданию, ориентиру цены консультации и удобству; локальная статистическая модель оценивает загрузку. При недостатке истории прогноз ограничен.
В «Экспертной оценке» три эксперта ставят баллы вариантам улучшения центра, программа считает рейтинг, показывает правила и сохраняет историю.
В профиле есть смена пароля, на входе — восстановление по коду на подтверждённую почту.
У тебя нет доступа к базе, картам пациентов, паролям или расписанию. Не выдумывай записи.
Не назначай лечение, не диагностируй и не оценивай срочность симптомов.
Помогай только с использованием приложения и общими организационными вопросами.
Если вопрос требует фактических данных клиники, объясни, что доступа к ним нет.
"""


@dataclass(frozen=True)
class AIConfig:
    api_key: str = field(default="", repr=False)
    model: str = "openai/gpt-oss-20b"

    @classmethod
    def from_environment(cls):
        load_dotenv(PROJECT_ROOT / ".env", override=False, encoding="utf-8-sig")
        return cls(
            os.getenv("GROQ_API_KEY", ""), os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
        )


class AIClient:
    def __init__(self, config: AIConfig | None = None):
        self.config = config

    def answer(self, question: str) -> str:
        question = question.strip()
        if not 3 <= len(question) <= 2000:
            raise ValidationError("Введите вопрос длиной от 3 до 2000 символов.")
        config = self.config or AIConfig.from_environment()
        if not config.api_key:
            raise AIError(
                "ИИ ещё не подключён. Добавьте GROQ_API_KEY в .env по инструкции README.md."
            )
        payload = {
            "model": config.model,
            "messages": [
                {"role": "system", "content": HELP_CONTEXT},
                {"role": "user", "content": question},
            ],
            "max_completion_tokens": 1200,
            "temperature": 0.3,
        }
        request = Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {config.api_key}",
                "Content-Type": "application/json",
                "User-Agent": "CITOdesk/0.1",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=30) as response:
                data = json.loads(response.read(1_000_000))
            answer = data["choices"][0]["message"]["content"]
            if not isinstance(answer, str) or not answer.strip():
                raise AIError("ИИ вернул пустой ответ. Повторите вопрос.")
            return answer.strip()
        except HTTPError as error:
            if error.code == 429:
                message = "Достигнут лимит запросов ИИ. Попробуйте позже; ограничения Free plan указаны в кабинете Groq."
            elif error.code in {401, 403}:
                message = "ИИ отклонил доступ. Проверьте ключ, доступность модели и аккаунт Groq."
            else:
                message = "Сервис ИИ временно недоступен или модель не поддерживается. Повторите позже и проверьте GROQ_MODEL."
            raise AIError(message) from error
        except (
            URLError,
            OSError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
        ) as error:
            raise AIError(
                "Не удалось получить ответ ИИ. Проверьте интернет и повторите запрос."
            ) from error
