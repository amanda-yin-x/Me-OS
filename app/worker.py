"""Single serial queue plus periodic inbox scanning. Safe to restart after sleep."""
import argparse,time,signal
from app.db import init_db
from app.config import settings
from app.services.jobs import run_once
running=True
def stop(*_):
    global running
    running=False
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--once',action='store_true');args=parser.parse_args()
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    init_db();last_scan=0;last_daily=0
    while running:
        if time.time()-last_scan>=15:
            from app.services.captures import scan_inbox
            try:scan_inbox()
            except Exception as exc:print(f'Inbox scan unavailable: {type(exc).__name__}',flush=True)
            last_scan=time.time()
        if time.monotonic()-last_daily>=300 or not last_daily:
            from app.services.runtime import daily
            try:daily()
            except Exception as exc:print(f'Public refresh unavailable: {type(exc).__name__}',flush=True)
            last_daily=time.monotonic()
        worked=run_once()
        if args.once:break
        if not worked:time.sleep(settings.worker_poll_seconds)
if __name__=='__main__':main()
