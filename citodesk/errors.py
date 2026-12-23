class AppError(Exception):
    """Ожидаемая ошибка с безопасным сообщением для пользователя."""


class ValidationError(AppError):
    pass


class AuthenticationError(AppError):
    pass


class DuplicateEmailError(AppError):
    pass


class SessionRequiredError(AppError):
    pass


class DatabaseError(AppError):
    pass


class PermissionDeniedError(AppError):
    pass


class EmailError(AppError):
    pass


class AIError(AppError):
    pass


class EmailNotVerifiedError(AppError):
    def __init__(self, user):
        super().__init__("Подтвердите электронную почту для входа.")
        self.user = user
