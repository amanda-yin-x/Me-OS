from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import String, Text, JSON, ForeignKey, Integer, Float, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

def uid(): return str(uuid4())
def utcnow(): return datetime.now(timezone.utc).isoformat()
class Base(DeclarativeBase): pass
class Record(Base):
    __tablename__='records'
    id: Mapped[str]=mapped_column(String,primary_key=True,default=uid)
    type: Mapped[str]=mapped_column(String,index=True)
    data: Mapped[dict]=mapped_column(JSON,default=dict)
    created_at: Mapped[str]=mapped_column(String,default=utcnow)
    updated_at: Mapped[str]=mapped_column(String,default=utcnow)
class Link(Base):
    __tablename__='links'
    owner_id: Mapped[str]=mapped_column(ForeignKey('records.id'),primary_key=True)
    target_id: Mapped[str]=mapped_column(ForeignKey('records.id'),primary_key=True)
    relation: Mapped[str]=mapped_column(String,primary_key=True)
class Revision(Base):
    __tablename__='revisions'
    id: Mapped[str]=mapped_column(String,primary_key=True,default=uid)
    record_id: Mapped[str]=mapped_column(ForeignKey('records.id'),index=True)
    revision: Mapped[int]=mapped_column(Integer)
    data: Mapped[dict]=mapped_column(JSON)
    created_at: Mapped[str]=mapped_column(String,default=utcnow)
class Receipt(Base):
    __tablename__='receipts'
    capture_id: Mapped[str]=mapped_column(String,primary_key=True)
    imported_item_id: Mapped[str]=mapped_column(ForeignKey('records.id'))
    received_at: Mapped[str]=mapped_column(String,default=utcnow)
    source_transport: Mapped[str]=mapped_column(String)
    payload_hash: Mapped[str]=mapped_column(String)
    raw_payload_hash: Mapped[str]=mapped_column(String,default='')
    attachment_status: Mapped[str]=mapped_column(String,default='complete')
    data: Mapped[dict]=mapped_column(JSON,default=dict)
class Job(Base):
    __tablename__='jobs'
    id: Mapped[str]=mapped_column(String,primary_key=True,default=uid)
    kind: Mapped[str]=mapped_column(String)
    payload: Mapped[dict]=mapped_column(JSON)
    idempotency_key: Mapped[str]=mapped_column(String,unique=True)
    state: Mapped[str]=mapped_column(String,default='queued',index=True)
    attempts: Mapped[int]=mapped_column(Integer,default=0)
    lease_until: Mapped[float | None]=mapped_column(Float,nullable=True)
    lease_token: Mapped[str | None]=mapped_column(String,nullable=True)
    next_run_at: Mapped[float]=mapped_column(Float,default=0)
    error: Mapped[str | None]=mapped_column(Text,nullable=True)
    created_at: Mapped[str]=mapped_column(String,default=utcnow)
    updated_at: Mapped[str]=mapped_column(String,default=utcnow)
class Idempotency(Base):
    __tablename__='idempotency'
    key: Mapped[str]=mapped_column(String,primary_key=True)
    input_hash: Mapped[str]=mapped_column(String)
    record_id: Mapped[str]=mapped_column(ForeignKey('records.id'))

class FileBlob(Base):
    """Used on hosted deployments where the web filesystem is ephemeral."""
    __tablename__ = 'file_blobs'
    path: Mapped[str] = mapped_column(String, primary_key=True)
    contents: Mapped[bytes] = mapped_column(nullable=False)
