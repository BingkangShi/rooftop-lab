"""Bounded public feeds. Preserve publisher links and raw responses, not just titles."""
from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from ..persistence import persist_source_documents

FEEDS = {
    'ths_news': ('https://news.10jqka.com.cn/tapp/news/push/stock', {'page': 1, 'tag': '', 'track': 'website'}),
    'sina_news': ('https://zhibo.sina.com.cn/api/zhibo/feed', {'page': 1, 'page_size': 20, 'zhibo_id': 152, 'tag_id': 0, 'dire': 'f', 'dpc': 1, 'pagesize': 20, 'type': 1}),
    'jin10_news': ('https://www.jin10.com/flash_newest.js', {}),
    'xueqiu_news': ('https://xueqiu.com/statuses/livenews/list.json', {'since_id': -1, 'count': 20}),
}
NAMES = {'ths_news': '同花顺财经快讯', 'sina_news': '新浪财经快讯', 'jin10_news': '金十公开快讯', 'xueqiu_news': '雪球快讯'}


def clean(value, preserve_paragraphs=False):
    raw = str(value or '')
    if preserve_paragraphs:
        raw = re.sub(r'(?i)<br\s*/?>|</p>\s*<p[^>]*>|</div>\s*<div[^>]*>', '\n\n', raw)
    text = html.unescape(re.sub('<[^>]*>', '', raw)).strip()
    text = re.sub(r'^\s*(?:（事实）|\(事实\))\s*', '', text)
    if not preserve_paragraphs:
        return re.sub(r'\s+', ' ', text).strip()
    blocks = [re.sub(r'[ \t\r]+', ' ', b).strip() for b in re.split(r'\n\s*\n+', text) if b.strip()]
    out = []
    for b in blocks:
        if len(b) >= 260 and '\n' not in b:
            # Split multi-item or long wire dispatches into natural paragraphs
            parts = re.split(r'(?<=[。！？；])\s*(?=(?:[0-9]{1,2}[、.．]\s*[^\d]|[①②③④⑤⑥⑦⑧⑨⑩]|【[^】]{2,30}】))', b)
            parts = [p.strip() for p in parts if p.strip()]
            if len(parts) > 1:
                out.extend(parts)
                continue
            sents = [s.strip() for s in re.findall(r'[^。！？]+[。！？]?', b) if s.strip()]
            if len(sents) >= 4:
                for idx in range(0, len(sents), 3):
                    out.append(''.join(sents[idx:idx + 3]).strip())
                continue
        out.append(b)
    return '\n\n'.join(out)


def json_payload(raw):
    text = raw.decode('utf-8-sig').strip()
    if text.startswith(('{', '[')):
        return json.loads(text)
    match = re.fullmatch(r'[\w$]+\s*\((.*)\)\s*;?', text, re.S)
    if not match:
        raise ValueError('NEWS_RESPONSE_NOT_JSON')
    return json.loads(match[1])


def timestamp(value):
    if isinstance(value, (float, int)) or str(value).isdigit():
        number = float(value)
        return datetime.fromtimestamp(number / 1000 if number > 1e11 else number, timezone.utc).isoformat()
    value = str(value or '').strip()
    if not value:
        return None
    try:
        date = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return date.isoformat() if date.tzinfo else value + '+08:00'
    except ValueError:
        return None


def documents(key, raw):
    text = raw.decode('utf-8-sig').strip()
    if key == 'jin10_news':
        match = re.fullmatch(r'var\s+newest\s*=\s*(\[.*\])\s*;?', text, re.S)
        if not match:
            raise ValueError('NEWS_JIN10_SCHEMA_CHANGED')
        rows = json.loads(match[1])
    else:
        data = json_payload(raw)
        if key == 'ths_news': rows = data.get('data', {}).get('list')
        elif key == 'sina_news': rows = data.get('result', {}).get('data', {}).get('feed', {}).get('list')
        else:
            if data.get('error_code'):
                raise ValueError('NEWS_XUEQIU_LOGIN_REQUIRED')
            rows = data.get('items')
    if not isinstance(rows, list):
        raise ValueError('NEWS_FEED_SCHEMA_CHANGED')
    for row in rows[:50]:
        item_id = str(row.get('id') or '')
        if not item_id:
            continue
        if key == 'ths_news':
            title, body, date, link = row.get('title'), row.get('digest'), row.get('rtime'), row.get('url')
        elif key == 'sina_news':
            title = body = row.get('rich_text')
            date, link = row.get('create_time'), 'https://finance.sina.com.cn/7x24/?id=' + item_id
        elif key == 'jin10_news':
            content = row.get('data') or {}
            title, body = content.get('title') or content.get('content'), content.get('content')
            date, link = row.get('time'), 'https://flash.jin10.com/detail/' + item_id
        else:
            title, body = row.get('title') or row.get('text'), row.get('text') or row.get('description')
            date, link = row.get('created_at'), row.get('target') or row.get('url') or 'https://xueqiu.com/livenews#' + item_id
        title, body = clean(title), clean(body, preserve_paragraphs=True)
        if not title:
            continue
        body = body or title
        summary = body[:240]
        if not isinstance(link, str) or urlsplit(link).scheme not in ('http', 'https'):
            link = FEEDS[key][0]
        yield dict(document_type='event_news', title=title[:240], body=body, summary=summary, source_url=link,
                   source_name=NAMES[key], source_item_id=item_id, published_at=timestamp(date),
                   metadata={'source_key': key, 'summary': summary, 'provider_record': row})


def collect(key):
    import requests
    from .sync_worker import allowed
    allowed()
    url, params = FEEDS[key]
    headers = {'User-Agent': 'Mozilla/5.0', 'Referer': url}
    if key == 'xueqiu_news' and os.environ.get('ARGUS_XUEQIU_COOKIE_FILE'):
        # A user-exported cookie string; never copy it into the database or error text.
        path = Path(os.environ['ARGUS_XUEQIU_COOKIE_FILE']).expanduser().resolve()
        from ..db import ROOT
        if path.is_relative_to(ROOT.resolve()):
            raise ValueError('NEWS_COOKIE_FILE_MUST_BE_OUTSIDE_PROJECT')
        cookie = path.read_text(encoding='utf-8').strip()
        if '\n' in cookie or '\r' in cookie or len(cookie) > 20000:
            raise ValueError('NEWS_INVALID_COOKIE_FILE')
        headers['Cookie'] = cookie
    raw = bytearray()
    with requests.get(url, params=params, headers=headers, timeout=(5, 12), stream=True, allow_redirects=False) as response:
        if key == 'xueqiu_news' and response.status_code in (400, 401, 403):
            raise ValueError('NEWS_XUEQIU_LOGIN_REQUIRED')
        if response.status_code != 200:
            raise ValueError('NEWS_HTTP_' + str(response.status_code))
        for chunk in response.iter_content(65536):
            raw.extend(chunk)
            if len(raw) > 3_000_000:
                raise ValueError('NEWS_RESPONSE_TOO_LARGE')
    result = persist_source_documents(key, 'news', 'latest', documents(key, bytes(raw)), bytes(raw), initialize_database=False)
    return {**result, 'status': 'SUCCESS' if result['rows'] else 'EMPTY', 'source': key}
