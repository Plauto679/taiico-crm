"""Encrypted portal accounts."""
from alembic import op
import sqlalchemy as sa

revision = "20261214_0031"
down_revision = "20261214_0030"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "portal_accounts",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("encrypted", sa.LargeBinary, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
    )


def downgrade():
    op.drop_table("portal_accounts")
