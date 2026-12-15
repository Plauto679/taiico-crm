"""Link contact evidence and operational tasks without changing legacy statuses."""
from alembic import op
import sqlalchemy as sa

revision = '20261214_0033'
down_revision = '20261214_0032'
branch_labels = depends_on = None


def upgrade():
    op.create_table('contact_cases',
        sa.Column('task_id', sa.String(36), sa.ForeignKey('tasks.id'), primary_key=True),
        sa.Column('client_id', sa.String(36), sa.ForeignKey('clients.id'), nullable=False),
        sa.Column('policy_number', sa.String(100), nullable=False),
        sa.Column('intent', sa.String(40), nullable=False),
        sa.Column('active_key', sa.String(64), unique=True),
        sa.Column('revision', sa.Integer, nullable=False))
    op.create_index('ix_contact_cases_client_id', 'contact_cases', ['client_id'])


def downgrade():
    op.drop_table('contact_cases')
