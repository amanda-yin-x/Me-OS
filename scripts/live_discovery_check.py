"""Bounded live public-source probes, isolated from the user's workspace.

Expect every reachable default category to return attributable genuine records;
repeat snapshots dedupe, failure retains prior versions/cursor, and no personal
Item or AI job is created. Writes only the requested ignored report and temp DB.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default='test-results/live-discovery.json')
    parser.add_argument('--source', action='append', help='Reviewed source key; repeat to narrow probes')
    args = parser.parse_args()
    report = {'mode': 'actual public HTTP; disposable SQLite; no private context or model calls',
              'started_at': datetime.now(timezone.utc).isoformat(), 'expectations': __doc__, 'sources': []}
    with tempfile.TemporaryDirectory(prefix='meos-public-discovery-') as temporary:
        os.environ.update(DATABASE_URL='sqlite:///' + temporary + '/workspace.db', DATA_DIR=temporary,
                          CAPTURE_ARCHIVE_DIR=temporary + '/captures', CAPTURE_INBOX_DIR='', LLM_MODE='disabled',
                          APP_AUTH_DISABLED='true', KARAKEEP_BASE_URL='', KARAKEEP_API_KEY='')
        from app.adapters.public_sources import SOURCES, fetch_source
        from app.db import init_db, SessionLocal
        from app.models import Record, Job
        from app.services.discovery import apply_snapshot, browse, sources
        from sqlalchemy import select
        init_db()
        keys = args.source or list(SOURCES)
        for key in keys:
            started = time.monotonic()
            try:
                snapshot = fetch_source(key, limit=5)
                with SessionLocal.begin() as session:
                    first = apply_snapshot(session, snapshot)
                with SessionLocal.begin() as session:
                    repeated = apply_snapshot(session, snapshot)
                    assert repeated['created'] == repeated['changed_versions'] == 0
                    assert not session.scalar(select(Record.id).where(Record.type == 'item'))
                    assert not session.scalar(select(Job.id))
                entry = {'key': key, 'result': 'passed', 'category': SOURCES[key].category,
                         'seconds': round(time.monotonic() - started, 3), 'count': len(snapshot['entries']),
                         'first_apply': first, 'repeat_apply': repeated, 'cursor': snapshot['cursor'],
                         'sample': [{k: entry.get(k) for k in ('external_id', 'title', 'url', 'coverage', 'attribution',
                                      'license', 'original_deadline_text', 'deadline_precision', 'deadline_at', 'deadline_timezone')}
                                    for entry in snapshot['entries'][:1]]}
            except Exception as exc:
                entry = {'key': key, 'result': 'failed', 'seconds': round(time.monotonic() - started, 3),
                         'error': type(exc).__name__ + ': ' + str(exc)}
            report['sources'].append(entry)
            print(json.dumps(entry, ensure_ascii=False), flush=True)
        with SessionLocal() as session:
            report['balanced_categories'] = [row['category'] for row in browse(session, mix=True, page_size=7)['items']]
            report['personal_item_count'] = len(session.scalars(select(Record).where(Record.type == 'item')).all())
        report['passed'] = sum(row['result'] == 'passed' for row in report['sources'])
        report['total'] = len(report['sources'])
        report['result'] = 'passed' if report['passed'] == report['total'] else 'needs_review'
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({'result': report['result'], 'passed': report['passed'], 'total': report['total'], 'report': str(target)}))
    return 0 if report['result'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
