"""Workspace records, revisioned sources, relational references and durable queues."""
from alembic import op
from app.models import Base
revision='0001'
down_revision=None
branch_labels=None
depends_on=None
def upgrade():
    Base.metadata.create_all(op.get_bind())
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("CREATE TABLE IF NOT EXISTS item_fts (id varchar PRIMARY KEY, title text, body text)")
        return
    op.execute("CREATE VIRTUAL TABLE IF NOT EXISTS item_fts USING fts5(id UNINDEXED,title,body,tokenize='unicode61')")
def downgrade():
    op.execute('DROP TABLE IF EXISTS item_fts')
    Base.metadata.drop_all(op.get_bind())
