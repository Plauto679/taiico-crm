"""Inventario y movimientos de activos."""
from alembic import op
import sqlalchemy as sa

revision = "20261214_0032"
down_revision = "20261214_0031"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "company_assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("code", sa.String(60), nullable=False, unique=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("category", sa.String(50), nullable=False),
        sa.Column("serial", sa.String(100), unique=True),
        sa.Column("history", sa.JSON, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
    )


def downgrade():
    op.drop_table("company_assets")
