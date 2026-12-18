import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-not-for-production")

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.auth import (
    LOGIN_FAILURE_LIMIT,
    LOGIN_FAILURE_WINDOW,
    LOGIN_LOCK_DURATION,
    _clear_login_failures,
    _login_attempt_key,
    _login_locked_until,
    _record_login_failure,
)
from app.db.base import Base
from app.models.login_attempt import LoginAttempt


def test_login_attempts_trigger_temporary_lockout():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[LoginAttempt.__table__])
    now = datetime.now(timezone.utc)
    key = _login_attempt_key("agency-admin")

    with Session(engine) as db:
        for _ in range(LOGIN_FAILURE_LIMIT - 1):
            _record_login_failure(db, key, now)
        assert _login_locked_until(db, key, now) is None

        _record_login_failure(db, key, now)
        locked_until = _login_locked_until(db, key, now)
        assert locked_until == now + LOGIN_LOCK_DURATION

    engine.dispose()


def test_login_attempt_window_resets_after_fifteen_minutes():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[LoginAttempt.__table__])
    now = datetime.now(timezone.utc)
    key = _login_attempt_key("agency-admin")

    with Session(engine) as db:
        for _ in range(LOGIN_FAILURE_LIMIT):
            _record_login_failure(db, key, now)
        later = now + LOGIN_FAILURE_WINDOW + timedelta(seconds=1)
        _record_login_failure(db, key, later)
        attempt = db.get(LoginAttempt, key)
        assert attempt.failed_attempts == 1
        assert _login_locked_until(db, key, later) is None

    engine.dispose()


def test_successful_login_clears_failed_attempt_record():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[LoginAttempt.__table__])
    now = datetime.now(timezone.utc)
    key = _login_attempt_key("agency-admin")

    with Session(engine) as db:
        _record_login_failure(db, key, now)
        _clear_login_failures(db, key)
        assert db.get(LoginAttempt, key) is None

    engine.dispose()


def test_login_attempt_key_does_not_expose_username():
    assert _login_attempt_key("agency-admin") != "agency-admin"
    assert _login_attempt_key("agency-admin") == _login_attempt_key("AGENCY-ADMIN")
