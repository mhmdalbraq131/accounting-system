import os
import subprocess
import sys
import uuid
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import DateTime, Integer, Numeric, String, create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models.account import Account
from app.models.currency import Currency
from app.models.expense import Expense
from app.models.financial import FinancialAccount
from app.models.party import Party
from app.models.travel import Pilgrim, TravelProgram
from app.models.voucher import Voucher
from app import models  # noqa: F401


BACKEND_DIR = Path(__file__).resolve().parents[1]
OLD_REVISION = "20260925_0012"


@pytest.fixture
def temporary_postgres_url():
    admin_url_value = os.environ.get("ACCOUNTING_TEST_DATABASE_URL")
    if not admin_url_value:
        pytest.skip("Set ACCOUNTING_TEST_DATABASE_URL to run PostgreSQL migration integration tests")

    admin_url = make_url(admin_url_value)
    if not admin_url.drivername.startswith("postgresql"):
        pytest.fail("ACCOUNTING_TEST_DATABASE_URL must use PostgreSQL")

    database_name = f"accounting_schema_test_{uuid.uuid4().hex}"
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as connection:
            connection.exec_driver_sql(f'CREATE DATABASE "{database_name}"')
        target_url = admin_url.set(database=database_name)
        yield target_url.render_as_string(hide_password=False)
    finally:
        with admin_engine.connect() as connection:
            connection.exec_driver_sql(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s",
                (database_name,),
            )
            connection.exec_driver_sql(f'DROP DATABASE IF EXISTS "{database_name}"')
        admin_engine.dispose()


def _upgrade(database_url: str, revision: str) -> None:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = database_url
    environment.setdefault("SECRET_KEY", "test-only-secret-key-not-for-production")
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", revision],
        cwd=BACKEND_DIR,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )


def _assert_model_columns(engine) -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert set(Base.metadata.tables) <= tables
    for table_name, table in Base.metadata.tables.items():
        actual_columns = {column["name"] for column in inspector.get_columns(table_name)}
        assert {column.name for column in table.columns} <= actual_columns, table_name

    columns = {
        table_name: {column["name"]: column for column in inspector.get_columns(table_name)}
        for table_name in (
            "expenses",
            "financial_accounts",
            "parties",
            "pilgrims",
            "travel_programs",
            "vouchers",
        )
    }
    expected_types = {
        ("expenses", "posted_at"): DateTime,
        ("financial_accounts", "currency_id"): Integer,
        ("parties", "account_id"): Integer,
        ("parties", "code"): String,
        ("parties", "email"): String,
        ("parties", "notes"): String,
        ("pilgrims", "branch_id"): Integer,
        ("travel_programs", "branch_id"): Integer,
        ("vouchers", "base_amount"): Numeric,
        ("vouchers", "beneficiary_name"): String,
        ("vouchers", "currency_id"): Integer,
        ("vouchers", "exchange_rate"): Numeric,
    }
    for (table_name, column_name), expected_type in expected_types.items():
        column = columns[table_name][column_name]
        assert isinstance(column["type"], expected_type)
        assert column["nullable"], f"{table_name}.{column_name} must remain nullable"

    assert columns["parties"]["code"]["type"].length == 40
    assert columns["parties"]["email"]["type"].length == 200
    assert columns["parties"]["notes"]["type"].length == 500
    assert columns["vouchers"]["beneficiary_name"]["type"].length == 200
    assert (columns["vouchers"]["base_amount"]["type"].precision,
            columns["vouchers"]["base_amount"]["type"].scale) == (20, 2)
    assert (columns["vouchers"]["exchange_rate"]["type"].precision,
            columns["vouchers"]["exchange_rate"]["type"].scale) == (20, 8)

    indexes = {
        table_name: {index["name"]: index for index in inspector.get_indexes(table_name)}
        for table_name in (
            "financial_accounts",
            "parties",
            "pilgrims",
            "travel_programs",
            "vouchers",
        )
    }
    for table_name, index_name, unique in (
        ("financial_accounts", "ix_financial_accounts_currency_id", False),
        ("financial_accounts", "ix_financial_accounts_ledger_account_id", False),
        ("parties", "ix_parties_account_id", False),
        ("parties", "ix_parties_code", True),
        ("parties", "ix_parties_name", False),
        ("parties", "ix_parties_party_type", False),
        ("pilgrims", "ix_pilgrims_branch_id", False),
        ("travel_programs", "ix_travel_programs_branch_id", False),
        ("vouchers", "ix_vouchers_currency_id", False),
        ("vouchers", "ix_vouchers_linked_service_type", False),
        ("vouchers", "ix_vouchers_linked_service_id", False),
    ):
        assert indexes[table_name][index_name]["unique"] is unique

    foreign_keys = {
        table_name: {
            (tuple(key["constrained_columns"]), key["referred_table"], tuple(key["referred_columns"]))
            for key in inspector.get_foreign_keys(table_name)
        }
        for table_name in ("pilgrims", "travel_programs", "vouchers")
    }
    assert (("branch_id",), "branches", ("id",)) in foreign_keys["pilgrims"]
    assert (("branch_id",), "branches", ("id",)) in foreign_keys["travel_programs"]
    assert (("currency_id",), "currencies", ("id",)) in foreign_keys["vouchers"]


