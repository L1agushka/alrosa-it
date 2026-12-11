from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..core.security import hash_password
from ..models.user import RegistrationInvite, User, UserRole
from ..schemas.auth import InviteRead, Registration


class AccountAlreadyExists(Exception):
    pass


class InvalidInvitation(Exception):
    pass


def issue_invitation(db: Session, email: str) -> InviteRead:
    email = email.lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email).limit(1)) is not None:
        raise AccountAlreadyExists

    code = token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=48)
    values = {"token_digest": sha256(code.encode()).hexdigest(), "expires_at": expires_at}
    db.execute(
        insert(RegistrationInvite).values(email=email, **values)
        .on_conflict_do_update(index_elements=[RegistrationInvite.email], set_=values)
    )
    db.commit()
    return InviteRead(code=code, expires_at=expires_at)


def register_account(db: Session, registration: Registration) -> int:
    email = db.scalar(
        delete(RegistrationInvite)
        .where(
            RegistrationInvite.token_digest == sha256(registration.code.encode()).hexdigest(),
            RegistrationInvite.expires_at > func.now(),
        )
        .returning(RegistrationInvite.email)
    )
    if email is None:
        raise InvalidInvitation
    if db.scalar(select(User.id).where(func.lower(User.email) == email).limit(1)) is not None:
        db.commit()
        raise InvalidInvitation

    user_id = db.scalar(
        insert(User).values(
            email=email,
            full_name=registration.full_name,
            hashed_password=hash_password(registration.password.get_secret_value()),
            role=UserRole.viewer,
            is_active=True,
        ).on_conflict_do_nothing(index_elements=[User.email]).returning(User.id)
    )
    db.commit()
    if user_id is None:
        raise InvalidInvitation
    return user_id


def revoke_invitation(db: Session, email: str) -> None:
    db.execute(delete(RegistrationInvite).where(RegistrationInvite.email == email.lower()))
    db.commit()
