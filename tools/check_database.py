"""Проверка настроенного подключения: python -m tools.check_database."""

from citodesk.config import DatabaseConfig
from citodesk.database import Database
from citodesk.errors import AppError


def main() -> int:
    try:
        Database(DatabaseConfig.from_environment()).check_connection()
    except AppError as error:
        print(f"Ошибка: {error}")
        return 1
    print(
        "SQL Server доступен. Таблицы сотрудников, пациентов, врачей и приёмов готовы."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
