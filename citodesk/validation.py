import re

from citodesk.errors import ValidationError

EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$"
)


def validate_email(value: str) -> str:
    value = value.strip().casefold()
    local = value.partition("@")[0]
    if (
        len(value) > 254
        or len(local) > 64
        or not EMAIL_PATTERN.fullmatch(value)
        or local.startswith(".")
        or local.endswith(".")
        or ".." in local
    ):
        raise ValidationError("Укажите корректную почту, например name@example.com.")
    return value


def validate_name(value: str) -> str:
    value = " ".join(value.split())
    if not 2 <= len(value) <= 120:
        raise ValidationError("Имя должно содержать от 2 до 120 символов.")
    if not any(c.isalpha() for c in value):
        raise ValidationError("Имя должно содержать буквы.")
    return value


def validate_password(password: str, confirmation: str) -> None:
    if not 8 <= len(password) <= 128:
        raise ValidationError("Пароль должен содержать от 8 до 128 символов.")
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise ValidationError("Добавьте в пароль хотя бы одну букву и одну цифру.")
    if password != confirmation:
        raise ValidationError("Пароли не совпадают. Проверьте подтверждение пароля.")


def validate_phone(value: str) -> str:
    value = value.strip()
    if (
        len(value) > 40
        or value
        and (
            not re.fullmatch(r"\+?[\d ()-]+", value)
            or not 7 <= sum(c.isdigit() for c in value) <= 15
        )
    ):
        raise ValidationError(
            "Укажите телефон из 7–15 цифр. Можно использовать +, пробелы и скобки."
        )
    return value


def validate_optional_text(value: str, label: str) -> str:
    value = " ".join(value.split())
    if len(value) > 120:
        raise ValidationError(f"Поле «{label}» должно содержать не более 120 символов.")
    return value
