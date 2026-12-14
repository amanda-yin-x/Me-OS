"""Every API test uses disposable storage; never import production .env settings."""
import os
from pathlib import Path
import tempfile
import pytest

_TEST_STORAGE = tempfile.TemporaryDirectory(prefix='career-pytest-')
_ROOT = Path(_TEST_STORAGE.name)
os.environ.update(DATABASE_URL=f'sqlite:///{_ROOT}/workspace.db', DATA_DIR=str(_ROOT), CAPTURE_ARCHIVE_DIR=str(_ROOT/'captures'),
                  APP_AUTH_DISABLED='true', LLM_MODE='disabled', CAPTURE_INBOX_DIR='', KARAKEEP_BASE_URL='', KARAKEEP_API_KEY='')

@pytest.fixture
def client():
    from app.db import init_db
    from app.main import app
    from fastapi.testclient import TestClient
    init_db()
    with TestClient(app) as client:
        yield client

@pytest.fixture
def capture_payload():
    from datetime import datetime, timezone
    from uuid import uuid4
    return {'schema_version':1,'capture_id':str(uuid4()),'created_at':datetime.now(timezone.utc).isoformat(),
            'kind_hint':'note','original_text':'SYNTHETIC 不要改写 20%\nEnglish “quoted” e\u0301', 'urls':[],
            'user_note':'合成样本','capture_instruction':'先别设任务','attachments':[]}
