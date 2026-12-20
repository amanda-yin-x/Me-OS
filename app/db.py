"""Local SQLite or a durable PostgreSQL backend for disposable web hosts."""
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.engine import make_url

from app.config import settings
from app.models import Base, FileBlob

settings.data_dir.mkdir(parents=True, exist_ok=True)
url = make_url(settings.database_url)
if url.drivername in ('postgres', 'postgresql'):
    url = url.set(drivername='postgresql+psycopg')
postgres = url.drivername == 'postgresql+psycopg'
if not postgres and url.drivername != 'sqlite':
    raise RuntimeError('Use SQLite or PostgreSQL with psycopg')
if settings.hosted:
    if not postgres or settings.app_auth_disabled or len(settings.app_password) < 24:
        raise RuntimeError('Hosted mode requires PostgreSQL and an explicit strong account password')
    db_host = url.query.get('host', url.host)
    local = (isinstance(db_host, str) and
             (db_host in ('localhost', '127.0.0.1', '::1') or
              (db_host.startswith('/') and ',' not in db_host)))
    if (not local or 'hostaddr' in url.query) and url.query.get('sslmode') not in ('require','verify-ca','verify-full'):
        raise RuntimeError('Remote database connections require TLS')
    if settings.llm_mode != 'disabled' or settings.capture_inbox_dir:
        raise RuntimeError('Cloud workers cannot read the Mac inbox or local model')
options = (dict(pool_pre_ping=True, pool_size=3, max_overflow=2, connect_args={'prepare_threshold': None})
           if postgres else dict(connect_args={'check_same_thread': False, 'timeout': 30}))
engine = create_engine(url, hide_parameters=True, **options)
if not postgres:
    @event.listens_for(engine, 'connect')
    def setup(conn, _):
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA busy_timeout=30000')
        conn.execute('PRAGMA journal_mode=WAL')

SessionLocal = sessionmaker(engine, expire_on_commit=False)


def begin_write(session):
    # Project is single-owner. Serialize only short commit/claim sections.
    statement = 'SELECT pg_advisory_xact_lock(4861027)' if postgres else 'BEGIN IMMEDIATE'
    session.execute(text(statement))


def init_db():
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        if postgres:
            conn.execute(text('CREATE TABLE IF NOT EXISTS item_fts (id varchar PRIMARY KEY, title text, body text)'))
            conn.execute(text("CREATE INDEX IF NOT EXISTS item_search ON item_fts USING gin (to_tsvector('simple',coalesce(title,'') || ' ' || coalesce(body,'')))"))
        else:
            conn.execute(text("CREATE VIRTUAL TABLE IF NOT EXISTS item_fts USING fts5(id UNINDEXED, title, body, tokenize='unicode61')"))


def search_ids(session, tokens):
    if postgres:
        statement = """SELECT id FROM item_fts WHERE to_tsvector('simple',coalesce(title,'') || ' ' || coalesce(body,''))
                       @@ plainto_tsquery('simple', :q)"""
        query = ' '.join(tokens)
    else:
        statement = 'SELECT id FROM item_fts WHERE item_fts MATCH :q'
        query = ' AND '.join('"' + token.replace('"', '""') + '"' for token in tokens)
    return set(session.scalars(text(statement), {'q': query}))


def store_original(session, path: Path, data: bytes):
    if not postgres:
        from app.services.captures import _immutable_write
        return _immutable_write(path, data)
    key = str(path.resolve().relative_to(settings.data_dir.resolve()))
    existing = session.get(FileBlob, key)
    if existing:
        if existing.contents != data:
            raise ValueError('Original file cannot be replaced')
        return
    session.add(FileBlob(path=key, contents=data))
    session.flush()
