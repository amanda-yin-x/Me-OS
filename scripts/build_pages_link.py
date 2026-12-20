"""Build only an HTTPS link to the approved Render host for optional GitHub Pages."""
import argparse
import os
from pathlib import Path
import re


def build(url, folder):
    if not re.fullmatch(r'https://[a-z0-9][a-z0-9-]{0,62}\.onrender\.com/?',url):
        raise ValueError('Set MEOS_URL to the public Render HTTPS origin without paths or secrets')
    folder.mkdir(exist_ok=False, parents=True)
    (folder/'index.html').write_text(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><meta name="robots" content="noindex">
<title>Me-OS</title>
<style>body{{background:#f8f6ef;color:#152f3b;font:1rem/1.65 system-ui;margin:0}}
main{{width:min(85%,38rem);margin:13vh auto}}h1{{font:normal 3.8rem Georgia;letter-spacing:-.04em;margin:1rem 0}}
a{{display:inline-block;padding:.8rem 1.3rem;border-radius:6px;background:#173f53;color:white;text-decoration:none}}
small{{display:block;margin-top:2rem;color:#53646a}}</style></head>
<body><main><img width="55" height="55" src="icon.svg" alt=""><h1>Me-OS</h1>
<p>Your private workspace for research, projects and opportunities.</p>
<a href="{url.rstrip('/')}/">Open workspace →</a>
<small>Sign in on the workspace site. To install on iPhone, add that page to your Home Screen from Safari.</small>
</main></body></html>""",encoding='utf-8')
    (folder/'icon.svg').write_bytes((Path(__file__).resolve().parents[1]/'app/static/icon.svg').read_bytes())


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    build(os.environ.get('MEOS_URL',''),parser.parse_args().output)
