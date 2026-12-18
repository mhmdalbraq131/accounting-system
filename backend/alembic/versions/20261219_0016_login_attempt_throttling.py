"""add persistent login attempt throttling

Revision ID: 20261219_0016
Revises: 20261219_0015
"""

from alembic import op
import sqlalchemy as sa

revision = "20261219_0016"
down_revision = "20261219_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("login_attempts"):
        op.create_table(
            "login_attempts",
            sa.Column("key_hash", sa.String(length=64), primary_key=True),
            sa.Column("failed_attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )


def downgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table("login_attempts"):
        op.drop_table("login_attempts")
