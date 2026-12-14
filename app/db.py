from sqlalchemy import create_engine,event,text
from sqlalchemy.orm import sessionmaker
from app.config import settings
from app.models import Base
settings.data_dir.mkdir(parents=True,exist_ok=True)
engine=create_engine(settings.database_url,connect_args={'check_same_thread':False,'timeout':30})
@event.listens_for(engine,'connect')
def setup(conn,_):
    conn.execute('PRAGMA foreign_keys=ON');conn.execute('PRAGMA busy_timeout=30000');conn.execute('PRAGMA journal_mode=WAL')
SessionLocal=sessionmaker(engine,expire_on_commit=False)
def init_db():
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        c.execute(text("CREATE VIRTUAL TABLE IF NOT EXISTS item_fts USING fts5(id UNINDEXED, title, body, tokenize='unicode61')"))
