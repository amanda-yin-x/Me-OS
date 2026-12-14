"""Bounded synthetic ingestion stress; isolated database, no model inference.

Expectations (declared before execution): 200 unique captures, 400 duplicate retries,
5 concurrent submitters, zero failed requests, 200 matching receipts/items, SQLite
integrity/FKs intact, p95 request latency < 5s, Today latency < 2s; 200 cheap
TEST-ONLY extraction jobs recover an interrupted lease and complete exactly once. Does not claim
network, browser, iPhone, or model throughput. Prints machine-readable evidence.
"""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import statistics
import tempfile
import time
import uuid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--count', type=int, default=200)
    parser.add_argument('--submitters', type=int, default=5)
    parser.add_argument('--output', default='test-results/stress.json')
    args = parser.parse_args()
    if not 1 <= args.count <= 1000 or not 1 <= args.submitters <= 10:
        raise SystemExit('Bounded test requires 1–1000 captures and 1–10 submitters')
    with tempfile.TemporaryDirectory(prefix='career-stress-') as temporary:
        root = Path(temporary)
        os.environ.update(DATABASE_URL=f'sqlite:///{root}/workspace.db', DATA_DIR=str(root), CAPTURE_ARCHIVE_DIR=str(root/'captures'),
                          APP_AUTH_DISABLED='true', LLM_MODE='disabled', CAPTURE_INBOX_DIR='', KARAKEEP_BASE_URL='', KARAKEEP_API_KEY='')
        from fastapi.testclient import TestClient
        from app.main import app
        from app.db import init_db
        init_db()
        payloads = [{'schema_version': 1, 'capture_id': str(uuid.uuid4()), 'created_at': datetime.now(timezone.utc).isoformat(),
                     'kind_hint': 'note', 'original_text': f'SYNTHETIC stress {i}: 不要删除 20%\nEnglish e\u0301', 'urls': [f'https://example.org/synthetic-stress/{i}'],
                     'user_note': '', 'capture_instruction': '先别设任务', 'attachments': []} for i in range(args.count)]
        errors, latencies = [], []
        with TestClient(app) as client:
            # Force any initial profile creation before contention, as a real started app does.
            assert client.get('/api/profile').status_code == 200
            start = time.perf_counter()
            def submit(payload):
                ids = []
                for _ in range(3):
                    begin = time.perf_counter()
                    response = client.post('/api/captures', json=payload)
                    latencies.append(time.perf_counter()-begin)
                    if response.status_code not in (200, 201):
                        errors.append({'status': response.status_code, 'body': response.text[:300]})
                    else:
                        data = response.json()
                        ids.append(data.get('item_id', data.get('imported_item_id')))
                assert len(ids) == 3 and len(set(ids)) == 1 and ids[0], ids
            with ThreadPoolExecutor(max_workers=args.submitters) as executor:
                list(executor.map(submit, payloads))
            elapsed = time.perf_counter()-start
            start = time.perf_counter()
            today = client.get('/api/today')
            today_latency = time.perf_counter()-start
            assert today.status_code == 200 and len(today.json()['candidates']) <= 3
            assert not errors, errors
            for payload in payloads:
                assert client.get(f"/api/captures/{payload['capture_id']}").status_code == 200
            # The worker was stopped throughout ingestion. Resume it now with a
            # test-only extraction fixture, keeping bulk ingestion separate from inference.
            from app.services import jobs as job_service
            from app.db import SessionLocal
            from app.models import Job
            job_service.retrieve=lambda url: {'text':'SYNTHETIC TEST-ONLY retrieved fixture for '+url,
                                              'coverage':'synthetic_test_fixture','url':url}
            interrupted=job_service.claim_job()
            assert interrupted and interrupted['state']=='running'
            assert job_service.claim_job() is None, 'No overlapping worker lease permitted'
            with SessionLocal.begin() as session:
                session.get(Job,interrupted['id']).lease_until=time.time()-1
            recovery_start=time.perf_counter()
            assert job_service.run_once(), 'Expired lease should be reclaimed'
            job_service.execute_job(interrupted)  # stale owner must be unable to append output
            drained=1
            while job_service.run_once():
                drained+=1
                assert drained<=args.count,'Queue generated unexpected duplicate jobs'
            recovery_seconds=time.perf_counter()-recovery_start
            assert drained==args.count
            with sqlite3.connect(root/'workspace.db') as con:
                assert con.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
                assert not con.execute('PRAGMA foreign_key_check').fetchall()
                item_count = con.execute("SELECT count(*) FROM records WHERE type='item'").fetchone()[0]
                assert item_count == args.count, item_count
                tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                receipt_table = next(t for t in ('receipts', 'capture_receipts') if t in tables)
                receipt_count = con.execute(f'SELECT count(*) FROM {receipt_table}').fetchone()[0]
                assert receipt_count == args.count, receipt_count
                jobs = con.execute('SELECT state,count(*) FROM jobs GROUP BY state').fetchall()
                assert dict(jobs)=={'succeeded':args.count},jobs
                source_count=con.execute("SELECT count(*) FROM records WHERE type='source'").fetchone()[0]
                assert source_count==args.count*2, 'Original + one extracted version per item; no duplicate output'
                attempts=con.execute('SELECT sum(attempts) FROM jobs').fetchone()[0]
                assert attempts==args.count+1, 'One interrupted job should be attempted twice'
            p95 = sorted(latencies)[int(len(latencies)*.95)-1]
            assert p95 < 5, f'p95 latency {p95:.2f}s exceeds 5s'
            assert today_latency < 2, f'Today latency {today_latency:.2f}s exceeds 2s'
            report = {'mode':'synthetic ASGI in-process, isolated temporary SQLite, AI disabled', 'unique_captures':args.count,
                      'duplicate_retries':args.count*2, 'submitters':args.submitters, 'requests':len(latencies), 'errors':errors,
                      'items':item_count, 'receipts':receipt_count, 'elapsed_seconds':elapsed,
                      'latency_mean_seconds':statistics.mean(latencies), 'latency_p95_seconds':p95,
                      'today_seconds':today_latency, 'jobs':dict(jobs), 'queue_recovery':{'mode':'TEST-ONLY deterministic extraction; no network/model','completed_jobs':drained,'sources':source_count,'attempts':attempts,'seconds':recovery_seconds,'expired_lease_recovered':True,'stale_owner_produced_no_duplicate':True}, 'integrity':'ok', 'foreign_keys':'ok',
                      'result':'passed', 'expectations':{'p95_under_seconds':5,'today_under_seconds':2,'unique_count':args.count}}
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__ == '__main__':
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    main()
