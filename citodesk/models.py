from dataclasses import dataclass


@dataclass(frozen=True)
class User:
    """Данные сотрудника без пароля, соли и хеша."""

    id: int
    name: str
    email: str
    phone: str
    position: str
    department: str
    created_at: str
    role: str = "employee"
    email_verified: bool = False
    doctor_id: int | None = None

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def initials(self) -> str:
        return "".join(part[0] for part in self.name.split()[:2]).upper()
