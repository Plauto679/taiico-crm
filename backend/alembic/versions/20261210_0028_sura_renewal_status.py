"""Manual renewal status, scoped to the exact SURA policy and term."""
from alembic import op
import sqlalchemy as sa
revision = '20261210_0028'
down_revision = '20261126_0027'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('sura_renewal_statuses',
        sa.Column('policy_id', sa.String(64), primary_key=True),
        sa.Column('start_date', sa.String(10), primary_key=True),
        sa.Column('end_date', sa.String(10), primary_key=True),
        sa.Column('status', sa.String(100), nullable=False),
        sa.Column('updated_by', sa.String(320), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False))


def downgrade():
    op.drop_table('sura_renewal_statuses')
