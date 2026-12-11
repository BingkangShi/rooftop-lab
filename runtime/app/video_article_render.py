"""Readable video articles, separate from timestamped source evidence."""
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import PurePosixPath
import re
from urllib.parse import urlsplit


RENDER_VERSION = 'paragraph-article-1'
BOILERPLATE = re.compile(r'^(?:本视频仅供个人学习参考[，,]?不构成任何投资建议[。.!]?|投资有风险[，,]决策需谨慎[。.!]?)$')
TOPIC_START = re.compile(r'^(?:首先|其次|最后|另外|另一方面|接下来|下面|至于|回到|再看|换个角度|好[，,]?我们再看|而且后面)')


def _text(segment):
    return re.sub(r'\s+', ' ', str(segment.get('text') or '')).strip()


def _join_segments(segments):
    text = ''
    previous = None
    for segment in segments:
        part = _text(segment)
        if previous and text.endswith('。'):
            # A chunk boundary can add a full stop inside an unfinished clause.
            gap = float(segment.get('start', 0)) - float(previous.get('end', 0))
            boundary = float(previous.get('end', 0)) % 60
            unfinished = re.search(r'(?:的|与|和|及|投资|如果[^，。！？]{1,35})。$', text)
            if 0 <= gap < .5 and (boundary > 59.5 or boundary < .2) and unfinished:
                text = text[:-1]
        separator = ' ' if text and part and text[-1].isascii() and part[0].isascii() else ''
        text += separator + part
        previous = segment
    return text


def article_paragraphs(transcript):
    """Merge adjacent speech into paragraphs without rewriting facts or numbers."""
    segments = [(index + 1, segment) for index, segment in enumerate(transcript.get('segments', []))
                if _text(segment) and not BOILERPLATE.fullmatch(_text(segment))]
    groups = transcript.get('paragraph_groups')
    expected = [index for index, _ in segments]
    if isinstance(groups, list) and groups and all(isinstance(group, list) and group for group in groups):
        # Optional upstream grouping only selects contiguous source sentence IDs.
        flat = [index for group in groups for index in group]
        all_ids = list(range(1, len(transcript.get('segments', [])) + 1))
        if flat == all_ids and all(type(index) is int for index in flat):
            by_id = dict(segments)
            grouped = [[(index, by_id[index]) for index in group if index in by_id] for group in groups]
        else:
            grouped = []
    else:
        grouped = []
    if not grouped:
        grouped = []
        block = []
        length = 0
        for index, segment in segments:
            text = _text(segment)
            pause = float(segment.get('start', 0)) - float(block[-1][1].get('end', 0)) if block else 0
            if block and ((length >= 120 and (TOPIC_START.match(text) or pause >= 2.5))
                          or (length >= 200 and length + len(text) > 350)):
                grouped.append(block)
                block, length = [], 0
            block.append((index, segment))
            length += len(text)
        if block:
            if grouped and length < 90 and not TOPIC_START.match(_text(block[0][1])):
                grouped[-1].extend(block)
            else:
                grouped.append(block)
    output = []
    for group in grouped:
        if not group:
            continue
        items = [segment for _, segment in group]
        output.append({'text': _join_segments(items), 'segment_ids': [index for index, _ in group],
                       'start': float(items[0].get('start', 0)), 'end': float(items[-1].get('end', 0))})
    assert [index for group in output for index in group['segment_ids']] == expected
    return output


def _local_figure(figure):
    name = str(figure.get('file') or '')
    return name and '/' not in name and '\\' not in name and ':' not in name and PurePosixPath(name).suffix.lower() in ('.jpg', '.jpeg', '.png')


def article_blocks(transcript, figures):
    paragraphs = article_paragraphs(transcript)
    blocks = [{'paragraph': paragraph, 'figures': []} for paragraph in paragraphs]
    if not blocks:
        return []
    for figure in sorted((item for item in figures if _local_figure(item)), key=lambda item: float(item.get('time', 0))):
        moment = float(figure.get('time', 0))
        block = next((item for item in blocks if moment <= item['paragraph']['end']), blocks[-1])
        block['figures'].append(figure)
    return blocks


