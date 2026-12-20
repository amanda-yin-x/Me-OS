"""Add transactional originals for PostgreSQL and retain local file storage."""
from alembic import op
from app.models import FileBlob

revision = '0002'
down_revision = '0001'
branch_labels = depends_on = None


def upgrade():
    FileBlob.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    connection = op.get_bind()
    if connection.execute(FileBlob.__table__.select().limit(1)).first():
        raise RuntimeError('Export hosted originals before downgrading')
    FileBlob.__table__.drop(connection, checkfirst=True)
