from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, EmailStr, Field, SecretStr, StringConstraints, field_validator
from ..models.enums import UserRole
from .common import ORMModel


class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class TokenRefresh(BaseModel):
    refresh_token: str


class UserRead(ORMModel):
    id: int
    email: EmailStr
    full_name: str
    role: UserRole
    department_id: int | None = None
    is_active: bool
    created_at: datetime


class UserCreate(BaseModel):
    email: EmailStr
    password: str
    full_name: str
    role: UserRole = UserRole.viewer
    department_id: int | None = None


class UserRoleUpdate(BaseModel):
    role: UserRole


class InviteCreate(BaseModel):
    email: Annotated[EmailStr, Field(max_length=255)]


class InviteRead(BaseModel):
    code: str
    expires_at: datetime


class Registration(BaseModel):
    code: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    password: Annotated[SecretStr, Field(min_length=12, max_length=72)]

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: SecretStr) -> SecretStr:
        password = value.get_secret_value()
        if len(password.encode("utf-8")) > 72 or "\x00" in password:
            raise ValueError("Пароль должен занимать до 72 байт и не содержать нулевой символ")
        return value
