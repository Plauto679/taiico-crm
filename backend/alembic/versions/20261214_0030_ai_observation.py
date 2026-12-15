"""Versioned AI policies and isolated observation results."""
from alembic import op
import sqlalchemy as sa

revision = '20261214_0030'
down_revision = '20261214_0029'
branch_labels = depends_on = None


def upgrade():
    op.create_table('ai_configs',
        sa.Column('revision', sa.Integer, primary_key=True, autoincrement=False),
        sa.Column('username', sa.String(255), nullable=False),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.Column('settings', sa.JSON, nullable=False),
        sa.Column('live_since', sa.DateTime),
        sa.Column('history_before', sa.DateTime))
    op.create_table('ai_runs',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('revision', sa.Integer, sa.ForeignKey('ai_configs.revision'), nullable=False),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.Column('thread', sa.String(64), nullable=False),
        sa.Column('source_ids', sa.JSON, nullable=False),
        sa.Column('historical', sa.Boolean, nullable=False),
        sa.Column('state', sa.String(32), nullable=False),
        sa.Column('version', sa.String(32), nullable=False),
        sa.Column('result', sa.JSON),
        sa.Column('usage', sa.JSON, nullable=False),
        sa.Column('reserved', sa.Numeric(14,9), nullable=False),
        sa.Column('feedback', sa.JSON))
    for field in ('thread','created_at'):
        op.create_index('ix_ai_runs_'+field,'ai_runs',[field])


def downgrade():
    op.drop_table('ai_runs')
    op.drop_table('ai_configs')
