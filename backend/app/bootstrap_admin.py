"""Create the first administrator on an empty production installation."""
from argparse import ArgumentParser
from getpass import getpass

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .core.config import DEMO_ADMIN_EMAIL, settings
from .core.database import SessionLocal
from .core.security import hash_password
from .models import User, UserRole
from .schemas.auth import UserCreate
from .services.deployment import active_admin_exists, validate_production_secrets


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("email")
    args = parser.parse_args()
    if settings.deployment_mode != "production":
        parser.error("Set DEPLOYMENT_MODE=production before provisioning an administrator")
    validate_production_secrets(settings)

    password = getpass("New admin password: ")
    if password != getpass("Confirm password: "):
        parser.error("The passwords differ")
    try:
        account = UserCreate(email=args.email, full_name="Администратор системы", password=password, role=UserRole.admin)
    except ValidationError:
        parser.error("Use a valid email and a password of at least 12 characters and at most 72 bytes")
    email = account.email.lower()
    if email == DEMO_ADMIN_EMAIL:
        parser.error("Use an email other than the demo account")

    try:
        with SessionLocal.begin() as db:
            if active_admin_exists(db):
                parser.error("An active administrator already exists")
            existing = db.scalar(select(User.id).where(func.lower(User.email) == email).limit(1))
            if existing is not None:
                parser.error("This email already belongs to an account")
            db.add(User(
                email=email, full_name=account.full_name, role=account.role,
                hashed_password=hash_password(account.password.get_secret_value()), is_active=True,
            ))
    except IntegrityError:
        parser.error("This email already belongs to an account")
    print("Administrator created.")


if __name__ == "__main__":
    main()