def display_date(value):
    if value in (None, ''):
        return '未记录'
    try:
        date = datetime.fromtimestamp(value, timezone.utc) if isinstance(value, (int, float)) else datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return date.astimezone(timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M')
    except (ValueError, OverflowError, TypeError):
        return '未记录'


def _source_url(source):
    try:
        parsed = urlsplit(str(source))
    except ValueError:
        return ''
    return str(source) if parsed.scheme in ('https', 'http') and parsed.netloc else ''


def render_html(title, source, transcript, figures, *, source_name='土豆看财报', published_at=None, generated_at=None):
    source = _source_url(source)
    content = []
    for block in article_blocks(transcript, figures):
        content.append(f'<p class="article-paragraph">{escape(block["paragraph"]["text"])}</p>')
        for figure in block['figures']:
            caption = str(figure.get('verification', {}).get('chart_text') or '')
            content.append(f'<figure><img loading="lazy" src="{escape(figure["file"], quote=True)}" alt="视频图表">'
                           + (f'<figcaption>{escape(caption)}</figcaption>' if caption else '') + '</figure>')
    summary = str(transcript.get('summary') or '').strip()
    source_label = escape(source_name + '原视频')
    if source:
        source_label = f'<a href="{escape(source, quote=True)}" target="_blank" rel="noopener noreferrer">{source_label}</a>'
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src \'self\' data:; style-src \'unsafe-inline\'">'
            f'<title>{escape(title)}</title><style>'
            'body{max-width:1000px;margin:32px auto;padding:0 20px;background:#f3f7fc;color:#142337;font:17px/1.85 system-ui}'
            'h1{font-size:22px;line-height:1.55;margin:0 0 14px}h2{font-size:18px;line-height:1.6;margin:28px 0 12px}'
            '.article-meta{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:13px;line-height:1.8;margin:0 0 24px}'
            '.article-paragraph{margin:0 0 20px;text-align:justify}figure{margin:24px 0 30px;padding:12px;background:white;border-radius:12px}'
            'img{display:block;width:auto;max-width:100%;height:auto;margin:auto}a{color:#175da0}figcaption{font-size:13px;line-height:1.7;margin-top:10px}'
            '@media(max-width:450px){body{margin:16px auto;padding:0 12px;font-size:15px}h1{font-size:20px}h2{font-size:17px}.article-meta{display:block}.article-meta span{display:block}}'
            '</style></head><body><article>'
            f'<h1>{escape(title)}</h1><div class="article-meta"><span>来源：{source_label}</span>'
            f'<span>原视频发布日期：{display_date(published_at)}</span><span>文章生成日期：{display_date(generated_at)}</span></div>'
            + (f'<section><h2>作者观点摘要</h2><p>{escape(summary)}</p></section>' if summary else '')
            + '<section><h2>讲解与图表</h2>' + ''.join(content) + '</section></article></body></html>')


def render_markdown(title, source, transcript, figures, *, source_name='土豆看财报', published_at=None, generated_at=None):
    source = _source_url(source)
    label = f'[{source_name}]({source})' if source else source_name
    lines = ['# ' + title, '', f'来源：{label} · 原视频发布日期：{display_date(published_at)} · 文章生成日期：{display_date(generated_at)}', '']
    if transcript.get('summary'):
        lines.extend(['## 作者观点摘要', '', transcript['summary'], ''])
    lines.extend(['## 讲解与图表', ''])
    for block in article_blocks(transcript, figures):
        lines.extend([block['paragraph']['text'], ''])
        for figure in block['figures']:
            lines.extend([f'![视频图表]({figure["file"]})', ''])
            caption = str(figure.get('verification', {}).get('chart_text') or '')
            if caption:
                lines.extend([caption, ''])
    return '\n'.join(lines)
