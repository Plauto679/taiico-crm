"""Corroborated SURA PDF records, separate from original EMI ACUM evidence."""
from alembic import op
import sqlalchemy as sa
revision='20261126_0027'
down_revision='20261126_0026'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('sura_document_records',sa.Column('id',sa.String(64),primary_key=True),sa.Column('summary',sa.JSON(),nullable=False),sa.Column('evidence',sa.JSON(),nullable=False))

def downgrade():
    op.drop_table('sura_document_records')
