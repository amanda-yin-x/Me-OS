"""Reviewed, credential-free public discovery. No private context or AI calls.

Only fixed endpoints below are fetched. Returned links are data, never followed
by this adapter. Full bodies stay in memory; snapshots contain compact evidence.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import re
from urllib.parse import urljoin, urlsplit, urlunsplit
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
import httpx

MAX_BYTES = 2 * 1024 * 1024
MAX_ENTRIES = 5000
PROTOCOL_VERSION = '2025-03-26'
GRANTS_NOTICE = 'This product uses the Grants.gov API but is not endorsed or certified by the U.S. Department of Health and Human Services.'


@dataclass(frozen=True)
class SourceSpec:
    key: str
    label: str
    category: str
    parser: str
    endpoints: tuple[str, ...]
    attribution_url: str
    license: str = 'Source rights retained; links and short excerpts only'
    tool: str = ''
    description: str = ''


SOURCES = {
    s.key: s for s in (
        SourceSpec('radar_news', 'AI Safety Radar · News', 'news', 'radar', ('https://aisafetyradar.org/mcp',), 'https://aisafetyradar.org/', tool='get_news', description='Curated news; AI-written summaries require checking the original.'),
        SourceSpec('radar_research', 'AI Safety Radar · Research', 'research', 'radar', ('https://aisafetyradar.org/mcp',), 'https://aisafetyradar.org/', tool='search_research', description='Papers and posts, using short upstream summaries.'),
        SourceSpec('radar_opportunities', 'AI Safety Radar · Opportunities', 'opportunities', 'radar', ('https://aisafetyradar.org/mcp',), 'https://aisafetyradar.org/', tool='search_opportunities', description='Jobs, fellowships and grants; aggregator dates are not organizer confirmation.'),
        SourceSpec('aisafety_training', 'AISafety.com · Training', 'opportunities', 'aisafety', ('https://aisafety.com/api/v1/training',), 'https://aisafety.com/', 'CC-BY-4.0'),
        SourceSpec('aisafety_funding', 'AISafety.com · Funding', 'opportunities', 'aisafety', ('https://aisafety.com/api/v1/funding',), 'https://aisafety.com/', 'CC-BY-4.0'),
        SourceSpec('aisafety_organizations', 'AISafety.com · Field map', 'organizations', 'aisafety', ('https://aisafety.com/api/v1/organizations',), 'https://aisafety.com/', 'CC-BY-4.0'),
        SourceSpec('founder_applications', 'European Innovation Council · Startup funding', 'founders', 'founders', ('https://eic.ec.europa.eu/eic-funding-opportunities/eic-accelerator_en',), 'https://eic.ec.europa.eu/', 'CC-BY-4.0 unless otherwise marked', description='Official startup/SME funding information; verify eligibility and current rounds with the organizer.'),
        SourceSpec('grants_small_business', 'Grants.gov · Small business funding', 'founders', 'grants', ('https://api.grants.gov/v1/api/search2',), 'https://www.grants.gov/', 'Grants.gov API terms', description=GRANTS_NOTICE),
        SourceSpec('yc_blog', 'Y Combinator · Startup articles', 'founders', 'rss', ('https://www.ycombinator.com/blog/feed',), 'https://www.ycombinator.com/blog/'),
        SourceSpec('huggingface_blog', 'Hugging Face · Engineering', 'engineering', 'rss', ('https://huggingface.co/blog/feed.xml',), 'https://huggingface.co/blog'),
        SourceSpec('krita_news', 'Krita · Creative practice', 'creative', 'rss', ('https://krita.org/en/index.xml',), 'https://krita.org/en/'),
    )
}


class SourceError(RuntimeError):
    """Safe, public diagnostic suitable for source status; never an HTTP dump."""
    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def content_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def clean_text(value, limit=800):
    if not isinstance(value, str):
        return ''
    return BeautifulSoup(value, 'html.parser').get_text(' ', strip=True)[:limit]


def public_link(value):
    if not isinstance(value, str) or len(value) > 8000:
        raise ValueError('Invalid public link')
    u = urlsplit(value)
    if u.scheme not in ('https', 'http') or not u.hostname or u.username or u.password:
        raise ValueError('Invalid public link')
    return urlunsplit((u.scheme.lower(), u.netloc.lower(), u.path or '/', u.query, ''))


def _fetch(client, spec, url, method='GET', payload=None):
    allowed = {urlsplit(endpoint).hostname for endpoint in spec.endpoints}
    # The official YC feed can canonicalize to its own slash-suffixed endpoint.
    for _ in range(4):
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or parsed.hostname not in allowed or parsed.username or parsed.password or parsed.port not in (None, 443):
            raise SourceError('Source redirected outside its reviewed HTTPS host; previous results retained')
        try:
            headers = {'User-Agent': 'Me-OS-Public-Discovery/0.3', 'Accept': 'application/json, text/event-stream, application/rss+xml, application/atom+xml, text/html'}
            if spec.parser == 'radar':
                headers['MCP-Protocol-Version'] = PROTOCOL_VERSION
            with client.stream(method, url, json=payload, headers=headers, follow_redirects=False) as response:
                if response.is_redirect:
                    if method != 'GET':
                        raise SourceError('Public API redirected; endpoint must be reviewed')
                    url = urljoin(url, response.headers.get('location', ''))
                    continue
                if response.status_code == 429:
                    retry = response.headers.get('retry-after', '')
                    raise SourceError('Public source rate limited this refresh; retry later', min(3600, int(retry)) if retry.isdigit() else None)
                if response.status_code >= 400:
                    raise SourceError(f'Public source returned HTTP {response.status_code}; previous results retained')
                raw = bytearray()
                for chunk in response.iter_bytes():
                    raw.extend(chunk)
                    if len(raw) > MAX_BYTES:
                        raise SourceError('Public response exceeds the 2 MiB safety bound')
                return bytes(raw), response.headers.get('content-type', ''), url
        except httpx.TimeoutException as exc:
            raise SourceError('Public source timed out; previous results retained') from exc
        except httpx.HTTPError as exc:
            raise SourceError('Public source could not be reached; previous results retained') from exc
    raise SourceError('Public source exceeded the redirect limit')


def _json(raw):
    try:
        return json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise SourceError('Public source returned invalid JSON') from exc


def _rpc(client, spec, request_id, method, params=None):
    envelope = {'jsonrpc': '2.0', 'method': method}
    if request_id is not None:
        envelope['id'] = request_id
    if params is not None:
        envelope['params'] = params
    raw, mime, _ = _fetch(client, spec, spec.endpoints[0], 'POST', envelope)
    if request_id is None:
        return {}
    if 'text/event-stream' in mime:
        messages = [_json(line[5:].strip()) for line in raw.splitlines() if line.startswith(b'data:') and line[5:].strip()]
        matches = [m for m in messages if isinstance(m, dict) and m.get('id') == request_id]
        if not matches:
            raise SourceError('Radar returned no matching RPC result')
        body = matches[-1]
    else:
        body = _json(raw)
    if not isinstance(body, dict) or body.get('id') != request_id or body.get('error') or not isinstance(body.get('result'), dict):
        raise SourceError('Radar returned an unexpected RPC result')
    return body['result']


def _deadline(value):
    raw = value if isinstance(value, str) else ''
    result = {'original_deadline_text': raw, 'deadline_precision': 'unknown', 'deadline_at': None, 'deadline_timezone': None, 'deadline_date': None}
    if not raw:
        return result
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw):
        result['deadline_precision'] = 'date'
        result['deadline_date'] = raw
        return result
    try:
        moment = datetime.fromisoformat(raw.replace('Z', '+00:00'))
        if moment.tzinfo is not None:
            result.update(deadline_precision='instant', deadline_at=moment.astimezone(timezone.utc).isoformat(), deadline_timezone=str(moment.tzinfo))
            return result
    except ValueError:
        pass
    result['deadline_precision'] = 'text'
    return result


def _base(spec, external_id, title, url, summary='', **extra):
    if not isinstance(external_id, str) or not external_id or len(external_id) > 500:
        raise ValueError('Source record lacks a stable identifier')
    title = clean_text(title, 500)
    if not title:
        raise ValueError('Source record lacks a title')
    return {'source_key': spec.key, 'external_id': external_id, 'title': title,
            'url': public_link(url), 'category': spec.category,
            'kind': 'opportunity' if spec.category in ('opportunities', 'founders') else 'paper' if spec.category == 'research' else 'note',
            'summary': clean_text(summary, 700), 'coverage': 'public_listing_excerpt',
            'attribution': spec.label, 'attribution_url': spec.attribution_url, 'license': spec.license,
            'license_url': 'https://creativecommons.org/licenses/by/4.0/' if spec.license == 'CC-BY-4.0' else None,
            'source_url': spec.endpoints[0], 'organizer_verified': False,
            **_deadline(None), **extra}


def _aisafety(client, spec, limit):
    raw, _, _ = _fetch(client, spec, spec.endpoints[0])
    response = _json(raw)
    if not isinstance(response, dict) or not isinstance(response.get('data'), list) or not isinstance(response.get('meta'), dict):
        raise SourceError('AISafety.com response no longer has the documented data/meta envelope')
    if response['meta'].get('license') != 'CC-BY-4.0':
        raise SourceError('AISafety.com reuse license changed; review before importing new records')
    records = response['data']
    if len(records) > MAX_ENTRIES:
        raise SourceError('Public collection exceeds the record bound')
    entries, skipped = [], 0
    # Dates remain raw until a separate verification workflow resolves them.
    records = sorted(records, key=lambda r: str(r.get('lastModified') or r.get('dateAdded') or '') if isinstance(r, dict) else '', reverse=True)
    for record in records:
        if len(entries) >= limit:
            break
        try:
            entry = _base(spec, record['id'], record.get('name') or record.get('title'), record.get('url') or record.get('link'), record.get('description', ''),
                application_status=record.get('applicationStatus') or record.get('acceptingApplications') or record.get('status') or 'unknown',
                event_start_text=record.get('startDate') or record.get('startDateApprox') or '',
                event_end_text=record.get('endDate') or '', recurring=record.get('recurring'), not_yet_open=record.get('notYetOpen'),
                source_modified_at=record.get('lastModified'), source_published_at=record.get('dateAdded'),
                location=record.get('location', ''), tags=record.get('focus') or record.get('category') or [],
                organizer=record.get('host') or '', source_calendar_timezone=None,
                **_deadline(record.get('applicationsClose') or record.get('deadline')))
            entries.append(entry)
        except (KeyError, TypeError, ValueError):
            skipped += 1
    return entries, {'upstream_meta': response['meta'], 'upstream_count': len(records), 'skipped': skipped}


def _radar(client, spec, limit):
    _rpc(client, spec, 1, 'initialize', {'protocolVersion': PROTOCOL_VERSION, 'capabilities': {}, 'clientInfo': {'name': 'Me-OS-Public-Discovery', 'version': '0.3'}})
    _rpc(client, spec, None, 'notifications/initialized')
    arguments = {'limit': min(limit, 25)}
    if spec.tool == 'get_news':
        arguments['min_importance'] = 3
    if spec.tool == 'search_opportunities':
        arguments['closing_within_days'] = 60
    result = _rpc(client, spec, 2, 'tools/call', {'name': spec.tool, 'arguments': arguments})
    if result.get('isError'):
        raise SourceError('Radar reported that this lookup is unavailable or busy; retry later')
    response = result.get('structuredContent')
    if response is None:
        blocks = result.get('content', [])
        payload = '\n'.join(block.get('text', '') for block in blocks if isinstance(block, dict) and block.get('type') == 'text')
        response = _json(payload)
    if not isinstance(response, dict) or response.get('status') not in (None, 'ok') or not isinstance(response.get('items'), list):
        raise SourceError('Radar response no longer has the documented items result')
    entries, skipped = [], 0
    for record in response['items'][:25]:
        try:
            entry = _base(spec, record['id'], record['title'], record['url'], record.get('summary') or record.get('description') or '',
                coverage='aggregator_ai_summary', source_url=record.get('radar_url') or spec.attribution_url,
                organizer=record.get('organisation') or '', application_status=record.get('status') or 'unknown',
                source_published_at=record.get('date'), location=record.get('location', ''),
                tags=record.get('topics') or [], source_calendar_timezone='UTC',
                upstream_source=record.get('source'), upstream_attribution=response.get('attribution'),
                status_line=record.get('status_line', ''), **_deadline(record.get('deadline')))
            entries.append(entry)
        except (KeyError, TypeError, ValueError):
            skipped += 1
    return entries, {k: response.get(k) for k in ('total', 'returned', 'has_more', 'offset', 'attribution', 'visibility_note')} | {'skipped': skipped}


def _rss(client, spec, limit):
    raw, _, _ = _fetch(client, spec, spec.endpoints[0])
    if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
        raise SourceError('Feed contains an unsupported document/entity declaration')
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise SourceError('Public RSS/Atom feed could not be parsed') from exc
    entries, skipped = [], 0
    records = root.findall('./channel/item')
    atom = False
    if not records:
        records = root.findall('{http://www.w3.org/2005/Atom}entry')
        atom = True
    ns = '{http://www.w3.org/2005/Atom}' if atom else ''
    def value(record, name):
        element = record.find(ns + name)
        return element.text or '' if element is not None else ''
    for record in records[:MAX_ENTRIES]:
        if len(entries) >= limit:
            break
        try:
            link = record.find(ns + 'link')
            url = link.attrib.get('href', '') if atom and link is not None else value(record, 'link')
            external_id = value(record, 'id' if atom else 'guid') or url
            summary = value(record, 'summary' if atom else 'description')
            published = value(record, 'published' if atom else 'pubDate') or value(record, 'updated')
            try:
                published_iso = parsedate_to_datetime(published).astimezone(timezone.utc).isoformat() if not atom and published else published
            except (ValueError, TypeError):
                published_iso = published
            entries.append(_base(spec, external_id, value(record, 'title'), url, summary, kind='note', source_published_at=published_iso, coverage='publisher_feed_excerpt', application_status='not_an_application_listing'))
        except (TypeError, ValueError):
            skipped += 1
    return entries, {'upstream_count': len(records), 'skipped': skipped}


def _founders(client, spec, limit):
    entries = []
    for endpoint in spec.endpoints[:limit]:
        raw, _, final_url = _fetch(client, spec, endpoint)
        soup = BeautifulSoup(raw, 'html.parser')
        surface = soup.find('main') or soup
        for node in surface(['script', 'style', 'nav', 'footer', 'header']):
            node.decompose()
        heading = surface.find('h1') or soup.find('h1')
        text = surface.get_text(' ', strip=True)
        title = heading.get_text(' ', strip=True) if heading else ''
        if len(text) < 100 or not title or not re.search(r'start.up|SME', text, re.I):
            raise SourceError('Organizer funding page no longer has expected startup information')
        deadlines = []
        for paragraph in surface.find_all('p'):
            line = paragraph.get_text(' ', strip=True)
            if re.search(r'batched for evaluation|\bdeadline\b|cut.off', line, re.I):
                position = text.find(line)
                context = text[position:position + len(line) + 500] if position >= 0 else line
                dates = re.findall(r'\b\d{2}/\d{2}/\d{4}\b', context)
                deadlines.append(line + (' ' + ', '.join(dict.fromkeys(dates)) if dates else ''))
        # Multi-round wording remains text: no automatic date/zone inference.
        raw_deadline = ' | '.join(dict.fromkeys(deadlines))[:2500]
        entries.append(_base(spec, endpoint, title, final_url, text[:700],
            attribution='European Innovation Council / European Commission',
            attribution_url=endpoint, source_url=endpoint, coverage='organizer_page_excerpt',
            organizer='European Innovation Council',
            license_url='https://commission.europa.eu/legal-notice_en',
            application_status='Verify the relevant stage, round and eligibility on the organizer page',
            evidence_text=text[:5000], **_deadline(raw_deadline)))
    return entries, {'upstream_count': len(entries), 'skipped': 0}


def _grants(client, spec, limit):
    raw, _, _ = _fetch(client, spec, spec.endpoints[0], 'POST', {
        'rows': 50, 'keyword': 'SBIR', 'oppStatuses': 'posted', 'eligibilities': '23'})
    response = _json(raw)
    body = response.get('data') if isinstance(response, dict) else None
    if response.get('errorcode') != 0 or not isinstance(body, dict) or not isinstance(body.get('oppHits'), list):
        raise SourceError('Grants.gov returned an incompatible public search response')
    entries, skipped = [], 0
    for record in body['oppHits'][:50]:
        if len(entries) >= limit:
            break
        try:
            if not re.search(r'\bSBIR\b|\bSTTR\b|small business|start.up|entrepreneur', str(record.get('title', '')), re.I):
                skipped += 1
                continue
            external_id = str(record['id'])
            if not external_id.isdigit():
                raise ValueError('Invalid notice identifier')
            raw_deadline = record.get('closeDate') or ''
            deadline = _deadline(None)
            if raw_deadline:
                try:
                    deadline = _deadline(datetime.strptime(raw_deadline, '%m/%d/%Y').date().isoformat())
                except ValueError:
                    deadline = _deadline(raw_deadline)
            deadline['original_deadline_text'] = raw_deadline
            entries.append(_base(spec, external_id, record['title'],
                'https://www.grants.gov/search-results-detail/' + external_id,
                record.get('agency', '') + ' · Notice ' + record.get('number', '') + '. Check the full notice for eligibility and application terms.',
                coverage='government_opportunity_listing', organizer=record.get('agency', ''),
                application_status=record.get('oppStatus') or 'unknown', location='United States; eligibility is notice-specific',
                source_published_at=record.get('openDate'), attribution_notice=GRANTS_NOTICE,
                license_url='https://www.grants.gov/api/terms-conditions', **deadline))
        except (KeyError, TypeError, ValueError):
            skipped += 1
    # The anonymous response token and irrelevant facets are deliberately discarded.
    return entries, {'upstream_count': body.get('hitCount'), 'skipped': skipped}


def fetch_source(key, limit=20, client=None):
    """One bounded public snapshot. No database, models, cookies, or user input."""
    if key not in SOURCES:
        raise SourceError('Unknown reviewed public source')
    if not isinstance(limit, int) or not 1 <= limit <= 50:
        raise SourceError('Source limit must be between 1 and 50')
    spec = SOURCES[key]
    owned = client is None
    client = client or httpx.Client(timeout=httpx.Timeout(20, connect=10), trust_env=False, follow_redirects=False)
    try:
        entries, metadata = {'aisafety': _aisafety, 'radar': _radar, 'rss': _rss, 'founders': _founders, 'grants': _grants}[spec.parser](client, spec, limit)
        if not entries:
            raise SourceError('Source returned no usable records; previous results retained')
        for entry in entries:
            entry['content_hash'] = content_hash(entry)
        return {'source_key': key, 'entries': entries, 'fetched_at': now_iso(),
                'cursor': content_hash(entries), 'meta': metadata, 'complete': False}
    finally:
        if owned:
            client.close()