def _assert_crud_and_preserved_rows(engine, legacy_ids: tuple[int, int, int] | None = None) -> None:
    with Session(engine) as session:
        account = Account(code="TST-1000", name_ar="حساب اختبار", account_type="asset")
        currency = Currency(code="TST", name_ar="عملة اختبار", symbol="T")
        session.add_all([account, currency])
        session.flush()

        if legacy_ids:
            party = session.get(Party, legacy_ids[0])
            program = session.get(TravelProgram, legacy_ids[1])
            pilgrim = session.get(Pilgrim, legacy_ids[2])
            assert party is not None and party.name == "سجل قديم"
            assert program is not None and program.code == "OLD-TRIP"
            assert pilgrim is not None and pilgrim.full_name == "حاج قديم"
            assert party.code is None and party.account_id is None
            assert program.branch_id is None and pilgrim.branch_id is None
            party.name = "سجل قديم معدل"
            program.name_ar = "برنامج قديم معدل"
            pilgrim.phone = "700000001"

        party = Party(
            name="طرف جديد",
            party_type="customer",
            code="TST-PARTY",
            email="test@example.invalid",
            notes="ملاحظة اختبار",
            account_id=account.id,
        )
        program = TravelProgram(
            code="TST-TRIP",
            name_ar="برنامج اختبار",
            program_type="umrah",
            capacity=10,
            sale_price=Decimal("100.00"),
            supplier_cost=Decimal("50.00"),
        )
        session.add_all([party, program])
        session.flush()

        pilgrim = Pilgrim(full_name="حاج اختبار", customer_id=party.id)
        financial_account = FinancialAccount(
            name="صندوق اختبار",
            account_type="cashbox",
            ledger_account_id=account.id,
            currency_id=currency.id,
        )
        voucher = Voucher(
            voucher_number="TST-VOUCHER",
            voucher_type="receipt",
            voucher_date=date(2026, 1, 1),
            description="سند اختبار",
            beneficiary_name="مستفيد اختبار",
            amount=Decimal("10.00"),
            currency_id=currency.id,
            exchange_rate=Decimal("1.25000000"),
            base_amount=Decimal("12.50"),
        )
        expense = Expense(
            expense_number="TST-EXPENSE",
            expense_date=date(2026, 1, 1),
            category="اختبار",
            description="مصروف اختبار",
            amount=Decimal("5.00"),
            posted_at=datetime(2026, 1, 2),
        )
        session.add_all([pilgrim, financial_account, voucher, expense])
        session.commit()

        party.email = "updated@example.invalid"
        program.capacity = 12
        pilgrim.branch_id = None
        financial_account.currency_id = currency.id
        voucher.exchange_rate = Decimal("1.50000000")
        expense.posted_at = datetime(2026, 1, 3)
        session.commit()

        session.expire_all()
        assert session.get(Party, party.id).email == "updated@example.invalid"
        assert session.get(TravelProgram, program.id).capacity == 12
        assert session.get(Pilgrim, pilgrim.id).full_name == "حاج اختبار"
        assert session.get(FinancialAccount, financial_account.id).currency_id == currency.id
        assert session.get(Voucher, voucher.id).exchange_rate == Decimal("1.50000000")
        assert session.get(Expense, expense.id).posted_at == datetime(2026, 1, 3)

        if legacy_ids:
            assert session.get(Party, legacy_ids[0]).name == "سجل قديم معدل"
            assert session.get(TravelProgram, legacy_ids[1]).name_ar == "برنامج قديم معدل"
            assert session.get(Pilgrim, legacy_ids[2]).phone == "700000001"


