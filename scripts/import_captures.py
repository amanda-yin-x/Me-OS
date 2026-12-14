"""One-shot or polling capture import, sharing the API's transactional service.

Use `python -m scripts.import_captures --once` after configuring .env. The normal
worker already scans periodically; do not run a second polling scanner normally.
"""
import argparse
import json
import time

import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.db import init_db
from app.services.captures import scan_inbox


def main():
    parser = argparse.ArgumentParser(description='Import local capture JSON packages without deleting inbox originals')
    parser.add_argument('--inbox', help='Override CAPTURE_INBOX_DIR for this invocation')
    parser.add_argument('--once', action='store_true', help='Run one scan and exit (default)')
    parser.add_argument('--watch', action='store_true', help='Scan every 15 seconds; normal worker already does this')
    args = parser.parse_args()
    init_db()
    try:
        while True:
            report = scan_inbox(args.inbox)
            # Report only counts to the terminal; details stay in private status.
            print(json.dumps({key: len(value) if isinstance(value, list) else value
                              for key, value in report.items() if key in {'imported', 'duplicates', 'pending', 'errors', 'scanned', 'configured'}}), flush=True)
            if args.once or not args.watch:
                return
            time.sleep(15)
    except KeyboardInterrupt:
        return


if __name__ == '__main__':
    main()
