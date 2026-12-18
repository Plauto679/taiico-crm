"""Seguimiento corporativo de Taiico."""
from alembic import op
import sqlalchemy as sa

revision = "20261218_0036"
down_revision = "20261215_0035"
branch_labels = depends_on = None


def upgrade():
    op.create_table("corporate_meetings",
                    sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("data", sa.JSON(), nullable=False),
                    sa.Column("version", sa.Integer(), nullable=False))


def downgrade():
    op.drop_table("corporate_meetings")
