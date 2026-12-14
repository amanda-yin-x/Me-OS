"""Bounded public-source retrieval with DNS pinning and explicit content coverage."""
import ipaddress
import socket
from urllib.parse import urlsplit, urljoin, urlunsplit

import httpx
from bs4 import BeautifulSoup


def public_url(url):
    parsed = urlsplit(url)
    if parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Only public HTTP(S) URLs can be retrieved')
    if parsed.port and parsed.port not in (80, 443):
        raise ValueError('Nonstandard source ports are not retrieved')
    addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == 'https' else 80), type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(address[4][0]).is_global for address in addresses):
        raise ValueError('Private/internal addresses cannot be fetched as sources')
    # Prefer IPv4 where both families are published: some Mac networks advertise
    # IPv6 DNS records without having a usable IPv6 route. Every result was checked.
    addresses.sort(key=lambda address: ipaddress.ip_address(address[4][0]).version)
    return addresses[0][4][0]


def extract_html(raw, url):
    soup = BeautifulSoup(raw, 'html.parser')
    title_node = soup.find('title')
    title = title_node.get_text(' ', strip=True) if title_node else ''
    summary_node = soup.find('meta', attrs={'name': 'description'}) or soup.find('meta', attrs={'property': 'og:description'})
    summary = (summary_node.get('content') or '').strip() if summary_node else ''
    for node in soup(['script', 'style', 'nav', 'footer', 'header', 'noscript', 'form']):
        node.decompose()
    parsed = urlsplit(url)
    # arXiv /abs is an abstract landing page, not the paper's full text. Its
    # abstract is a blockquote; a p-only extractor silently discarded the key source.
    if parsed.hostname in ('arxiv.org', 'export.arxiv.org') and parsed.path.startswith('/abs/'):
        abstract = soup.select_one('blockquote.abstract')
        if abstract:
            heading = soup.find('meta', attrs={'name': 'citation_title'})
            title = heading.get('content', title) if heading else title
            text = '\n\n'.join(part for part in (title, abstract.get_text(' ', strip=True)) if part)
            return {'text': text[:80000], 'coverage': 'abstract_only', 'url': url}
    article = soup.find('article') or soup.find('main') or soup.body or soup
    blocks = ['h1', 'h2', 'h3', 'p', 'pre', 'li', 'blockquote']
    paragraphs = []
    for node in article.find_all(blocks):
        # Keep a block once: a paragraph inside a list item/blockquote is already
        # included in that parent's text. This also avoids duplicated citations.
        if node.find_parent(blocks):
            continue
        text = node.get_text('\n' if node.name == 'pre' else ' ', strip=True)
        if text:
            paragraphs.append(text)
    text = '\n\n'.join(paragraphs)
    if len(text) < 100:
        if summary:
            return {'text': '\n\n'.join(part for part in (title, summary) if part)[:80000], 'coverage': 'summary_only', 'url': url}
        if title:
            return {'text': title[:80000], 'coverage': 'title_only', 'url': url}
        raise ValueError('No readable article text; may be title-only or access restricted')
    return {'text': text[:80000], 'coverage': 'retrieved_excerpt' if len(text) > 80000 else 'retrieved_page_unverified_completeness', 'url': url}


def retrieve(url):
    # IP-pinned origins can share an address across different hostnames. Disabling
    # keepalive prevents reusing a TLS connection authenticated for an earlier host
    # after a cross-host redirect to the same IP.
    with httpx.Client(timeout=20, follow_redirects=False, trust_env=False,
                      limits=httpx.Limits(max_keepalive_connections=0),
                      headers={'User-Agent': 'CareerWorkspace/0.2 (personal source reader)'}) as client:
        for _ in range(5):
            ip = public_url(url)
            original = urlsplit(url)
            netloc = '[' + ip + ']' if ':' in ip else ip
            if original.port:
                netloc += ':' + str(original.port)
            pinned = urlunsplit((original.scheme, netloc, original.path, original.query, ''))
            hostname = original.hostname.encode('idna').decode('ascii')
            host = '[' + hostname + ']' if ':' in hostname else hostname
            if original.port:
                host += ':' + str(original.port)
            # Connect to the already-validated address without second DNS lookup;
            # preserve original Host plus TLS SNI and certificate hostname checking.
            with client.stream('GET', pinned, headers={'Host': host}, extensions={'sni_hostname': hostname}) as response:
                if response.is_redirect:
                    location = response.headers.get('location')
                    if not location:
                        raise ValueError('Source redirect has no destination')
                    url = urljoin(url, location)
                    continue
                response.raise_for_status()
                content_type = response.headers.get('content-type', '').lower()
                if not any(kind in content_type for kind in ('text/html', 'text/plain', 'application/xhtml')):
                    raise ValueError('Source format not extracted; original link retained')
                raw = bytearray()
                for chunk in response.iter_bytes():
                    raw.extend(chunk)
                    if len(raw) > 2_000_000:
                        raise ValueError('Source exceeds 2 MB extraction limit')
                if 'html' not in content_type:
                    decoded = bytes(raw).decode(response.encoding or 'utf-8', errors='replace')
                    if not decoded.strip():
                        raise ValueError('Source returned no readable text; original link retained')
                    return {'text': decoded, 'coverage': 'retrieved_text', 'url': url}
                return extract_html(bytes(raw), url)
    raise ValueError('Too many redirects; link retained')
