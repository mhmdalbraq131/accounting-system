from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import logging
import secrets
import smtplib
from email.message import EmailMessage

from fastapi import APIRouter, Depends, HTTPException, Request
from jose import JWTError, jwt
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import case, delete, func, select, update
from sqlalchemy.orm import Session

from app.auth import (
    create_access_token,
    get_current_user,
    hash_password,
    user_permission_codes,
    user_role_names,
    verify_password,
)
from app.core.config import settings
from app.db.session import get_db
from app.models.audit_log import AuditLog
from app.models.login_attempt import LoginAttempt
from app.models.password_reset_token import PasswordResetToken
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["المصادقة"])
logger = logging.getLogger(__name__)


class LoginRequest(BaseModel):
    username: str
    password: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=32, max_length=256)
    new_password: str = Field(min_length=12, max_length=72)


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


LOGIN_FAILURE_LIMIT = 8
LOGIN_FAILURE_WINDOW = timedelta(minutes=15)
LOGIN_LOCK_DURATION = timedelta(minutes=5)


def _login_attempt_key(username: str) -> str:
    normalized = username.strip().casefold()
    return hmac.new(
        settings.secret_key.encode("utf-8"),
        normalized.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _aware_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _login_locked_until(db: Session, key_hash: str, now: datetime) -> datetime | None:
    attempt = db.get(LoginAttempt, key_hash)
    if not attempt or not attempt.locked_until:
        return None
    locked_until = _aware_utc(attempt.locked_until)
    return locked_until if locked_until > now else None


def _record_login_failure(db: Session, key_hash: str, now: datetime) -> None:
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        raise RuntimeError(f"Unsupported database dialect for login throttling: {dialect}")

    window_expired = LoginAttempt.window_started_at <= now - LOGIN_FAILURE_WINDOW
    next_count = case((window_expired, 1), else_=LoginAttempt.failed_attempts + 1)
    next_window = case((window_expired, now), else_=LoginAttempt.window_started_at)
    next_lock = case(
        (window_expired, None),
        (next_count >= LOGIN_FAILURE_LIMIT, now + LOGIN_LOCK_DURATION),
        else_=LoginAttempt.locked_until,
    )
    statement = insert(LoginAttempt).values(
        key_hash=key_hash,
        failed_attempts=1,
        window_started_at=now,
        locked_until=None,
        updated_at=now,
    )
    statement = statement.on_conflict_do_update(
        index_elements=[LoginAttempt.key_hash],
        set_={
            "failed_attempts": next_count,
            "window_started_at": next_window,
            "locked_until": next_lock,
            "updated_at": now,
        },
    )
    db.execute(statement)
    db.commit()


def _clear_login_failures(db: Session, key_hash: str) -> None:
    db.execute(delete(LoginAttempt).where(LoginAttempt.key_hash == key_hash))
    db.commit()


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    now = datetime.now(timezone.utc)
    attempt_key = _login_attempt_key(payload.username)
    locked_until = _login_locked_until(db, attempt_key, now)
    if locked_until:
        retry_after = max(1, int((locked_until - now).total_seconds()) + 1)
        raise HTTPException(
            status_code=429,
            detail="محاولات تسجيل الدخول كثيرة. حاول بعد قليل.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.scalar(select(User).where(User.username == payload.username))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        _record_login_failure(db, attempt_key, now)
        raise HTTPException(status_code=401, detail="اسم المستخدم أو كلمة المرور غير صحيحة")

    _clear_login_failures(db, attempt_key)
    return {"access_token": create_access_token(user.id), "token_type": "bearer"}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    normalized_email = str(payload.email).strip().lower()
    user = db.scalar(
        select(User).where(func.lower(User.email) == normalized_email, User.is_active.is_(True))
    )
    if user and settings.smtp_host and settings.smtp_from_email:
        now = datetime.now(timezone.utc)
        raw_token = secrets.token_urlsafe(32)
        token_hash = _token_digest(raw_token)
        db.execute(delete(PasswordResetToken).where(PasswordResetToken.expires_at <= now))
        db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
        db.add(
            PasswordResetToken(
                token_hash=token_hash,
                user_id=user.id,
                expires_at=now + timedelta(minutes=30),
            )
        )
        # Persist only the digest. The raw token is sent once and is never stored.
        db.commit()

        base_url = settings.password_reset_base_url.rstrip("/")
        reset_url = f"{base_url}/?reset_token={raw_token}"
        message = EmailMessage()
        message["Subject"] = "إعادة تعيين كلمة مرور نظام المحاسبة"
        message["From"] = settings.smtp_from_email
        message["To"] = normalized_email
        message.set_content(
            "تم طلب إعادة تعيين كلمة مرور حسابك. افتح الرابط خلال 30 دقيقة، "
            "وسيعمل الرابط مرة واحدة فقط:\n"
            f"{reset_url}\n\n"
            "إذا لم تطلب ذلك، تجاهل هذه الرسالة."
        )
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                if settings.smtp_use_tls:
                    server.starttls()
                if settings.smtp_username:
                    server.login(settings.smtp_username, settings.smtp_password)
                server.send_message(message)
        except (smtplib.SMTPException, OSError):
            logger.exception("Password reset email delivery failed")
            db.execute(
                delete(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
            )
            db.commit()
            # Keep the response identical for known and unknown email addresses.
            return {"detail": "إذا كان البريد مسجلًا، فستصلك تعليمات إعادة التعيين"}
    return {"detail": "إذا كان البريد مسجلًا، فستصلك تعليمات إعادة التعيين"}


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    now = datetime.now(timezone.utc)
    token_hash = _token_digest(payload.token)

    # Conditional UPDATE is atomic: concurrent requests cannot consume the same token twice.
    user_id = db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
        .values(used_at=now)
        .returning(PasswordResetToken.user_id)
    ).scalar_one_or_none()
    if user_id is None:
        raise HTTPException(status_code=400, detail="رابط إعادة التعيين غير صالح أو انتهت صلاحيته")

    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=400, detail="رابط إعادة التعيين غير صالح")

    user.password_hash = hash_password(payload.new_password)
    db.add(AuditLog(user_id=user.id, action="password_reset", entity_type="user", entity_id=user.id))
    # Token consumption and password change commit together; failures roll both back.
    db.commit()
    return {"detail": "تم تغيير كلمة المرور بنجاح"}


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, object]:
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "branch_id": user.branch_id,
        "is_active": user.is_active,
        "role_names": sorted(user_role_names(user.id, db)),
        "permission_codes": sorted(user_permission_codes(user.id, db)),
    }
