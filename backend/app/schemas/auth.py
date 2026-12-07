from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr, Field, SecretStr, StrictBool, StringConstraints
from ..models.enums import UserRole
from .common import ORMModel


def validate_password(value: SecretStr) -> SecretStr:
    password = value.get_secret_value()
    if len(password.encode("utf-8")) > 72 or "\x00" in password:
        raise ValueError("Пароль должен занимать до 72 байт и не содержать нулевой символ")
    return value


NewPassword = Annotated[SecretStr, Field(min_length=12, max_length=72), AfterValidator(validate_password)]
AccountEmail = Annotated[EmailStr, Field(max_length=255)]
AccountName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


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


class CurrentUserRead(UserRead):
    showcase: bool = False


class UserCreate(BaseModel):
    email: AccountEmail
    password: NewPassword
    full_name: AccountName
    role: UserRole = UserRole.viewer
    department_id: int | None = None


class UserRoleUpdate(BaseModel):
    role: UserRole


class UserAccessUpdate(BaseModel):
    is_active: StrictBool


class InviteCreate(BaseModel):
    email: AccountEmail


class InviteRead(BaseModel):
    code: str
    expires_at: datetime


class Registration(BaseModel):
    code: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]
    full_name: AccountName
    password: NewPassword
