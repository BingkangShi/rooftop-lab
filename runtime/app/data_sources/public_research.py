"""Bounded collectors for banks' free public research pages."""
from contextlib import closing
import hashlib
import json
from urllib.parse import urljoin, urlsplit, urlunsplit

from ..db import connect
from ..persistence import persist_source_documents

SITES = {
    'goldman_public': ('高盛公开研究', 'https://www.goldmansachs.com/insights/goldman-sachs-research',
                      ('/insights/articles/', '/insights/goldman-sachs-research/')),
    'jpmorgan_public': ('摩根大通公开研究', 'https://www.jpmorgan.com/insights/research',
                       ('/insights/global-research/',)),
    'morganstanley_public': ('摩根士丹利公开研究', 'https://www.morganstanley.com/insights',
                            ('/insights/articles/', '/ideas/')),
}


def approved_url(code, url):
    base = urlsplit(SITES[code][1]); target = urlsplit(url)
    return (target.scheme == 'https' and target.hostname == base.hostname and not target.username
            and not target.password and target.port in (None, 443))


def read(code, url):
    import requests
    from .market import _raw_path
    from .sync_worker import allowed
    for _ in range(3):
        allowed()
        if not approved_url(code, url):
            raise ValueError('RESEARCH_REDIRECT_OUTSIDE_SOURCE')
        with requests.get(url, headers={'User-Agent':'Mozilla/5.0 RoofTopResearch/1.0'},
                          timeout=(8, 15), allow_redirects=False, stream=True) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers.get('Location', ''))
                continue
            if response.status_code != 200:
                raise ValueError('RESEARCH_HTTP_' + str(response.status_code))
            raw = bytearray()
            for chunk in response.iter_content(65536):
                raw.extend(chunk)
                if len(raw) > 8_000_000:
                    raise ValueError('RESEARCH_RESPONSE_TOO_LARGE')
            raw = bytes(raw)
            path = _raw_path(code, 'public_research', suffix='html')
            path.write_bytes(raw)
            return raw, url, str(path)
    raise ValueError('RESEARCH_REDIRECT_LIMIT')


def links(code, raw, url):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(raw, 'html.parser'); found = {}
    for a in soup.find_all('a', href=True):
        target = urlsplit(urljoin(url, a['href']))
        link = urlunsplit((target.scheme, target.netloc, target.path, '', ''))
        if not approved_url(code, link) or link.rstrip('/') == SITES[code][1].rstrip('/'):
            continue
        if not any(target.path.startswith(prefix) and target.path[len(prefix):].strip('/') for prefix in SITES[code][2]):
            continue
        title = a.get_text(' ', strip=True)
        if len(title) < 12 or len(title) > 600:
            continue
        found.setdefault(link, title)
    return list(found.items())[:30]


def sitemap_links(raw):
    from xml.etree import ElementTree as ET
    if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
        raise ValueError('RESEARCH_INVALID_SITEMAP')
    root = ET.fromstring(raw)
    entries = []
    for node in root.findall('{*}url'):
        url = node.findtext('{*}loc') or ''
        if approved_url('goldman_public', url) and urlsplit(url).path.startswith('/insights/articles/'):
            entries.append((node.findtext('{*}lastmod') or '', url))
    entries.sort(reverse=True)
    return [(url, urlsplit(url).path.rstrip('/').rsplit('/', 1)[-1].replace('-', ' '))
            for _, url in entries[:30]]


def article(code, raw, url):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(raw, 'html.parser')
    for script in soup.find_all('script', type='application/ld+json'):
        try:
            value = json.loads(script.string or '')
        except ValueError:
            continue
        records = value if isinstance(value, list) else [value]
        while records:
            record = records.pop()
            if isinstance(record, dict):
                if record.get('isAccessibleForFree') in (False, 'false'):
                    raise ValueError('RESEARCH_PAYWALL')
                records.extend(v for v in record.values() if isinstance(v, (dict,list)))
            elif isinstance(record, list):
                records.extend(record)
    title = soup.find('h1') or soup.find('title')
    title = title.get_text(' ', strip=True) if title else ''
    if not title or any(s in title.lower() for s in ('access denied', 'sign in', 'log in', 'subscribe', 'error', 'not found')):
        raise ValueError('RESEARCH_NOT_PUBLIC_ARTICLE')
    main = soup.find('main') or soup.body
    if not main:
        raise ValueError('RESEARCH_NO_ARTICLE_BODY')
    for e in main.select('script,style,nav,header,footer,form,button,[data-gs-uitk-component^="navigation"],[data-gs-uitk-component="footer"]'):
        e.decompose()
    sections = main.select('.cmp-text') if code == 'jpmorgan_public' else []
    paragraphs = [e.get_text(' ', strip=True) for section in (sections or [main])
                  for e in section.select('h2,h3,p,li')]
    body = '\n\n'.join(dict.fromkeys(p for p in paragraphs if len(p) > 35))
    if len(body) < 400:
        raise ValueError('RESEARCH_NO_ARTICLE_BODY')
    published = soup.find('meta', property='article:published_time') or soup.find('meta', attrs={'name':'date'})
    pdfs = list(dict.fromkeys(urljoin(url,a['href']) for a in main.find_all('a',href=True)
                             if urlsplit(a['href']).path.lower().endswith('.pdf') and approved_url(code,urljoin(url,a['href']))))
    return dict(document_type='public_research', title=title, body=body, source_url=url,
                source_name=SITES[code][0], published_at=published.get('content') if published else None,
                metadata={'source_key':code, 'content_level':'public_article', 'pdf_links':pdfs,
                          'article_sha256':hashlib.sha256(raw).hexdigest()})


def collect(code, detail_limit=3):
    from ..data_sync import now
    name, url, _ = SITES[code]
    discovery = 'https://www.goldmansachs.com/sitemap-1.xml' if code == 'goldman_public' else url
    raw, url, raw_path = read(code, discovery)
    entries = sitemap_links(raw) if code == 'goldman_public' else links(code, raw, url)
    if not entries:
        raise ValueError('RESEARCH_NO_PUBLIC_LINKS')
    with closing(connect()) as db:
        existing = {r['source_url'] for r in db.execute("SELECT source_url FROM source_documents WHERE document_type='public_research' AND json_extract(metadata_json,'$.source_key')=?",(code,))}
    index = [dict(document_type='research_index',title=title,body='',source_url=link,source_name=name,
                  observed_at=now(),metadata={'source_key':code,'content_level':'index'})
             for link,title in entries if link not in existing]
    saved = persist_source_documents(code,'source_watchlist',code,index,raw,initialize_database=False)
    results=[];errors=[]
    candidates = [link for link,_ in entries if link not in existing][:detail_limit]
    # Recheck one known article when all index members are already archived.
    if not candidates:candidates=[entries[0][0]]
    for link in candidates:
        try:
            article_raw, final_url, _ = read(code,link)
            doc=article(code,article_raw,final_url)
            results.append(persist_source_documents(code,'source_watchlist',code,[doc],article_raw,initialize_database=False))
        except (ValueError,RuntimeError) as exc:
            errors.append({'url':link,'error':str(exc)[:100]})
        except Exception as exc:
            errors.append({'url':link,'error':type(exc).__name__})
    return dict(status='SUCCESS' if results else 'FAILED',rows=saved['rows']+sum(r['rows'] for r in results),
                articles=sum(r['rows'] for r in results),index_rows=saved['rows'],raw_path=raw_path,
                checked_url=results and candidates[0],errors=errors)
