from datetime import datetime, timedelta, timezone
import smtplib
from email.message import EmailMessage

from fastapi import APIRouter, Depends, HTTPException
from jose import JWTError, jwt
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import create_access_token, get_current_user, user_permission_codes, user_role_names, verify_password
from app.core.config import settings
from app.db.session import get_db
from app.models.audit_log import AuditLog
from app.models.user import User
from app.auth import hash_password

router = APIRouter(prefix="/auth", tags=["المصادقة"])


class LoginRequest(BaseModel):
    username: str
    password: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=12, max_length=72)


@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    user = db.scalar(select(User).where(User.username == payload.username))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="اسم المستخدم أو كلمة المرور غير صحيحة")
    return {"access_token": create_access_token(user.id), "token_type": "bearer"}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    user = db.scalar(select(User).where(User.email == str(payload.email), User.is_active.is_(True)))
    if user and settings.smtp_host and settings.smtp_from_email:
        now = datetime.now(timezone.utc)
        token = jwt.encode(
            {"sub": str(user.id), "purpose": "password_reset", "iat": now, "exp": now + timedelta(minutes=30)},
            settings.secret_key,
            algorithm=settings.jwt_algorithm,
        )
        base_url = settings.password_reset_base_url.rstrip("/")
        reset_url = f"{base_url}/?reset_token={token}"
        message = EmailMessage()
        message["Subject"] = "إعادة تعيين كلمة مرور نظام المحاسبة"
        message["From"] = settings.smtp_from_email
        message["To"] = str(payload.email)
        message.set_content(
            "تم طلب إعادة تعيين كلمة مرور حسابك. افتح الرابط خلال 30 دقيقة:\n"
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
            raise HTTPException(status_code=503, detail="تعذر إرسال بريد إعادة التعيين حاليًا")
    return {"detail": "إذا كان البريد مسجلًا، فستصلك تعليمات إعادة التعيين"}


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        claims = jwt.decode(payload.token, settings.secret_key, algorithms=[settings.jwt_algorithm])
        if claims.get("purpose") != "password_reset":
            raise JWTError("Invalid purpose")
        user_id = int(claims["sub"])
    except (JWTError, KeyError, ValueError):
        raise HTTPException(status_code=400, detail="رابط إعادة التعيين غير صالح أو انتهت صلاحيته")
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=400, detail="رابط إعادة التعيين غير صالح")
    user.password_hash = hash_password(payload.new_password)
    db.add(AuditLog(user_id=user.id, action="password_reset", entity_type="user", entity_id=user.id))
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
