"""Keep manual SURA folders separate from imported PDF evidence."""
from alembic import op
import sqlalchemy as sa

revision = '20261215_0034'
down_revision = '20261214_0033'
branch_labels = depends_on = None


def upgrade():
    op.create_table('sura_renewal_folders',
        sa.Column('policy_id', sa.String(64), primary_key=True),
        sa.Column('start_date', sa.String(10), primary_key=True),
        sa.Column('end_date', sa.String(10), primary_key=True),
        sa.Column('client_id', sa.String(36), primary_key=True),
        sa.Column('url', sa.Text(), nullable=False))


def downgrade():
    op.drop_table('sura_renewal_folders')
