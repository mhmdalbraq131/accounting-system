"""add password reset email support

Revision ID: 20260925_0014
Revises: 20260925_0013
"""

from alembic import op
import sqlalchemy as sa

revision = "20260925_0014"
down_revision = "20260925_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("users")}
    if "email" not in columns:
        op.add_column("users", sa.Column("email", sa.String(length=200), nullable=True))
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("users")}
    if "ix_users_email" not in indexes:
        op.create_index("ix_users_email", "users", ["email"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_users_email", table_name="users")
    op.drop_column("users", "email")
