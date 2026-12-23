"""Первоначальная настройка администратором системы: python -m tools.create_admin."""

from getpass import getpass

from citodesk.config import DatabaseConfig
from citodesk.database import Database
from citodesk.errors import AppError
from citodesk.security import hash_password
from citodesk.validation import validate_email, validate_name, validate_password


def main() -> int:
    print("Первоначальная настройка администратора CITOdesk.")
    print("Команда предназначена для оператора сервера и выполняется один раз.")
    try:
        name = validate_name(input("Имя и фамилия администратора: "))
        email = validate_email(input("Электронная почта: "))
        password = getpass("Пароль: ")
        confirmation = getpass("Повторите пароль: ")
        validate_password(password, confirmation)
        digest, salt, iterations = hash_password(password)
        user = Database(DatabaseConfig.from_environment()).create_initial_admin(
            name, email, digest, salt, iterations, password_display=password
        )
    except (EOFError, KeyboardInterrupt):
        print("\nНастройка отменена.")
        return 1
    except AppError as error:
        print(f"Ошибка: {error}")
        return 1
    print(f"Администратор {user.email} создан. Войдите с этими данными в приложение.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
