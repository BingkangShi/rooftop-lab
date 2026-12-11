"""Adapters for the shared source watchlist; no autonomous scheduler."""
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from ..db import ROOT
from ..persistence import persist_source_documents


def collect(key, symbol=None, probe=False):
    if key == 'bilibili':
        from .bilibili_public import collect as creator_feed
        return creator_feed()
    from .news_feeds import FEEDS
    if key in FEEDS:
        from .news_feeds import collect as news
        return news(key)
    if key in ('goldman_public', 'jpmorgan_public', 'morganstanley_public'):
        from .public_research import collect as public
        return public(key, detail_limit=1 if probe else 3)
    if key == 'eastmoney_roll':
        from ..event_pipeline import fetch_news
        return fetch_news('sina' if key == 'sina_news' else key)
    if key == 'wscn_calendar':
        from .macro_calendar import refresh_macro_calendar
        day = datetime.now(timezone(timedelta(hours=8))) - timedelta(days=1 if probe else 0)
        return {**refresh_macro_calendar(day.strftime('%Y%m%d')), 'status':'SUCCESS'}
    if key == 'em_research':
        return research_reports()
    if key == 'em_fund_announcements':
        return fund_announcements(symbol or '588200')
    raise ValueError('SOURCE_ADAPTER_MISSING')


def research_reports():
    # Reuse the imported workbench's parser and bounded request, not its scheduler.
    path = ROOT / 'extensions/rooftop/runtime/app/data_sources/report_bulk.py'
    spec = importlib.util.spec_from_file_location('app.data_sources._shared_report_bulk', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    end = datetime.now().date(); begin = end - timedelta(days=30)
    raw = module._request_page(str(begin), str(end), 1, raw_response=True)
    def documents():
        payload = json.loads(raw)
        if not isinstance(payload.get('data'), list): raise ValueError('SOURCE_REPORT_SCHEMA_CHANGED')
        for doc in module._payload_to_documents(payload):
            meta = doc.setdefault('metadata', {})
            meta['source_key'] = 'em_research'
            stock_name = str(meta.get('股票简称') or '').strip()
            stock_code = str(meta.get('股票代码') or '').strip()
            org = str(meta.get('机构') or '').strip()
            researcher = str(meta.get('研究员') or '').strip()
            rating = str(meta.get('东财评级') or '').strip()
            rating_change = str(meta.get('评级变动') or '').strip()
            industry = str(meta.get('行业') or '').strip()
            pub_date = str(meta.get('日期') or doc.get('published_at') or '')[:10]
            url = str(doc.get('source_url') or '').strip()
            lines = []
            if stock_name or stock_code:
                target = f"{stock_name}（{stock_code}）" if (stock_name and stock_code) else (stock_name or stock_code)
                lines.append(f"- **研究标的**：{target}")
            if org:
                lines.append(f"- **研究机构**：{org}" + (f"（研究员：{researcher}）" if researcher else ""))
            elif researcher:
                lines.append(f"- **研究员**：{researcher}")
            if rating:
                lines.append(f"- **最新评级**：{rating}" + (f"（变动：{rating_change}）" if rating_change else ""))
            if industry:
                lines.append(f"- **所属行业**：{industry}")
            if pub_date:
                lines.append(f"- **发布日期**：{pub_date}")
            if url:
                lines.append(f"- **研报原文**：[查看东方财富研报 PDF]({url})")
            summary_parts = [p for p in (
                f"{stock_name}({stock_code})" if (stock_name and stock_code) else (stock_name or stock_code),
                f"机构：{org}" if org else "",
                f"评级：{rating}" if rating else "",
                f"行业：{industry}" if industry else "",
                f"研究员：{researcher}" if researcher else "",
            ) if p]
            summary = " | ".join(summary_parts)
            doc['body'] = "\n".join(lines) if lines else summary
            doc['summary'] = summary
            meta['summary'] = summary
            yield doc
    result = persist_source_documents('akshare', 'research_report_bulk', 'source_watchlist', documents(), raw, initialize_database=False)
    return {**result, 'status': 'SUCCESS' if result['rows'] else 'EMPTY', 'note': '近30天最新一页（最多100条），保存原文链接'}


def fund_announcements(symbol):
    import requests
    if not symbol.isdigit() or len(symbol) != 6: raise ValueError('SOURCE_INVALID_FUND_CODE')
    url = 'https://api.fund.eastmoney.com/f10/JJGG'
    with requests.get(url, params=dict(fundcode=symbol, pageIndex=1, pageSize=30, type=3),
                      headers={'Referer': 'https://fundf10.eastmoney.com/', 'User-Agent': 'Mozilla/5.0'},
                      timeout=(8,15), allow_redirects=False, stream=True) as response:
        if response.status_code != 200: raise ValueError('SOURCE_HTTP_' + str(response.status_code))
        raw = bytearray()
        for chunk in response.iter_content(65536):
            raw.extend(chunk)
            if len(raw) > 2_000_000: raise ValueError('SOURCE_RESPONSE_TOO_LARGE')
    raw = bytes(raw)
    def documents():
        payload = json.loads(raw)
        rows = payload.get('Data')
        if not isinstance(rows, list): raise ValueError('SOURCE_FUND_SCHEMA_CHANGED')
        for row in rows:
            report_id = str(row.get('ID') or row.get('REPORTID') or '')
            title = row.get('TITLE') or row.get('Title')
            if not title: raise ValueError('SOURCE_FUND_TITLE_MISSING')
            source_url = ('https://fund.eastmoney.com/gonggao/' + symbol + ',' + report_id + '.html'
                          if report_id.startswith('AN') else 'https://fundf10.eastmoney.com/jjgg_' + symbol + '_3.html')
            pub_date = str(row.get('PUBLISHDATEDesc') or row.get('PUBLISHDATE') or row.get('PUBLISH_DATE') or '')[:10]
            short_title = str(row.get('ShortTitle') or '').strip()
            category = str(row.get('NEWCATEGORY') or '基金公告').strip()
            lines = [f"- **基金代码**：{symbol}"]
            if short_title and short_title != title:
                lines.append(f"- **公告简称**：{short_title}")
            if category:
                lines.append(f"- **公告类别**：{category}")
            if pub_date:
                lines.append(f"- **发布日期**：{pub_date}")
            if report_id:
                lines.append(f"- **公告编号**：{report_id}")
            lines.append(f"- **原文链接**：[查看东方财富基金公告原文]({source_url})")
            summary = " | ".join(p for p in (
                f"基金代码：{symbol}",
                f"类别：{category}" if category else "",
                f"发布日期：{pub_date}" if pub_date else "",
                short_title or title,
            ) if p)
            yield dict(document_type='fund_announcement', title=title, body="\n".join(lines),
                       summary=summary[:240],
                       source_url=source_url,
                       source_item_id=symbol + ':' + report_id if report_id else symbol + ':' + title,
                       source_name='东方财富基金公告', published_at=row.get('PUBLISHDATE') or row.get('PUBLISH_DATE'),
                       metadata={'source_key':'em_fund_announcements', '基金代码':symbol, '报告ID':report_id,
                                 '公告类别':category, 'summary':summary[:240], 'provider_record':row})
    result = persist_source_documents('akshare', 'fund_announcement', symbol, documents(), raw, initialize_database=False)
    return {**result, 'status':'SUCCESS' if result['rows'] else 'EMPTY'}
