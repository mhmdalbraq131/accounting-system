from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Connection

from app import models  # noqa: F401
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models.account import Account


def validate_database_migrations(connection: Connection) -> None:
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    expected_revisions = set(ScriptDirectory.from_config(config).get_heads())
    if not inspect(connection).has_table("alembic_version"):
        raise RuntimeError("Alembic version table is missing")

    applied_revisions = set(connection.execute(text("SELECT version_num FROM alembic_version")).scalars())
    if applied_revisions != expected_revisions:
        raise RuntimeError(
            f"Database migrations are not current: expected {sorted(expected_revisions)}, "
            f"found {sorted(applied_revisions)}"
        )


def validate_database_schema() -> None:
    with engine.connect() as connection:
        validate_database_migrations(connection)
        inspector = inspect(connection)
        existing_tables = set(inspector.get_table_names())
        missing_tables = set(Base.metadata.tables) - existing_tables
        missing_columns = {
            table_name: {column.name for column in table.columns} - {
                column["name"] for column in inspector.get_columns(table_name)
            }
            for table_name, table in Base.metadata.tables.items()
            if table_name in existing_tables
        }
        missing_columns = {table: columns for table, columns in missing_columns.items() if columns}
        if missing_tables or missing_columns:
            raise RuntimeError(
                f"Database schema does not match the models: missing tables={sorted(missing_tables)}, "
                f"missing columns={missing_columns}"
            )


def ensure_schema_compatibility() -> None:
    """Verify Alembic has prepared the schema before seeding standard accounts."""
    validate_database_schema()
    _ensure_default_chart_of_accounts()


def _ensure_default_chart_of_accounts() -> None:
    """
    Create the minimum standard chart without touching existing accounts.
    The chart follows the five standard financial-statement classifications;
    cost_of_service remains a dedicated system subtype of expenses.
    """
    defaults = [
        ("1000", "الأصول", "asset", None),
        ("1100", "النقدية والحسابات المالية", "asset", "1000"),
        ("1200", "العملاء والوكلاء", "asset", "1000"),
        ("1300", "الأصول الأخرى", "asset", "1000"),
        ("2000", "الخصوم", "liability", None),
        ("2100", "الموردون والدائنون", "liability", "2000"),
        ("2200", "الخصوم الأخرى", "liability", "2000"),
        ("3000", "حقوق الملكية", "equity", None),
        ("3100", "رأس المال", "equity", "3000"),
        ("3200", "الأرباح المحتجزة", "equity", "3000"),
        ("4000", "الإيرادات", "revenue", None),
        ("4100", "إيرادات الحج والعمرة", "revenue", "4000"),
        ("4200", "إيرادات الطيران", "revenue", "4000"),
        ("4300", "إيرادات الباصات", "revenue", "4000"),
        ("4400", "إيرادات الزيارات", "revenue", "4000"),
        ("4500", "إيرادات فيز العمل", "revenue", "4000"),
        ("5000", "المصروفات والتكاليف", "expense", None),
        ("5100", "تكلفة الخدمات", "cost_of_service", "5000"),
        ("5200", "المصروفات التشغيلية", "expense", "5000"),
    ]
    with SessionLocal() as db:
        by_code = {a.code: a for a in db.scalars(select(Account)).all()}
        for code, name, account_type, parent_code in defaults:
            if code in by_code:
                continue
            parent_id = by_code[parent_code].id if parent_code else None
            account = Account(
                code=code,
                name_ar=name,
                account_type=account_type,
                parent_id=parent_id,
                branch_id=None,
            )
            db.add(account)
            db.flush()
            by_code[code] = account
        db.commit()
