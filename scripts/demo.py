"""Explicit opt-in synthetic examples. Never runs automatically."""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.db import init_db,SessionLocal
from app.services.core import create_item
init_db()
with SessionLocal.begin() as s:
    for index,data in enumerate(json.loads(Path('tests/fixtures/items.json').read_text())):
        create_item(s,data,idempotency_key=f'synthetic-demo:v1:{index}')
print('Six clearly labeled SYNTHETIC examples saved. No genuine experiences or model answers were invented.')
