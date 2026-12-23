"""Отправка кодов через SMTP; пароль и код не записываются в журнал."""

from dataclasses import dataclass, field
from email.message import EmailMessage
import os
import smtplib
import ssl

from dotenv import load_dotenv

from citodesk.config import PROJECT_ROOT
from citodesk.errors import EmailError
from citodesk.validation import validate_email


@dataclass(frozen=True)
class MailConfig:
    host: str = ""
    port: int = 587
    security: str = "starttls"
    user: str = ""
    password: str = field(default="", repr=False)
    sender: str = ""

    @classmethod
    def from_environment(cls):
        load_dotenv(PROJECT_ROOT / ".env", override=False, encoding="utf-8-sig")
        try:
            port = int(os.getenv("SMTP_PORT", "587"))
        except ValueError as error:
            raise EmailError("SMTP_PORT должен быть числом.") from error
        return cls(
            os.getenv("SMTP_HOST", ""),
            port,
            os.getenv("SMTP_SECURITY", "starttls").lower(),
            os.getenv("SMTP_USER", ""),
            os.getenv("SMTP_PASSWORD", ""),
            os.getenv("SMTP_FROM", ""),
        )


class MailSender:
    def __init__(self, config: MailConfig | None = None):
        self.config = config

    def validate_config(self) -> MailConfig:
        config = self.config or MailConfig.from_environment()
        if (
            not config.host
            or not config.sender
            or not 1 <= config.port <= 65535
            or config.security not in {"ssl", "starttls"}
        ):
            raise EmailError(
                "Почтовый сервис не настроен. Заполните SMTP_HOST, SMTP_PORT, SMTP_SECURITY и SMTP_FROM в .env."
            )
        validate_email(config.sender)
        if config.user and not config.password:
            raise EmailError(
                "Укажите пароль приложения почтового сервиса в SMTP_PASSWORD."
            )
        return config

    def send_verification(self, recipient: str, code: str):
        config = self.validate_config()
        recipient = validate_email(recipient)
        message = EmailMessage()
        message["Subject"] = "CITOdesk — подтверждение электронной почты"
        message["From"] = config.sender
        message["To"] = recipient
        message.set_content(
            f"Код подтверждения CITOdesk: {code}\n\nКод действует 10 минут. Не сообщайте его другим людям.\nЕсли вы не регистрировались в CITOdesk, проигнорируйте письмо."
        )
        self._deliver(message, config)

    def send_reset(self, recipient, code):
        self.send_text(
            recipient,
            "CITOdesk — восстановление пароля",
            f"Код восстановления: {code}\nКод действует 10 минут. Никому его не сообщайте. Если запрос сделали не вы, проигнорируйте письмо.",
        )

    def send_text(
        self, recipient, subject, body, attachment=None, filename=None, mime="text/csv"
    ):
        config = self.validate_config()
        message = EmailMessage()
        message["From"] = config.sender
        message["To"] = validate_email(recipient)
        message["Subject"] = subject
        message.set_content(body)
        if attachment is not None:
            main, sub = mime.split("/", 1)
            message.add_attachment(
                attachment, maintype=main, subtype=sub, filename=filename
            )
        self._deliver(message, config)

    @staticmethod
    def _deliver(message, config):
        try:
            context = ssl.create_default_context()
            client = (
                smtplib.SMTP_SSL(config.host, config.port, timeout=15, context=context)
                if config.security == "ssl"
                else smtplib.SMTP(config.host, config.port, timeout=15)
            )
            with client:
                if config.security == "starttls":
                    client.ehlo()
                    client.starttls(context=context)
                    client.ehlo()
                if config.user:
                    client.login(config.user, config.password)
                refused = client.send_message(message)
                if refused:
                    raise EmailError(
                        "Почтовый сервис отклонил адрес получателя. Проверьте почту и повторите отправку."
                    )
        except (smtplib.SMTPException, OSError) as error:
            raise EmailError(
                "Не удалось отправить письмо. Проверьте SMTP, интернет и адрес получателя."
            ) from error
