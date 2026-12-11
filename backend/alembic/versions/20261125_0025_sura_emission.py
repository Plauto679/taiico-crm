"""Immutable SURA emission sources; policy-period views preserve risk lines."""
from alembic import op
import sqlalchemy as sa

revision = '20261125_0025'
down_revision = '20261109_0024'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('sura_emission_loads',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('filename', sa.String(255), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=False),
        sa.Column('created_by', sa.String(320), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('applied_at', sa.DateTime()),
        sa.Column('base_revision', sa.String(64), nullable=False),
        sa.Column('original', sa.LargeBinary(), nullable=False),
        sa.Column('parsed', sa.JSON(), nullable=False))
    op.create_index('ix_sura_emission_loads_sha256', 'sura_emission_loads', ['sha256'])
    op.create_index('ix_sura_emission_loads_applied_at', 'sura_emission_loads', ['applied_at'])


def downgrade():
    op.drop_table('sura_emission_loads')
