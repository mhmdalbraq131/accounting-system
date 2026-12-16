"""add suggested currencies and protect the system base currency

Revision ID: 20260915_0009
Revises: 20260915_0008
Create Date: 2026-09-15
"""

from alembic import op
import sqlalchemy as sa

revision = "20260915_0009"
down_revision = "20260915_0008"
branch_labels = None
depends_on = None

SUGGESTED_CURRENCIES = [
    ("YER", "الريال اليمني", "ر.ي"),
    ("SAR", "الريال السعودي", "ر.س"),
    ("USD", "الدولار الأمريكي", "$"),
]


def upgrade() -> None:
    op.create_table(
        "currencies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=10), nullable=False),
        sa.Column("name_ar", sa.String(length=100), nullable=False),
        sa.Column("symbol", sa.String(length=10), nullable=False),
        sa.Column("is_base", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_currencies_code", "currencies", ["code"], unique=True)
    op.create_table(
        "exchange_rates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("currency_id", sa.Integer(), nullable=False),
        sa.Column("rate_to_base", sa.Numeric(20, 8), nullable=False),
        sa.Column("effective_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["currency_id"], ["currencies.id"]),
    )
    op.create_index("ix_exchange_rates_currency_id", "exchange_rates", ["currency_id"])
    op.create_index("ix_exchange_rates_effective_at", "exchange_rates", ["effective_at"])

    bind = op.get_bind()
    for code, name_ar, symbol in SUGGESTED_CURRENCIES:
        bind.execute(
            sa.text(
                "INSERT INTO currencies (code, name_ar, symbol, is_base, is_active) "
                "VALUES (:code, :name_ar, :symbol, false, true) "
                "ON CONFLICT (code) DO NOTHING"
            ),
            {"code": code, "name_ar": name_ar, "symbol": symbol},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for code, _, _ in SUGGESTED_CURRENCIES:
        bind.execute(sa.text("DELETE FROM currencies WHERE code = :code"), {"code": code})
    op.drop_index("ix_exchange_rates_effective_at", table_name="exchange_rates")
    op.drop_index("ix_exchange_rates_currency_id", table_name="exchange_rates")
    op.drop_table("exchange_rates")
    op.drop_index("ix_currencies_code", table_name="currencies")
    op.drop_table("currencies")
