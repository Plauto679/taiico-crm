"""Append-only contact history. Collection notes remain in their source."""
from alembic import op
import sqlalchemy as sa

revision = '20261214_0029'
down_revision = '20261210_0028'
branch_labels = depends_on = None


def upgrade():
    op.create_table('contact_events',
        sa.Column('id', sa.String(80), primary_key=True),
        sa.Column('client_id', sa.String(36), sa.ForeignKey('clients.id'), nullable=False),
        sa.Column('policy_number', sa.String(100), nullable=False),
        sa.Column('branch', sa.String(12), nullable=False),
        sa.Column('username', sa.String(255), nullable=False),
        sa.Column('occurred_at', sa.DateTime(), nullable=False),
        sa.Column('recorded_at', sa.DateTime(), nullable=False),
        sa.Column('source', sa.String(30), nullable=False),
        sa.Column('details', sa.JSON(), nullable=False),
        sa.Column('fingerprint', sa.String(64), nullable=False))
    op.create_index('ix_contact_timeline', 'contact_events', ['client_id', 'occurred_at', 'id'])
    op.create_index('ix_contact_events_policy_number', 'contact_events', ['policy_number'])


def downgrade():
    op.drop_table('contact_events')
