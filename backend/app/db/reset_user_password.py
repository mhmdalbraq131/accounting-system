import argparse
from getpass import getpass
import os
from pathlib import Path

from sqlalchemy import select


def _load_environment_files() -> None:
    candidates = (
        Path.cwd() / ".env",
        Path(__file__).resolve().parents[3] / ".env",
        Path(__file__).resolve().parents[2] / ".env",
    )
    for env_path in candidates:
        if not env_path.is_file():
            continue
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = (part.strip() for part in line.split("=", 1))
            os.environ.setdefault(key, value)


_load_environment_files()

from app.auth import hash_password
from app.db.session import SessionLocal
from app.models.audit_log import AuditLog
from app.models.user import User


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reset an existing accounting-system user's password without changing other data."
    )
    parser.add_argument(
        "--username",
        default=os.getenv("ACCOUNTING_ADMIN_USER", "admin"),
        help="Existing username to reset (default: ACCOUNTING_ADMIN_USER or admin).",
    )
    args = parser.parse_args()

    password = getpass("New password (minimum 12 characters): ")
    confirmation = getpass("Confirm new password: ")
    if len(password) < 12:
        raise SystemExit("Password must contain at least 12 characters.")
    if len(password.encode("utf-8")) > 72:
        raise SystemExit("Password must be no more than 72 UTF-8 bytes.")
    if password != confirmation:
        raise SystemExit("The passwords do not match.")

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == args.username))
        if user is None:
            raise SystemExit(f"User '{args.username}' was not found; no changes were made.")

        user.password_hash = hash_password(password)
        db.add(
            AuditLog(
                user_id=user.id,
                action="password_reset",
                entity_type="user",
                entity_id=user.id,
            )
        )
        db.commit()

    print(f"Password reset successfully for user '{args.username}'.")


if __name__ == "__main__":
    main()
