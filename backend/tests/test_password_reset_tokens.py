import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-not-for-production")

from app.api.auth import ResetPasswordRequest, _token_digest, reset_password
from app.auth import hash_password, verify_password
from app.db.base import Base
from app.models.audit_log import AuditLog
from app.models.password_reset_token import PasswordResetToken
from app.models.user import User


@pytest.fixture
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[User.__table__, PasswordResetToken.__table__, AuditLog.__table__],
    )
    with Session(engine) as session:
        yield session
    engine.dispose()


def _seed_token(db: Session, *, expires_at: datetime | None = None) -> tuple[User, str]:
    user = User(
        username="reset-test",
        full_name="Reset Test",
        password_hash=hash_password("OriginalPass123"),
        email="reset@example.invalid",
        is_active=True,
    )
    raw_token = "test-reset-token-that-is-long-and-random"
    db.add(user)
    db.flush()
    db.add(
        PasswordResetToken(
            token_hash=_token_digest(raw_token),
            user_id=user.id,
            expires_at=expires_at or datetime.now(timezone.utc) + timedelta(minutes=30),
        )
    )
    db.commit()
    stored_hash = db.query(PasswordResetToken).filter_by(user_id=user.id).one().token_hash
    assert stored_hash == _token_digest(raw_token)
    assert stored_hash != raw_token
    return user, raw_token


def test_password_reset_token_can_only_be_used_once(db: Session) -> None:
    user, token = _seed_token(db)

    result = reset_password(
        ResetPasswordRequest(token=token, new_password="NewSecurePass123"),
        db,
    )
    assert result == {"detail": "تم تغيير كلمة المرور بنجاح"}
    db.refresh(user)
    assert verify_password("NewSecurePass123", user.password_hash)

    with pytest.raises(HTTPException) as error:
        reset_password(
            ResetPasswordRequest(token=token, new_password="AnotherSecurePass123"),
            db,
        )
    assert error.value.status_code == 400
    db.refresh(user)
    assert verify_password("NewSecurePass123", user.password_hash)


def test_expired_password_reset_token_is_rejected(db: Session) -> None:
    _, token = _seed_token(db, expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))

    with pytest.raises(HTTPException) as error:
        reset_password(
            ResetPasswordRequest(token=token, new_password="NewSecurePass123"),
            db,
        )
    assert error.value.status_code == 400


def test_unknown_password_reset_token_is_rejected(db: Session) -> None:
    with pytest.raises(HTTPException) as error:
        reset_password(
            ResetPasswordRequest(
                token="not-a-valid-reset-token-with-enough-length",
                new_password="NewSecurePass123",
            ),
            db,
        )
    assert error.value.status_code == 400
