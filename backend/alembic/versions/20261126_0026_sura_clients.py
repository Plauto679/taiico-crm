"""Link consolidated SURA policies to the client registry."""
from alembic import op
import sqlalchemy as sa

revision = '20261126_0026'
down_revision = '20261125_0025'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('sura_policy_clients',
        sa.Column('policy_id', sa.String(64), primary_key=True),
        sa.Column('client_id', sa.String(36), sa.ForeignKey('clients.id'), nullable=True),
        sa.Column('source_names', sa.JSON(), nullable=False),
        sa.Column('agent_codes', sa.JSON(), nullable=False),
        sa.Column('issue', sa.Text()))
    op.create_index('ix_sura_policy_clients_client_id', 'sura_policy_clients', ['client_id'])


def downgrade():
    op.drop_table('sura_policy_clients')
