"""Keep the historical SURA portfolio separate from verified emission and delivery."""
from alembic import op
import sqlalchemy as sa

revision = '20261215_0035'
down_revision = '20261215_0034'
branch_labels = depends_on = None


def upgrade():
    op.create_table('sura_portfolio_history',
        sa.Column('policy_id', sa.String(64), primary_key=True),
        sa.Column('summary', sa.JSON(), nullable=False))


def downgrade():
    op.drop_table('sura_portfolio_history')