def test_upgrade_legacy_database_preserves_rows_and_supports_crud(temporary_postgres_url):
    _upgrade(temporary_postgres_url, OLD_REVISION)
    engine = create_engine(temporary_postgres_url)
    try:
        with engine.begin() as connection:
            party_id = connection.execute(
                text(
                    "INSERT INTO parties (name, party_type, is_active) "
                    "VALUES ('سجل قديم', 'customer', true) RETURNING id"
                )
            ).scalar_one()
            program_id = connection.execute(
                text(
                    "INSERT INTO travel_programs "
                    "(code, name_ar, program_type, capacity, sale_price, supplier_cost, is_active) "
                    "VALUES ('OLD-TRIP', 'برنامج قديم', 'umrah', 4, 10, 5, true) RETURNING id"
                )
            ).scalar_one()
            pilgrim_id = connection.execute(
                text(
                    "INSERT INTO pilgrims (customer_id, full_name, visa_status, created_at) "
                    "VALUES (:party_id, 'حاج قديم', 'pending', CURRENT_TIMESTAMP) RETURNING id"
                ),
                {"party_id": party_id},
            ).scalar_one()

        _upgrade(temporary_postgres_url, "head")
        _assert_model_columns(engine)
        _assert_crud_and_preserved_rows(engine, (party_id, program_id, pilgrim_id))
    finally:
        engine.dispose()


def test_fresh_database_matches_models_and_supports_crud(temporary_postgres_url):
    _upgrade(temporary_postgres_url, "head")
    engine = create_engine(temporary_postgres_url)
    try:
        _assert_model_columns(engine)
        _assert_crud_and_preserved_rows(engine)
    finally:
        engine.dispose()


def test_downgrade_preserves_added_schema_and_data(temporary_postgres_url):
    _upgrade(temporary_postgres_url, "head")
    engine = create_engine(temporary_postgres_url)
    try:
        with Session(engine) as session:
            party = Party(name="طرف للتراجع", party_type="customer", code="DOWNGRADE-TEST")
            session.add(party)
            session.commit()
            party_id = party.id

        environment = os.environ.copy()
        environment["DATABASE_URL"] = temporary_postgres_url
        subprocess.run(
            [sys.executable, "-m", "alembic", "downgrade", OLD_REVISION],
            cwd=BACKEND_DIR,
            env=environment,
            check=True,
            capture_output=True,
            text=True,
        )
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT code FROM parties WHERE id = :party_id"),
                {"party_id": party_id},
            ).scalar_one() == "DOWNGRADE-TEST"

        _upgrade(temporary_postgres_url, "head")
        _assert_model_columns(engine)
    finally:
        engine.dispose()


def test_schema_readiness_validator_accepts_current_revision(temporary_postgres_url):
    _upgrade(temporary_postgres_url, "head")
    environment = os.environ.copy()
    environment["DATABASE_URL"] = temporary_postgres_url
    environment.setdefault("SECRET_KEY", "test-only-secret-key-not-for-production")
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from fastapi.testclient import TestClient; from app.main import app; "
            "response = TestClient(app).get('/ready'); assert response.status_code == 200, response.text",
        ],
        cwd=BACKEND_DIR,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
