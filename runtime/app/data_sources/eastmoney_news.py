"""Eastmoney public news list, article text, and search of the resulting archive."""
import re
import time
from contextlib import closing
from urllib.parse import urlsplit

from ..db import connect
from ..persistence import persist_source_documents
from .news_feeds import clean, json_payload

LIST_URL = 'https://np-listapi.eastmoney.com/comm/web/getNewsByColumns'


def request(url, params=None):
    import requests
    from .sync_worker import allowed
    allowed()
    with requests.get(url, params=params, headers={'User-Agent': 'Mozilla/5.0',
             'Referer': 'https://finance.eastmoney.com/'}, timeout=(5, 15),
             stream=True, allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError('NEWS_HTTP_' + str(response.status_code))
        raw = bytearray()
        for chunk in response.iter_content(65536):
            raw.extend(chunk)
            if len(raw) > 3_000_000:
                raise ValueError('NEWS_RESPONSE_TOO_LARGE')
    return bytes(raw)


def article_url(value):
    parsed = urlsplit(str(value or ''))
    if parsed.scheme not in ('http', 'https') or parsed.hostname not in (
            'finance.eastmoney.com', 'stock.eastmoney.com') or parsed.username:
        return None
    if not re.fullmatch(r'/a/\d{12,30}\.html', parsed.path):
        return None
    return 'https://' + parsed.hostname + parsed.path


def list_documents(payload):
    rows = (payload.get('data') or {}).get('list')
    if not isinstance(rows, list):
        raise ValueError('NEWS_EASTMONEY_LIST_SCHEMA_CHANGED')
    for row in rows[:20]:
        if not isinstance(row, dict):
            continue
        link = article_url(row.get('uniqueUrl'))
        title = clean(row.get('title'))
        if not link or not title:
            continue
        yield dict(document_type='event_news', title=title, body=clean(row.get('summary')),
                   source_url=link, source_name=clean(row.get('mediaName')) or '东方财富',
                   source_item_id=str(row.get('code') or link.rsplit('/', 1)[-1][:-5]), published_at=row.get('showTime'),
                   metadata={'source_key': 'eastmoney_roll', 'content_stage': 'summary'})


def _save_news(docs, raw, query_key):
    """List/search excerpts share article identity and never replace full text."""
    with closing(connect()) as db:
        existing = {r['source_url']: r['id'] for r in db.execute("""SELECT id,source_url
            FROM source_documents WHERE json_extract(metadata_json,'$.source_key')
            IN ('eastmoney_roll','eastmoney_search')
            AND json_extract(metadata_json,'$.content_stage')='fulltext'""")}
    saved = persist_source_documents('eastmoney_news', 'news', query_key,
        [doc for doc in docs if doc['source_url'] not in existing], raw, initialize_database=False)
    saved['ids'] += [existing[doc['source_url']] for doc in docs if doc['source_url'] in existing]
    saved['ids'] = list(dict.fromkeys(saved['ids']))
    saved['rows'] = len(saved['ids'])
    return saved


def _extract_article_paragraphs(node):
    if not node:
        return ''
    for unwanted in node.select('script,style,nav,footer,header,form,button,.em_media_footer'):
        unwanted.decompose()
    for br in node.find_all('br'):
        br.replace_with('\n\n')
    for tag in node.find_all(['a', 'span', 'font', 'strong', 'b', 'em', 'i', 'u', 'sup', 'sub', 'small']):
        tag.unwrap()
    for tag in node.find_all(['p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'blockquote', 'div', 'tr']):
        tag.insert_before('\n\n')
        tag.insert_after('\n\n')
    raw_text = node.get_text('', strip=False)
    paragraphs = []
    for block in re.split(r'\n\s*\n+', raw_text):
        cleaned = re.sub(r'[ \t\u00a0\r\n]+', ' ', block).strip()
        cleaned = re.sub(r'(?<=[\u4e00-\u9fff0-9（《“])\s+(?=[\u4e00-\u9fff0-9，。；：！？）、）》”%])', '', cleaned)
        if cleaned and (not paragraphs or paragraphs[-1] != cleaned):
            paragraphs.append(cleaned)
    return '\n\n'.join(paragraphs)


def collect_latest(detail_limit=3):
    raw = request(LIST_URL, dict(client='web', biz='web_news_col', column='345', order=1,
        needInteractData=0, page_index=1, page_size=20, req_trace=str(time.time_ns()),
        fields='code,showTime,title,mediaName,summary,image,url,uniqueUrl,Np_dst', types='1,20'))
    docs = list(list_documents(json_payload(raw)))
    stored = _save_news(docs, raw, 'latest')
    fulltext = 0
    from bs4 import BeautifulSoup
    for doc in docs[:detail_limit]:
        try:
            body_raw = request(doc['source_url'])
            soup = BeautifulSoup(body_raw, 'html.parser')
            node = soup.select_one('#ContentBody') or soup.select_one('.txtinfos')
            body = _extract_article_paragraphs(node)
            if len(body) < 60:
                continue
            detailed = dict(doc, body=body, metadata={**doc['metadata'], 'content_stage': 'fulltext'})
            persist_source_documents('eastmoney_news', 'news', doc['source_item_id'],
                                     [detailed], body_raw, initialize_database=False)
            fulltext += 1
        except (ValueError, OSError):
            continue
    return {**stored, 'status':'SUCCESS' if stored['rows'] else 'EMPTY', 'fulltext':fulltext,
            'retrieval_mode':'public_news_list', 'source':'eastmoney_roll'}


def search(keyword):
    if not isinstance(keyword, str) or not keyword.strip() or len(keyword) > 80:
        raise ValueError('NEWS_INVALID_QUERY')
    keyword = keyword.strip()
    latest = {'rows': 0, 'fulltext': 0}
    collection_error = None
    try:
        latest = collect_latest()
    except PermissionError:
        raise
    except (ValueError, OSError) as exc:
        collection_error = str(exc) if isinstance(exc, ValueError) and str(exc).startswith('NEWS_') else 'NEWS_EASTMONEY_LATEST_UNAVAILABLE'
    # Search archived news, including previous batches, not just the newest page.
    with closing(connect()) as db:
        rows = db.execute('''SELECT d.id FROM source_documents d
            WHERE json_extract(d.metadata_json,'$.source_key') IN ('eastmoney_roll','eastmoney_search') AND d.document_type='event_news'
            AND (instr(d.title,?)>0 OR instr(d.body,?)>0) ORDER BY d.id DESC LIMIT 100''',
            (keyword, keyword)).fetchall()
    return dict(status='SUCCESS' if rows else 'EMPTY', rows=len(rows), ids=[r[0] for r in rows],
                collected_rows=latest['rows'], fulltext=latest['fulltext'], query=keyword,
                retrieval_mode='local_archive_search',
                collection_error=collection_error,
                note='检索本地已存东财新闻；本次采集 ' + str(latest['rows']) + ' 条')
