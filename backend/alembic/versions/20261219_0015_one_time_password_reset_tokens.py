"""store password reset tokens and enforce one-time use

Revision ID: 20261219_0015
Revises: 20260925_0014
"""

from alembic import op
import sqlalchemy as sa

revision = "20261219_0015"
down_revision = "20260925_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("password_reset_tokens"):
        op.create_table(
            "password_reset_tokens",
            sa.Column("token_hash", sa.String(length=64), primary_key=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
        )
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("password_reset_tokens")}
    if "ix_password_reset_tokens_user_id" not in indexes:
        op.create_index("ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"])
    if "ix_password_reset_tokens_expires_at" not in indexes:
        op.create_index("ix_password_reset_tokens_expires_at", "password_reset_tokens", ["expires_at"])


def downgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table("password_reset_tokens"):
        indexes = {index["name"] for index in sa.inspect(bind).get_indexes("password_reset_tokens")}
        if "ix_password_reset_tokens_expires_at" in indexes:
            op.drop_index("ix_password_reset_tokens_expires_at", table_name="password_reset_tokens")
        if "ix_password_reset_tokens_user_id" in indexes:
            op.drop_index("ix_password_reset_tokens_user_id", table_name="password_reset_tokens")
        op.drop_table("password_reset_tokens")
