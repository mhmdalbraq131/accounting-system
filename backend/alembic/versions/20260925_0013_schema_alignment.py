"""align legacy database columns with current SQLAlchemy models

Revision ID: 20260925_0013
Revises: 20260925_0012
Create Date: 2026-09-25
"""

from alembic import op
import sqlalchemy as sa

revision = "20260925_0013"
down_revision = "20260925_0012"
branch_labels = None
depends_on = None


def _columns(table_name: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table_name)}


def _indexes(table_name: str) -> set[str]:
    return {index["name"] for index in sa.inspect(op.get_bind()).get_indexes(table_name)}


def _foreign_keys(table_name: str) -> list[dict[str, object]]:
    return sa.inspect(op.get_bind()).get_foreign_keys(table_name)


def _add_column_if_missing(table_name: str, column: sa.Column[object]) -> None:
    if column.name not in _columns(table_name):
        op.add_column(table_name, column)


def _add_index_if_missing(
    table_name: str,
    index_name: str,
    columns: list[str],
    *,
    unique: bool = False,
) -> None:
    if index_name not in _indexes(table_name):
        op.create_index(index_name, table_name, columns, unique=unique)


def _add_foreign_key_if_missing(
    table_name: str,
    name: str,
    columns: list[str],
    referred_table: str,
    referred_columns: list[str],
) -> None:
    for foreign_key in _foreign_keys(table_name):
        if (
            foreign_key["constrained_columns"] == columns
            and foreign_key["referred_table"] == referred_table
            and foreign_key["referred_columns"] == referred_columns
        ):
            return
    op.create_foreign_key(name, table_name, referred_table, columns, referred_columns)


def upgrade() -> None:
    for table_name, column in [
        ("expenses", sa.Column("posted_at", sa.DateTime(), nullable=True)),
        ("financial_accounts", sa.Column("currency_id", sa.Integer(), nullable=True)),
        ("parties", sa.Column("account_id", sa.Integer(), nullable=True)),
        ("parties", sa.Column("code", sa.String(length=40), nullable=True)),
        ("parties", sa.Column("email", sa.String(length=200), nullable=True)),
        ("parties", sa.Column("notes", sa.String(length=500), nullable=True)),
        ("pilgrims", sa.Column("branch_id", sa.Integer(), nullable=True)),
        ("travel_programs", sa.Column("branch_id", sa.Integer(), nullable=True)),
        ("vouchers", sa.Column("base_amount", sa.Numeric(precision=20, scale=2), nullable=True)),
        ("vouchers", sa.Column("beneficiary_name", sa.String(length=200), nullable=True)),
        ("vouchers", sa.Column("currency_id", sa.Integer(), nullable=True)),
        ("vouchers", sa.Column("exchange_rate", sa.Numeric(precision=20, scale=8), nullable=True)),
    ]:
        _add_column_if_missing(table_name, column)

    for table_name, index_name, columns, unique in [
        ("financial_accounts", "ix_financial_accounts_currency_id", ["currency_id"], False),
        ("financial_accounts", "ix_financial_accounts_ledger_account_id", ["ledger_account_id"], False),
        ("parties", "ix_parties_account_id", ["account_id"], False),
        ("parties", "ix_parties_code", ["code"], True),
        ("parties", "ix_parties_name", ["name"], False),
        ("parties", "ix_parties_party_type", ["party_type"], False),
        ("pilgrims", "ix_pilgrims_branch_id", ["branch_id"], False),
        ("travel_programs", "ix_travel_programs_branch_id", ["branch_id"], False),
        ("vouchers", "ix_vouchers_currency_id", ["currency_id"], False),
        ("vouchers", "ix_vouchers_linked_service_type", ["linked_service_type"], False),
        ("vouchers", "ix_vouchers_linked_service_id", ["linked_service_id"], False),
    ]:
        _add_index_if_missing(table_name, index_name, columns, unique=unique)

    _add_foreign_key_if_missing(
        "pilgrims",
        "fk_pilgrims_branch_id_branches",
        ["branch_id"],
        "branches",
        ["id"],
    )
    _add_foreign_key_if_missing(
        "travel_programs",
        "fk_travel_programs_branch_id_branches",
        ["branch_id"],
        "branches",
        ["id"],
    )
    _add_foreign_key_if_missing(
        "vouchers",
        "fk_vouchers_currency_id_currencies",
        ["currency_id"],
        "currencies",
        ["id"],
    )


def downgrade() -> None:
    # Keep added columns and constraints: dropping them could destroy values written
    # after this migration. Older application versions safely ignore the extra schema.
    pass
