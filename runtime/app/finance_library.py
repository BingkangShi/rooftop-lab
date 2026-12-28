"""Full-text coordinates with investment-target neighboring-document links."""
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import threading
import time
from copy import deepcopy

from .db import DATA_LAKE, connect

TYPES = ('fund_announcement','broker_research','sec_filing_index','macro_calendar','public_research',
         'research_index','event_news','a_share_news','social_article','social_video_metadata','social_video_article',
         'industry_news','research_report','video_article')
CATEGORY_LABELS = {
    'social_video_article': 'UP主视频图文',
    'video_article': 'UP主视频图文',
    'social_article': 'UP主图文',
    'broker_research': '券商研报',
    'research_report': '深度研报',
    'public_research': '财报与官方研究',
    'fund_announcement': '基金公告',
    'event_news': '财经快讯',
    'a_share_news': '财经快讯',
    'industry_news': '行业资讯',
    'macro_calendar': '宏观日历',
    'social_video_metadata': 'UP主视频',
    'sec_filing_index': '监管公告',
    'research_index': '研究目录',
}
_SHANGHAI = timezone(timedelta(hours=8))
THEMES = {
    '科技与人工智能': '人工智能 算力 芯片 半导体 科技 光模块 软件 机器人 AI GPU 模型'.split(),
    '银行与金融': '银行 保险 证券 券商 信贷 金融 存款'.split(),
    '能源与原材料': '石油 原油 煤炭 天然气 能源 有色 铜 铝 稀土 黄金 钢铁'.split(),
    '宏观与政策': '央行 美联储 利率 降息 加息 通胀 GDP PMI 就业 关税 国债 经济'.split(),
    '消费与医药': '消费 食品 白酒 零售 旅游 医药 医疗 生物 创新药'.split(),
    '地产与基建': '地产 房地产 建筑 基建 水泥 工程'.split(),
    '制造与交通': '汽车 电池 光伏 风电 储能 制造 设备 航运 航空 运输 军工'.split(),
    '市场与基金': '市场 指数 股市 基金 ETF 红利 恒生 港股 美股 上证 创业板'.split(),
}
_lock = threading.Lock()
_cached = None
_refresh_thread = None
_requested = None
_refresh_retry_at = 0.
_refresh_next_at = 0.
_refresh_error = None
REFRESH_RETRY_SECONDS = 30
PENDING_REFRESH_SECONDS = 10
MAX_SCATTER_NODES = 5500
MAX_SCATTER_EDGES = 1800
SWR_STALE_SECONDS = 60.0
SWR_RETRY_COOLDOWN_SECONDS = 20.0
_delta_sync_lock = threading.Lock()
_delta_sync_inflight = False
_delta_sync_last_attempt_mono = 0.0
_delta_sync_last_error = None
METHOD = 'full-text embedding / t-SNE; investment target chronological neighbor edges'
INDEX_VERSION = 'article-embedding-entities-3'
COLORS = ['#004E89','#8B5AA8','#DA793B','#16836E','#C44969','#8A7131','#5676B5','#C34B36','#6E7781']


def _clean_time(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace('Z', '+00:00'))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(_SHANGHAI)
        return parsed.strftime('%Y-%m-%d %H:%M')
    except (ValueError, TypeError, OverflowError):
        pass
    match = re.match(r'^(\d{4}-\d{2}-\d{2})[T\s](\d{2}:\d{2})', text)
    if match:
        return f'{match.group(1)} {match.group(2)}'
    if re.match(r'^\d{4}-\d{2}-\d{2}$', text):
        return f'{text} 00:00'
    return text[:16]


def _fallback_xy(row, cluster_index=8):
    """Deterministic fallback coordinates within [-0.85, 0.85] arranged by category/topic cluster."""
    digest = hashlib.sha256(f"{row.get('id')}:{row.get('document_type')}:{row.get('title','')}".encode('utf-8')).digest()
    angle = (int(cluster_index) % 9) * (2 * math.pi / 9.0) + ((digest[0] / 255.0) - 0.5) * 0.55
    radius = 0.32 + (digest[1] / 255.0) * 0.46
    jitter_x = ((digest[2] / 255.0) - 0.5) * 0.12
    jitter_y = ((digest[3] / 255.0) - 0.5) * 0.12
    x = max(-0.85, min(0.85, math.cos(angle) * radius + jitter_x))
    y = max(-0.85, min(0.85, math.sin(angle) * radius + jitter_y))
    return (round(x, 4), round(y, 4))


def _dominant_topic(row):
    title=(row.get('title') or '').casefold()
    body=(row.get('body') or row.get('summary') or row.get('preview') or '')[:2400].casefold()
    def count(text, word):
        return len(re.findall(r'\b'+re.escape(word.casefold())+r'\b',text)) if word.isascii() else text.count(word)
    scores=[sum(5*count(title,w)+min(4,count(body,w)) for w in words) for words in THEMES.values()]
    best=max(range(len(scores)),key=scores.__getitem__)
    return str(best if scores[best] else len(THEMES))


def _relationships(rows):
    from .article_entities import relationships
    return relationships(rows)


def _layout(rows,edges):
    from .data_backend_client import article_projection
    identifiers={f"source-document:{r['id']}": r['id'] for r in rows}
    response=article_projection(list(identifiers))
    positions={}
    for point in response.get('points',[]):
        identifier=point.get('record_id')
        if identifier not in identifiers:raise ValueError('文章向量坐标包含未知编号')
        position=tuple(float(point[axis]) for axis in ('x','y'))
        if not all(math.isfinite(v) for v in position):raise ValueError('文章向量坐标无效')
        positions[identifiers[identifier]]=position
    pending={identifiers[value] for value in response.get('pending_record_ids',[]) if value in identifiers}
    if set(positions)|pending!=set(identifiers.values()):raise ValueError('文章向量坐标不完整')
    degrees=Counter(value for edge in edges for value in (edge['source'],edge['target']))
    return positions,{r['id']:degrees[r['id']] for r in rows},pending


def _timestamp(row):
    for value in (row.get('_raw_published_at'), row.get('published_at'), row.get('_raw_captured_at'), row.get('captured_at'), row.get('created_at')):
        try:
            parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=_SHANGHAI)
            return parsed.timestamp()
        except (ValueError, TypeError, OverflowError):
            continue
    return 0


def _decode(row):
    row = dict(row)
    structured = row.pop('metadata', {})
    structured = structured if isinstance(structured, dict) else {}
    encoded = row.pop('metadata_json', None)
    try: decoded = json.loads(encoded) if isinstance(encoded, str) and encoded else {}
    except (ValueError,TypeError): decoded = {}
    decoded = decoded if isinstance(decoded, dict) else {}
    meta = {**decoded, **structured}
    row['metadata'] = meta
    for field in ('title', 'body'):
        row[field] = row.get(field) if isinstance(row.get(field), str) else ''
    for field in ('source_url', 'source_name', 'published_at', 'captured_at'):
        row.setdefault(field, None)
    doc_type = str(row.get('document_type') or '')
    row['category_label'] = CATEGORY_LABELS.get(doc_type, '财经资料')
    author = (
        row.get('author')
        or meta.get('author')
        or meta.get('uploader')
        or meta.get('creator')
        or meta.get('account_name')
        or row.get('source_name')
        or ''
    )
    row['author'] = str(author).strip()
    raw_pub = row.get('published_at') or row.get('event_time') or meta.get('published_at') or meta.get('publish_time') or row.get('captured_at')
    raw_cap = row.get('captured_at') or row.get('acquired_at') or row.get('created_at') or meta.get('created_at') or row.get('updated_at') or raw_pub
    raw_created = row.get('created_at') or meta.get('created_at') or row.get('captured_at') or row.get('acquired_at') or row.get('updated_at') or raw_pub
    row['_raw_published_at'] = raw_pub
    row['_raw_captured_at'] = raw_cap
    row['published_at'] = _clean_time(raw_pub)
    row['captured_at'] = _clean_time(raw_cap)
    row['created_at'] = _clean_time(raw_created) or row['captured_at'] or row['published_at']
    if row.get('preview') is None:
        raw_preview = row.get('summary') or meta.get('summary') or row.get('body') or ''
        row['preview'] = ' '.join(str(raw_preview).split())[:180]
    if row.get('has_article_html') is None:
        row['has_article_html'] = bool(meta.get('html_path') or meta.get('artifact_id') or row.get('artifact_id'))
    if not isinstance(row.get('content_hash'), str) or not row['content_hash'].strip():
        row['content_hash'] = _content_digest(row)
    return row


def _content_digest(row):
    """Compare actual title/body text, even if an upstream hash is absent or stale."""
    return hashlib.sha256(json.dumps([row['title'], row['body']], ensure_ascii=False,
                                    separators=(',', ':')).encode('utf-8')).hexdigest()


def _rows():
    from .data_backend_client import source_documents
    remote_rows = None if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1" else source_documents()
    if remote_rows is not None:
        rows=[_decode(r) for r in remote_rows if r.get('document_type') in TYPES]
    else:
        with closing(connect()) as conn:
            rows = [_decode(r) for r in conn.execute(
                'SELECT id,title,body,document_type,source_name,source_url,published_at,captured_at,content_hash,metadata_json '
                'FROM source_documents WHERE document_type IN ('+','.join('?' for _ in TYPES)+') '
                'ORDER BY COALESCE(published_at,captured_at) DESC,id DESC', TYPES)]
    # A converted video replaces its metadata card in this view, not in storage.
    converted = {r['source_url'].rstrip('/') for r in rows if r['document_type']=='social_video_article' and r['source_url']}
    rows = [r for r in rows if not (r['document_type']=='social_video_metadata' and (r['source_url'] or '').rstrip('/') in converted)]
    seen=set(); unique=[]
    for row in rows:
        key=(row['document_type'],(row['source_url'] or '').rstrip('/'),row['title'],_content_digest(row)) if row['source_url'] else ('id',row['id'])
        if key in seen: continue
        seen.add(key); unique.append(row)
    return sorted(unique, key=lambda r: (_timestamp(r), r['id']), reverse=True)


def build(rows):
    if not rows:return dict(nodes=[],clusters=[],edges=[])
    from threadpoolctl import threadpool_limits
    rows=[_decode(r) if 'category_label' not in r else dict(r) for r in sorted(rows,key=lambda r:r['id'])]
    with threadpool_limits(limits=2):
        edges=_relationships(rows)
        positions,degrees,pending=_layout(rows,edges)
    ready_ids=set(positions)
    # Pending coordinates do not break the neighbor chain of visible articles.
    edges=_relationships([row for row in rows if row['id'] in ready_ids])
    degrees=Counter(value for edge in edges for value in (edge['source'],edge['target']))
    library_total=len(rows)
    topics=[_dominant_topic(r) for r in rows]
    counts=Counter(topics)
    labels=[*THEMES,'综合财经']
    clusters=[dict(id=str(i),label=label,count=counts[str(i)],color=COLORS[i])
              for i,label in enumerate(labels) if counts[str(i)]]
    from .article_entities import extract
    built_nodes=[]
    for r,topic in zip(rows,topics):
        has_pos=r['id'] in positions and r['id'] not in pending
        xy=positions[r['id']] if has_pos else _fallback_xy(r,int(topic))
        built_nodes.append(dict(
            r,cluster=topic,x=xy[0],y=xy[1],
            embedding_pending=not has_pos,
            degree=degrees[r['id']],entities=extract(r),entity_digest=_entity_digest(r)
        ))
    return dict(nodes=built_nodes,
                clusters=clusters,edges=edges,pending_count=len(pending),library_total=library_total)


def _entity_digest(row):
    from .article_entities import VERSION, structured_signature, investment_signature
    return hashlib.sha256(json.dumps([VERSION,row['title'],row['body'],row.get('source_name'),structured_signature(row), investment_signature(row)],
                                    ensure_ascii=False).encode()).hexdigest()


def _signature(rows):
    from .article_entities import VERSION as entity_version, structured_signature, investment_signature
    return hashlib.sha256(json.dumps([INDEX_VERSION,entity_version,
        sorted((r['id'],_content_digest(r),r.get('source_name'),r.get('published_at'),r.get('captured_at'),structured_signature(row := r),investment_signature(row)) for r in rows)]).encode()).hexdigest()


def _view(rows, signature, base):
    """Reuse real positions, rebind latest text, and keep pending documents visible with fallback coordinates."""
    positions={n['id']:n for n in (base or {}).get('nodes',[])
               if isinstance(n,dict) and isinstance(n.get('id'),int) and not n.get('embedding_pending',False)}
    nodes=[];verified=set();ready_ids=set()
    for raw_row in rows:
        row=_decode(raw_row) if 'category_label' not in raw_row else dict(raw_row)
        previous=positions.get(row['id'])
        has_real_pos=bool(previous and all(isinstance(previous.get(k),(int,float)) and math.isfinite(previous[k]) for k in ('x','y')))
        cluster=previous.get('cluster') if has_real_pos and previous.get('cluster') is not None else _dominant_topic(row)
        xy=(previous['x'],previous['y']) if has_real_pos else _fallback_xy(row,int(cluster))
        entities=[]
        if previous and previous.get('entity_digest')==_entity_digest(row) and isinstance(previous.get('entities'),list):
            entities=previous['entities']
            if has_real_pos:
                verified.add(row['id'])
        elif has_real_pos:
            from .article_entities import extract
            entities=extract(row)
        if has_real_pos:
            ready_ids.add(row['id'])
        nodes.append(dict(row,cluster=cluster,x=xy[0],y=xy[1],
                          embedding_pending=not has_real_pos,
                          entities=entities,entity_digest=previous.get('entity_digest') if previous else _entity_digest(row)))
    # Apply the current relationship rule immediately, including when old layout
    # coordinates are reused. Cached all-subject cliques must never reappear.
    if (base or {}).get('signature') == signature and verified == ready_ids and ready_ids:
        edges=[edge for edge in base.get('edges',[]) if edge.get('link_rule')=='investment_target_chronological_neighbors'
               and edge.get('source') in ready_ids and edge.get('target') in ready_ids]
    else:
        edges=_relationships([row for row in rows if row['id'] in ready_ids])
    degrees=Counter(value for edge in edges for value in (edge['source'],edge['target']))
    for node in nodes:node['degree']=degrees[node['id']]
    counts=Counter(n['cluster'] for n in nodes);labels=[*THEMES,'综合财经']
    clusters=[dict(id=str(i),label=label,count=counts[str(i)],color=COLORS[i])
              for i,label in enumerate(labels) if counts[str(i)]]
    pending_count=sum(1 for n in nodes if n.get('embedding_pending'))
    return dict(nodes=nodes,edges=edges,clusters=clusters,library_total=len(rows),pending_count=pending_count,
                signature=signature,layout_stale=not base or base.get('signature')!=signature,
                layout_signature=(base or {}).get('signature','empty'),
                refreshing=_refresh_thread is not None,refresh_error=_refresh_error)


def _save_graph(graph, folder):
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/'finance-library.json'
    output=dict(signature=graph['signature'],method=METHOD,clusters=graph['clusters'],edges=graph['edges'],
                pending_count=graph.get('pending_count',0),library_total=graph.get('library_total',len(graph['nodes'])),
                nodes=[dict(id=r['id'],cluster=r['cluster'],x=r['x'],y=r['y'],degree=r['degree'],
                            embedding_pending=bool(r.get('embedding_pending',False)),
                            entities=r['entities'],entity_digest=r['entity_digest'],
                            relational_ref=f"trad://source-documents/{r['id']}") for r in graph['nodes']])
    temp=path.with_suffix('.tmp');temp.write_text(json.dumps(output,ensure_ascii=False),encoding='utf-8');temp.replace(path)


def _resolve_scatter_bundle_root() -> Path:
    local_root = Path(__file__).resolve().parents[1]
    if (local_root / 'scatter_cache').is_dir():
        return local_root
    env_bundle = os.environ.get('ARGUS_BUNDLE_RESOURCES_DIR', '').strip()
    if env_bundle and (Path(env_bundle) / 'scatter_cache').is_dir():
        return Path(env_bundle).resolve()
    return local_root


APP_ROOT = _resolve_scatter_bundle_root()
SCATTER_CACHE_DIR = APP_ROOT / 'scatter_cache'
SCATTER_PLOT_CACHE_FILE = SCATTER_CACHE_DIR / 'scatter_plot.json'
CLICKED_DOCS_CACHE_DIR = SCATTER_CACHE_DIR / 'documents'
_DEFAULT_DATA_LAKE = DATA_LAKE
_scatter_mem_cache = None
_scatter_mem_mtime = 0.0


def _uses_user_space_scatter_cache() -> bool:
    if sys.platform == 'darwin' and '.app/Contents' in APP_ROOT.as_posix():
        return True
    if os.environ.get('ARGUS_DESKTOP_RUNTIME') == '1' or os.environ.get('ARGUS_OTA_OVERLAY_DIR', '').strip():
        return True
    return False


def _writable_scatter_cache_dir() -> Path:
    if _uses_user_space_scatter_cache():
        return DATA_LAKE / 'scatter_cache'
    return SCATTER_CACHE_DIR


def _active_scatter_plot_read_file() -> Path:
    if _uses_user_space_scatter_cache():
        user_plot = DATA_LAKE / 'scatter_cache' / 'scatter_plot.json'
        if user_plot.is_file():
            return user_plot
    return SCATTER_PLOT_CACHE_FILE


def _node_for_scatter_cache(r):
    """Store 2D coordinates and display metadata only. Never store full body text or embedding vectors."""
    meta = r.get('metadata') or {}
    preview = r.get('preview')
    if preview is None:
        preview = ' '.join((r.get('body') or '').split())[:180]
    has_html = r.get('has_article_html')
    if has_html is None:
        has_html = bool(meta.get('html_path') or meta.get('artifact_id'))
    return dict(
        id=int(r['id']),
        title=str(r.get('title') or ''),
        cluster=str(r.get('cluster') or '8'),
        x=round(float(r.get('x', 0.0)), 6),
        y=round(float(r.get('y', 0.0)), 6),
        degree=int(r.get('degree') or 0),
        document_type=str(r.get('document_type') or ''),
        category_label=str(r.get('category_label') or CATEGORY_LABELS.get(str(r.get('document_type') or ''), '财经资料')),
        author=str(r.get('author') or ''),
        source_name=str(r.get('source_name') or ''),
        source_url=r.get('source_url'),
        published_at=r.get('published_at'),
        created_at=r.get('created_at'),
        captured_at=r.get('captured_at'),
        embedding_pending=bool(r.get('embedding_pending', False)),
        has_article_html=bool(has_html),
        entities=r.get('entities', []),
        preview=str(preview or ''),
        relational_ref=f"trad://source-documents/{r['id']}",
    )


def _compute_distributions(nodes, clusters, server_distributions=None):
    """Compute Cosmograph filter distributions and timeline histogram bins across total vs matched nodes."""
    cat_defs = [
        ('UP主图文', ['social_article']),
        ('UP主视频图文', ['social_video_article', 'social_video_metadata', 'video_article']),
        ('券商研报', ['broker_research', 'research_report']),
        ('财报与官方研究', ['public_research', 'research_index', 'sec_filing_index']),
        ('基金公告', ['fund_announcement']),
        ('财经快讯', ['event_news', 'a_share_news', 'industry_news']),
        ('宏观日历', ['macro_calendar']),
    ]
    cat_totals = Counter()
    cat_matched = Counter()
    cluster_totals = Counter()
    cluster_matched = Counter()
    source_totals = Counter()
    source_matched = Counter()
    deg_bins = [
        ('0', '无关联 (0)', 0, 0),
        ('1-2', '1–2 条关联', 1, 2),
        ('3-5', '3–5 条关联', 3, 5),
        ('6-10', '6–10 条关联', 6, 10),
        ('11-20', '11–20 条关联', 11, 20),
        ('21+', '21+ 条高频枢纽', 21, 999999),
    ]
    deg_totals = Counter()
    deg_matched = Counter()
    month_totals = Counter()
    month_matched = Counter()

    for n in nodes:
        is_m = bool(n.get('matched', True))
        dtype = str(n.get('document_type') or '')
        clabel = str(n.get('category_label') or '')
        for key, types in cat_defs:
            if dtype in types or clabel == key:
                cat_totals[key] += 1
                if is_m:
                    cat_matched[key] += 1
                break
        cid = str(n.get('cluster') or '8')
        cluster_totals[cid] += 1
        if is_m:
            cluster_matched[cid] += 1
        src = str(n.get('author') or n.get('source_name') or '').strip()
        if src:
            source_totals[src] += 1
            if is_m:
                source_matched[src] += 1
        deg = int(n.get('degree') or 0)
        for dkey, _, dmin, dmax in deg_bins:
            if dmin <= deg <= dmax:
                deg_totals[dkey] += 1
                if is_m:
                    deg_matched[dkey] += 1
                break
        raw_t = str(n.get('published_at') or n.get('created_at') or n.get('captured_at') or '').strip()
        if len(raw_t) >= 7 and re.match(r'^\d{4}-\d{2}', raw_t):
            ym = raw_t[:7]
            if '2018-01' <= ym <= '2027-12':
                month_totals[ym] += 1
                if is_m:
                    month_matched[ym] += 1

    categories_out = [
        dict(key=key, label=key, total=cat_totals[key], matched=cat_matched[key])
        for key, _ in cat_defs if cat_totals[key] > 0
    ]
    clusters_out = [
        dict(id=str(c['id']), label=c['label'], color=c['color'],
             total=cluster_totals[str(c['id'])], matched=cluster_matched[str(c['id'])])
        for c in (clusters or [])
    ]
    top_sources = [
        dict(key=src, label=src, total=cnt, matched=source_matched[src])
        for src, cnt in source_totals.most_common(12)
    ]
    degrees_out = [
        dict(key=dkey, label=dlabel, min=dmin, max=dmax, total=deg_totals[dkey], matched=deg_matched[dkey])
        for dkey, dlabel, dmin, dmax in deg_bins
    ]
    archive_by_month = (
        dict(server_distributions.get('by_month'))
        if isinstance(server_distributions, dict) and isinstance(server_distributions.get('by_month'), dict)
        else {}
    )
    all_month_keys = set(month_totals.keys())
    for ym, cnt in archive_by_month.items():
        ym_s = str(ym or '').strip()
        if len(ym_s) == 7 and re.match(r'^\d{4}-\d{2}$', ym_s) and '2018-01' <= ym_s <= '2027-12' and int(cnt or 0) > 0:
            all_month_keys.add(ym_s)
    sorted_months = sorted(all_month_keys)
    timeline_out = [
        dict(
            bin=ym,
            label=ym,
            total=month_totals[ym],
            matched=month_matched[ym],
            archive_total=int(archive_by_month.get(ym) or month_totals[ym] or 0),
        )
        for ym in sorted_months
    ]
    out = dict(
        categories=categories_out,
        clusters=clusters_out,
        sources=top_sources,
        degrees=degrees_out,
        timeline=timeline_out,
    )
    if isinstance(server_distributions, dict) and server_distributions:
        out['archive_total'] = int(server_distributions.get('total_count') or len(nodes))
        if archive_by_month:
            out['archive_by_month'] = archive_by_month
        if isinstance(server_distributions.get('by_category'), dict):
            out['archive_by_category'] = dict(server_distributions['by_category'])
        if server_distributions.get('latest_event_time'):
            out['latest_event_time'] = server_distributions['latest_event_time']
    return out


def _save_scatter_cache(graph, synced_at=None):
    target_cache_dir = _writable_scatter_cache_dir()
    target_docs_dir = target_cache_dir / 'documents'
    target_plot_file = target_cache_dir / 'scatter_plot.json'
    target_cache_dir.mkdir(parents=True, exist_ok=True)
    target_docs_dir.mkdir(parents=True, exist_ok=True)
    stamp = synced_at or datetime.now(_SHANGHAI).strftime('%Y-%m-%d %H:%M:%S')
    nodes = [_node_for_scatter_cache(r) for r in graph.get('nodes', [])]
    output = dict(
        synced_at=stamp,
        signature=graph.get('signature', 'cached'),
        layout_signature=graph.get('layout_signature', graph.get('signature', 'cached')),
        method=METHOD,
        clusters=graph.get('clusters', []),
        edges=graph.get('edges', []),
        pending_count=int(graph.get('pending_count', 0)),
        library_total=int(graph.get('library_total', len(nodes))),
        nodes=nodes,
    )
    if isinstance(graph.get('server_distributions'), dict):
        output['server_distributions'] = graph['server_distributions']
    temp = target_plot_file.with_suffix('.tmp')
    temp.write_text(json.dumps(output, ensure_ascii=False), encoding='utf-8')
    temp.replace(target_plot_file)
    global _scatter_mem_cache, _scatter_mem_mtime
    _scatter_mem_cache = output
    try:
        _scatter_mem_mtime = target_plot_file.stat().st_mtime
    except OSError:
        _scatter_mem_mtime = time.time()
    return output


def _fetch_remote_index(limit=MAX_SCATTER_NODES):
    """Fetch lightweight stratified source-document metadata from Data Backend (zero full-body transfer)."""
    if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1":
        return None
    from urllib.parse import urlencode
    from . import data_backend_client
    settings = data_backend_client.config()
    if not settings or not settings.get('remote_documents', False):
        return None
    params = urlencode({'limit': max(1, int(limit or MAX_SCATTER_NODES)), 'stratified': '1'})
    try:
        resp = data_backend_client.request('/v1/domain/source-documents/index?' + params, timeout=20)
        if isinstance(resp, dict) and isinstance(resp.get('items'), list):
            return resp
    except Exception:
        pass
    try:
        resp = data_backend_client.domain_source_documents_index(limit=limit, timeout=20)
        if isinstance(resp, dict) and isinstance(resp.get('items'), list):
            return resp
    except Exception:
        pass
    return None


def _fast_extract_and_link(rows, base_nodes, *, max_edges=MAX_SCATTER_EDGES):
    """Fast O(N) entity reuse/extraction + bounded chronological neighbor edges (< 250ms for 5,500 docs)."""
    from collections import defaultdict
    from .article_entities import _companies, _investment_target, _structured_items, extract

    entities_by_id = {}
    mentions = defaultdict(dict)
    row_ts = {}

    for r in rows:
        doc_id = int(r['id'])
        row_ts[doc_id] = (_timestamp(r), doc_id)
        prev = base_nodes.get(doc_id) if base_nodes else None
        title = str(r.get('title') or '')
        snippet = str(r.get('summary') or r.get('preview') or r.get('body') or '')[:240]
        if prev and isinstance(prev.get('entities'), list) and prev.get('title') == title:
            ents = prev['entities']
        else:
            # Skip heavy regex scans on short headlines or macro calendar ticks;
            # for high-volume event_news wire items, extract entities from title only.
            if r.get('document_type') == 'macro_calendar' or (len(title) + len(snippet) < 12):
                ents = []
            else:
                scan_body = '' if r.get('document_type') == 'event_news' else snippet
                ents = extract(
                    {
                        'title': title,
                        'body': scan_body,
                        'source_name': r.get('source_name') or '',
                        'metadata': r.get('metadata') or {},
                    },
                    evidence_limit=3,
                )
        entities_by_id[doc_id] = ents
        if not ents:
            continue
        has_structured = bool(_structured_items(r))
        for entity in ents:
            if not isinstance(entity, dict):
                continue
            if has_structured:
                target = _investment_target(r, entity)
            else:
                kind = entity.get('type')
                name = entity.get('name')
                if kind in {'asset', 'commodity', 'index'} or (kind == 'organization' and name in _companies):
                    target = {
                        'id': entity['id'],
                        'name': name,
                        'type': kind,
                        'entity_ids': [entity['id']],
                        'evidence': list(entity.get('evidence') or [])[:2],
                    }
                else:
                    target = None
            if target is None:
                continue
            t_id = target['id']
            existing = mentions[t_id].get(doc_id)
            if existing:
                existing['entity_ids'] = sorted(set(existing['entity_ids'] + target['entity_ids']))
                if len(existing['evidence']) < 2:
                    existing['evidence'].extend(target['evidence'][:2 - len(existing['evidence'])])
            else:
                mentions[t_id][doc_id] = target

    pairs = {}
    for ident, docs_for_target in mentions.items():
        if len(docs_for_target) < 2:
            continue
        ordered = sorted(docs_for_target, key=lambda did: row_ts.get(did, (0, did)))
        for first, second in zip(ordered, ordered[1:]):
            source, target = (first, second) if first <= second else (second, first)
            subj_src = docs_for_target[source]
            subj_tgt = docs_for_target[target]
            pair = pairs.get((source, target))
            if pair is None:
                pair = {
                    'source': source,
                    'target': target,
                    'kind': 'shared_entity',
                    'link_rule': 'investment_target_chronological_neighbors',
                    'targets': [],
                }
                pairs[(source, target)] = pair
            pair['targets'].append({
                'id': ident,
                'name': subj_src['name'],
                'type': subj_src['type'],
                'source_entity_ids': subj_src['entity_ids'],
                'target_entity_ids': subj_tgt['entity_ids'],
                'source_evidence': subj_src['evidence'],
                'target_evidence': subj_tgt['evidence'],
            })

    edges = []
    for pair in pairs.values():
        first_t = pair['targets'][0]
        pair['entity_id'] = first_t['id']
        pair['entity_name'] = '、'.join(item['name'] for item in pair['targets'])
        pair['entity_type'] = first_t['type']
        edges.append(pair)

    if len(edges) > max_edges:
        edges.sort(
            key=lambda e: (
                max(row_ts.get(e['source'], (0, 0))[0], row_ts.get(e['target'], (0, 0))[0]),
                len(e['targets']),
            ),
            reverse=True,
        )
        edges = edges[:max_edges]
    edges.sort(key=lambda e: (e['source'], e['target']))
    return entities_by_id, edges


def _is_scatter_cache_stale(graph) -> bool:
    if not isinstance(graph, dict):
        return True
    nodes = graph.get('nodes')
    if not isinstance(nodes, list) or not nodes:
        return True
    now_sh = datetime.now(_SHANGHAI)
    synced_raw = str(graph.get('synced_at') or '').strip()
    if not synced_raw:
        return True
    try:
        synced_dt = datetime.strptime(synced_raw[:19], '%Y-%m-%d %H:%M:%S').replace(tzinfo=_SHANGHAI)
        age_sec = (now_sh - synced_dt).total_seconds()
        if age_sec > SWR_STALE_SECONDS or age_sec < -300.0:
            return True
    except (ValueError, TypeError):
        return True
    cur_ym = now_sh.strftime('%Y-%m')
    has_cur_month = any(
        str(n.get('published_at') or n.get('created_at') or n.get('captured_at') or '').startswith(cur_ym)
        for n in nodes
    )
    if not has_cur_month:
        return True
    # Auto-refresh legacy scatter caches that missed historical months (e.g. 2026-01..2026-03) when archive has them
    sdist = graph.get('server_distributions')
    if isinstance(sdist, dict) and isinstance(sdist.get('by_month'), dict):
        by_m = sdist['by_month']
        has_archive_h1 = any(int(by_m.get(ym) or 0) >= 50 for ym in ('2026-01', '2026-02', '2026-03'))
        if has_archive_h1:
            has_node_h1 = any(
                str(n.get('published_at') or n.get('created_at') or n.get('captured_at') or '')[:7] in ('2026-01', '2026-02', '2026-03')
                for n in nodes
            )
            if not has_node_h1:
                return True
    return False


def _build_default_payload_from_graph(graph, *, refreshing=False):
    nodes = [
        dict(
            {k: r.get(k) for k in ('id', 'title', 'cluster', 'x', 'y', 'degree', 'document_type', 'category_label', 'author', 'source_name', 'source_url', 'published_at', 'created_at', 'captured_at', 'embedding_pending')},
            matched=True,
            article_url=f"/?view=reports&article={r['id']}",
            has_article_html=bool(r.get('has_article_html') or (r.get('metadata') or {}).get('html_path') or (r.get('metadata') or {}).get('artifact_id')),
            entities=r.get('entities', []),
            preview=r.get('preview') if r.get('preview') is not None else ' '.join((r.get('body') or '').split())[:180],
        )
        for r in graph.get('nodes', [])
    ]
    distributions = _compute_distributions(nodes, graph.get('clusters', []), graph.get('server_distributions'))
    return dict(
        nodes=nodes,
        clusters=graph.get('clusters', []),
        edges=graph.get('edges', []),
        total=len(nodes),
        library_total=graph.get('library_total', len(nodes)),
        pending_count=graph.get('pending_count', 0),
        filtered=False,
        signature=str(graph.get('signature', 'cached')) + ':' + str(graph.get('layout_signature', graph.get('signature', 'cached'))) + ':' + str(graph.get('pending_count', 0)),
        method=METHOD,
        refreshing=bool(refreshing or graph.get('refreshing', False)),
        layout_stale=graph.get('layout_stale', False),
        refresh_error=graph.get('refresh_error'),
        synced_at=graph.get('synced_at'),
        cache_dir='scatter_cache',
        distributions=distributions,
    )


def _swap_default_payload_mem(graph, *, mtime=None):
    out = _build_default_payload_from_graph(graph, refreshing=False)
    from .server import PreEncodedJSON
    encoded = PreEncodedJSON(out)
    if mtime is None:
        try:
            latest_plot_file = _active_scatter_plot_read_file()
            mtime = latest_plot_file.stat().st_mtime if latest_plot_file.is_file() else _scatter_mem_mtime
        except OSError:
            mtime = _scatter_mem_mtime
    with _DEFAULT_PAYLOAD_LOCK:
        _DEFAULT_PAYLOAD_MEM['mtime'] = mtime
        _DEFAULT_PAYLOAD_MEM['data'] = out
        _DEFAULT_PAYLOAD_MEM['pre_encoded'] = encoded
        _DEFAULT_PAYLOAD_MEM['pre_encoded_refreshing'] = None
    return out


def _trigger_background_delta_sync(*, force=False) -> bool:
    global _delta_sync_inflight, _delta_sync_last_attempt_mono, _delta_sync_last_error
    if _use_isolated_test_index():
        return False
    now_m = time.monotonic()
    with _delta_sync_lock:
        if _delta_sync_inflight:
            return True
        if not force and (now_m - _delta_sync_last_attempt_mono) < SWR_RETRY_COOLDOWN_SECONDS:
            return False
        _delta_sync_inflight = True
        _delta_sync_last_attempt_mono = now_m

    def _run_delta():
        global _delta_sync_inflight, _delta_sync_last_error
        try:
            graph = sync_scatter_cache()
            _swap_default_payload_mem(graph)
            with _delta_sync_lock:
                _delta_sync_last_error = None
        except Exception as exc:
            with _delta_sync_lock:
                _delta_sync_last_error = str(exc)[:240]
        finally:
            with _delta_sync_lock:
                _delta_sync_inflight = False

    threading.Thread(target=_run_delta, name='finance-library-delta-sync', daemon=True).start()
    return True


def sync_scatter_cache():
    """Fast lightweight stratified sync from Data Backend into scatter_cache/scatter_plot.json."""
    base = _scatter_mem_cache if isinstance(_scatter_mem_cache, dict) and isinstance(_scatter_mem_cache.get('nodes'), list) else None
    if base is None:
        for candidate in (_active_scatter_plot_read_file(), SCATTER_PLOT_CACHE_FILE, DATA_LAKE / 'graphs' / 'finance-library.json'):
            if candidate.is_file():
                try:
                    loaded = json.loads(candidate.read_text(encoding='utf-8'))
                    if isinstance(loaded.get('nodes'), list) and isinstance(loaded.get('edges'), list):
                        base = loaded
                        break
                except (OSError, ValueError, TypeError):
                    pass
    base_nodes = {int(n['id']): n for n in (base or {}).get('nodes', []) if isinstance(n, dict) and 'id' in n}

    remote_resp = _fetch_remote_index(limit=MAX_SCATTER_NODES)
    server_distributions = None
    if isinstance(remote_resp, dict) and isinstance(remote_resp.get('items'), list) and remote_resp['items']:
        server_distributions = remote_resp.get('server_distributions') if isinstance(remote_resp.get('server_distributions'), dict) else None
        raw_rows = []
        for item in remote_resp['items']:
            if not isinstance(item, dict) or item.get('id') is None:
                continue
            if item.get('document_type') not in TYPES:
                continue
            raw_rows.append(_decode(item))
        converted = {r['source_url'].rstrip('/') for r in raw_rows if r['document_type'] == 'social_video_article' and r.get('source_url')}
        raw_rows = [r for r in raw_rows if not (r['document_type'] == 'social_video_metadata' and (r.get('source_url') or '').rstrip('/') in converted)]
        seen_ids = set()
        rows = []
        for r in raw_rows:
            try:
                did = int(r['id'])
            except (TypeError, ValueError):
                continue
            if did in seen_ids:
                continue
            seen_ids.add(did)
            r['id'] = did
            rows.append(r)
        rows.sort(key=lambda r: (_timestamp(r), r['id']), reverse=True)
    else:
        rows = _rows()

    # Keep node count bounded to MAX_SCATTER_NODES (prioritizing non-event_news + latest event_news)
    if len(rows) > MAX_SCATTER_NODES:
        non_news = [r for r in rows if r.get('document_type') != 'event_news']
        ev_news = [r for r in rows if r.get('document_type') == 'event_news']
        news_quota = min(2200, max(500, int(MAX_SCATTER_NODES * 0.40)))
        non_news_kept = non_news[:max(0, MAX_SCATTER_NODES - news_quota)]
        ev_news_kept = ev_news[:max(0, MAX_SCATTER_NODES - len(non_news_kept))]
        rows = sorted(non_news_kept + ev_news_kept, key=lambda r: (_timestamp(r), int(r['id'])), reverse=True)

    entities_by_id, edges = _fast_extract_and_link(rows, base_nodes, max_edges=MAX_SCATTER_EDGES)
    degrees = Counter(val for edge in edges for val in (edge['source'], edge['target']))

    topics = []
    for r in rows:
        doc_id = int(r['id'])
        prev = base_nodes.get(doc_id)
        if prev and prev.get('cluster') is not None and prev.get('title') == r.get('title'):
            topics.append(str(prev['cluster']))
        else:
            topics.append(_dominant_topic(r))

    counts = Counter(topics)
    labels = [*THEMES, '综合财经']
    clusters = [
        dict(id=str(i), label=label, count=counts[str(i)], color=COLORS[i])
        for i, label in enumerate(labels) if counts[str(i)]
    ]

    built_nodes = []
    for r, topic in zip(rows, topics):
        doc_id = int(r['id'])
        prev = base_nodes.get(doc_id)
        has_prev_xy = bool(
            prev
            and isinstance(prev.get('x'), (int, float))
            and isinstance(prev.get('y'), (int, float))
            and math.isfinite(float(prev['x']))
            and math.isfinite(float(prev['y']))
        )
        xy = (float(prev['x']), float(prev['y'])) if has_prev_xy else _fallback_xy(r, int(topic))
        built_nodes.append(dict(
            r,
            cluster=topic,
            x=xy[0],
            y=xy[1],
            embedding_pending=False,
            degree=degrees[doc_id],
            entities=entities_by_id.get(doc_id, []),
            entity_digest=prev.get('entity_digest', '') if prev else '',
        ))

    archive_total = int((server_distributions or {}).get('total_count') or 0)
    library_total = max(len(built_nodes), archive_total)
    max_pub = max((str(n.get('published_at') or '') for n in built_nodes), default='')
    sig = hashlib.sha256(
        json.dumps([INDEX_VERSION, len(built_nodes), library_total, max_pub, len(edges), [n['id'] for n in built_nodes[:25]]]).encode()
    ).hexdigest()
    graph = dict(
        signature=sig,
        layout_signature=sig,
        nodes=built_nodes,
        clusters=clusters,
        edges=edges,
        pending_count=0,
        library_total=library_total,
        server_distributions=server_distributions,
    )
    with _lock:
        global _cached, _refresh_error, _refresh_retry_at
        _cached = graph
        _refresh_error = None
        _refresh_retry_at = 0.0
    saved = _save_scatter_cache(graph)
    _swap_default_payload_mem(saved)
    return saved


def _load_scatter_cache():
    """Load the cached scatter plot from scatter_cache/scatter_plot.json without automatic updates."""
    global _scatter_mem_cache, _scatter_mem_mtime
    read_plot_file = _active_scatter_plot_read_file()
    if read_plot_file.is_file():
        try:
            mtime = read_plot_file.stat().st_mtime
            if _scatter_mem_cache is not None and mtime == _scatter_mem_mtime:
                return _scatter_mem_cache
            loaded = json.loads(read_plot_file.read_text(encoding='utf-8'))
            if isinstance(loaded.get('nodes'), list) and isinstance(loaded.get('edges'), list):
                for n in loaded['nodes']:
                    n.pop('body', None)
                    n.pop('vector', None)
                    n.pop('embedding', None)
                    n.pop('embedding_vector', None)
                _scatter_mem_cache = loaded
                _scatter_mem_mtime = mtime
                return loaded
        except (OSError, ValueError, TypeError, KeyError):
            pass
    return sync_scatter_cache()


def _refresh(rows, signature, folder):
    global _cached,_refresh_thread,_refresh_retry_at,_refresh_next_at,_refresh_error
    try:
        while True:
            graph=build(rows);graph['signature']=signature
            _save_graph(graph,folder)
            with _lock:
                _cached=graph;_refresh_error=None;_refresh_retry_at=0.
                if _requested and _requested[0]!=signature:
                    signature,rows=_requested
                    continue
                _refresh_next_at=time.monotonic()+PENDING_REFRESH_SECONDS if graph.get('pending_count') else 0.
                _refresh_thread=None
                return
    except Exception as exc:
        with _lock:
            # Keep the last successful layout. No traceback or remote request data.
            _refresh_error={'type':type(exc).__name__,'message':str(exc)[:300] if isinstance(exc,ValueError) else '文章图后台刷新失败'}
            _refresh_retry_at=time.monotonic()+REFRESH_RETRY_SECONDS
            _refresh_thread=None


def _index():
    global _cached,_requested,_refresh_thread
    rows=_rows();signature=_signature(rows)
    with _lock:
        folder=DATA_LAKE/'graphs'
        if _cached is None:
            try:
                saved=json.loads((folder/'finance-library.json').read_text(encoding='utf-8'))
                if isinstance(saved.get('nodes'),list) and isinstance(saved.get('edges'),list):_cached=saved
            except (OSError,ValueError,KeyError,TypeError):pass
        _requested=(signature,deepcopy(rows))
        needs_refresh=not _cached or _cached.get('signature')!=signature or bool(_cached.get('pending_count'))
        if needs_refresh and _refresh_thread is None and time.monotonic()>=_refresh_retry_at:
            if not _cached or _cached.get('signature')!=signature or time.monotonic()>=_refresh_next_at:
                _refresh_thread=threading.Thread(target=_refresh,args=(deepcopy(rows),signature,folder),
                                                 name='finance-library-refresh',daemon=True)
                _refresh_thread.start()
        return _view(rows,signature,_cached)


_ORIG_INDEX = _index
_ORIG_ROWS = _rows
_DEFAULT_PAYLOAD_LOCK = threading.Lock()
_DEFAULT_PAYLOAD_MEM = {'mtime': None, 'data': None, 'pre_encoded': None, 'pre_encoded_refreshing': None}
_FIN_LIB_WARMUP_STARTED = False


def _use_isolated_test_index():
    return (
        os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1"
        or DATA_LAKE != _DEFAULT_DATA_LAKE
        or _index is not _ORIG_INDEX
        or _rows is not _ORIG_ROWS
    )


def start_background_warmup() -> None:
    global _FIN_LIB_WARMUP_STARTED
    if _use_isolated_test_index():
        return
    with _DEFAULT_PAYLOAD_LOCK:
        if _FIN_LIB_WARMUP_STARTED:
            return
        _FIN_LIB_WARMUP_STARTED = True

    def _bg() -> None:
        try:
            graph = _load_scatter_cache()
            _swap_default_payload_mem(graph)
            if _is_scatter_cache_stale(graph):
                _trigger_background_delta_sync()
        except Exception:
            pass

    threading.Thread(target=_bg, name='finance-library-warmup', daemon=True).start()


def payload(query='',mode='exact',topic='',sync=False):
    query=str(query).strip()[:200]
    is_default_unfiltered = not _use_isolated_test_index() and not query and not topic and not sync
    read_plot_file = _active_scatter_plot_read_file()
    if is_default_unfiltered and read_plot_file.is_file():
        try:
            cur_mtime = read_plot_file.stat().st_mtime
            with _DEFAULT_PAYLOAD_LOCK:
                cached_data = _DEFAULT_PAYLOAD_MEM['data'] if _DEFAULT_PAYLOAD_MEM['mtime'] == cur_mtime else None
            if cached_data is not None:
                refreshing_now = False
                if _is_scatter_cache_stale(cached_data):
                    refreshing_now = _trigger_background_delta_sync()
                else:
                    with _delta_sync_lock:
                        refreshing_now = _delta_sync_inflight
                if refreshing_now and not cached_data.get('refreshing'):
                    return {**cached_data, 'refreshing': True}
                return cached_data
        except OSError:
            cur_mtime = None
    else:
        cur_mtime = None

    if _use_isolated_test_index():
        graph=_index()
        swr_refreshing = False
    else:
        graph=sync_scatter_cache() if sync else _load_scatter_cache()
        swr_refreshing = False
        if not sync and _is_scatter_cache_stale(graph):
            swr_refreshing = _trigger_background_delta_sync()
        elif not sync:
            with _delta_sync_lock:
                swr_refreshing = _delta_sync_inflight
    indices=list(range(len(graph['nodes'])))
    if topic:indices=[i for i in indices if graph['nodes'][i]['cluster']==topic]
    if query:
        if mode=='semantic':
            from .search import semantic_search
            matches=semantic_search(query,'reports',limit=200)
            ids={int(r['doc_key'].split(':')[1]) for r in matches if r['doc_key'].startswith('source-document:')}
            indices=[i for i in indices if graph['nodes'][i]['id'] in ids]
        else:
            indices=[i for i in indices if query.casefold() in (' '.join(str(graph['nodes'][i].get(field, '')) for field in ('title','body','preview','source_name','author','category_label'))).casefold()]
    matched=set(indices)
    nodes=[dict({k:r.get(k) for k in ('id','title','cluster','x','y','degree','document_type','category_label','author','source_name','source_url','published_at','created_at','captured_at','embedding_pending')},
        matched=i in matched,article_url=f"/?view=reports&article={r['id']}",
        has_article_html=bool(r.get('has_article_html') or (r.get('metadata') or {}).get('html_path') or (r.get('metadata') or {}).get('artifact_id')),
        entities=r.get('entities',[]),
        preview=r.get('preview') if r.get('preview') is not None else ' '.join((r.get('body') or '').split())[:180]) for i,r in enumerate(graph['nodes'])]
    distributions=_compute_distributions(nodes, graph.get('clusters', []), graph.get('server_distributions'))
    out = dict(nodes=nodes,clusters=graph['clusters'],edges=graph['edges'],total=len(indices),library_total=graph.get('library_total',len(nodes)),
               pending_count=graph.get('pending_count',0),
               filtered=bool(query or topic),signature=graph['signature']+':'+str(graph.get('layout_signature',graph['signature']))+':'+str(graph.get('pending_count',0)),method=METHOD,
               refreshing=bool(swr_refreshing or graph.get('refreshing',False)),layout_stale=graph.get('layout_stale',False),refresh_error=graph.get('refresh_error'),
               synced_at=graph.get('synced_at'),cache_dir='scatter_cache',distributions=distributions)
    if is_default_unfiltered or (sync and not _use_isolated_test_index() and not query and not topic):
        try:
            latest_plot_file = _active_scatter_plot_read_file()
            new_mtime = latest_plot_file.stat().st_mtime if latest_plot_file.is_file() else cur_mtime
        except OSError:
            new_mtime = cur_mtime
        from .server import PreEncodedJSON
        base_out = {**out, 'refreshing': False} if out.get('refreshing') else out
        with _DEFAULT_PAYLOAD_LOCK:
            _DEFAULT_PAYLOAD_MEM['mtime'] = new_mtime
            _DEFAULT_PAYLOAD_MEM['data'] = base_out
            _DEFAULT_PAYLOAD_MEM['pre_encoded'] = PreEncodedJSON(base_out)
            _DEFAULT_PAYLOAD_MEM['pre_encoded_refreshing'] = PreEncodedJSON(out) if out.get('refreshing') else None
    return out


def http_payload(query='', mode='exact', topic='', sync=False):
    query_clean = str(query).strip()[:200]
    if not _use_isolated_test_index() and not query_clean and not topic and not sync:
        res = payload('', mode, '', sync=False)
        with _DEFAULT_PAYLOAD_LOCK:
            if res.get('refreshing'):
                if _DEFAULT_PAYLOAD_MEM.get('pre_encoded_refreshing') is None:
                    from .server import PreEncodedJSON
                    _DEFAULT_PAYLOAD_MEM['pre_encoded_refreshing'] = PreEncodedJSON(res)
                return _DEFAULT_PAYLOAD_MEM['pre_encoded_refreshing']
            if _DEFAULT_PAYLOAD_MEM['data'] is res and _DEFAULT_PAYLOAD_MEM['pre_encoded'] is not None:
                return _DEFAULT_PAYLOAD_MEM['pre_encoded']
        return res
    return payload(query_clean, mode, topic, sync=sync)


def _document_summary(row):
    metadata=row.get('metadata') or {}
    for key in ('summary','abstract'):
        value=metadata.get(key)
        if isinstance(value,str) and value.strip():return value.strip()[:3000],'summary'
    if row.get('document_type')=='social_video_article' and isinstance(metadata.get('transcript_path'),str):
        allowed=(DATA_LAKE/'research'/'video_articles').resolve()
        try:
            path=Path(metadata['transcript_path']).resolve()
            if path.is_relative_to(allowed) and path.is_file() and path.stat().st_size<10_000_000:
                transcript=json.loads(path.read_text(encoding='utf-8'))
                value=transcript.get('summary') if isinstance(transcript,dict) else None
                if isinstance(value,str) and value.strip():return value.strip()[:3000],'summary'
        except (OSError,ValueError,TypeError):pass
    body=re.sub(r'!\[[^\]]*\]\([^)]*\)','',row.get('body') or '')
    body=re.sub(r'\[([^\]]+)\]\([^)]*\)',r'\1',body)
    paragraphs=[re.sub(r'^#+\s*','',p).strip() for p in body.splitlines() if p.strip()]
    paragraphs=[p for p in paragraphs if p!=row.get('title') and not p.startswith(('来源：','目录：'))]
    return '\n\n'.join(paragraphs)[:800],'excerpt'


def _document_tags(row):
    labels=[*THEMES,'综合财经']
    tags=[labels[int(_dominant_topic(row))]]
    metadata=row.get('metadata') or {}
    for key in ('tags','topics','categories'):
        value=metadata.get(key,[])
        if isinstance(value,str):value=[value]
        if isinstance(value,list):tags.extend(v.strip()[:80] for v in value if isinstance(v,str) and v.strip())
    return list(dict.fromkeys(tags))[:16]


def document(document_id):
    doc_id = int(document_id)
    writable_docs_dir = _writable_scatter_cache_dir() / 'documents'
    write_cache_file = writable_docs_dir / f'{doc_id}.json'
    bundled_cache_file = CLICKED_DOCS_CACHE_DIR / f'{doc_id}.json'
    if DATA_LAKE == _DEFAULT_DATA_LAKE:
        for cand_doc in (write_cache_file, bundled_cache_file):
            if cand_doc.is_file():
                try:
                    cached_doc = json.loads(cand_doc.read_text(encoding='utf-8'))
                    if isinstance(cached_doc, dict) and cached_doc.get('id') == doc_id:
                        cached_doc.pop('embedding_vector', None)
                        cached_doc.pop('vector', None)
                        cached_doc.pop('embedding', None)
                        return cached_doc
                except (OSError, ValueError, TypeError):
                    pass
    from .article_entities import extract
    from .data_backend_client import article_record
    row=article_record(doc_id)
    if row is None:
        with closing(connect()) as conn:
            row=conn.execute('SELECT * FROM source_documents WHERE id=?',(doc_id,)).fetchone()
    if not row or row['document_type'] not in TYPES: raise ValueError('未找到资料')
    row=_decode(row)
    result={k:row.get(k) for k in ('id','title','body','document_type','category_label','author','source_url','source_name','published_at','created_at','captured_at')}
    result['summary'],result['summary_kind']=_document_summary(row)
    result['tags']=_document_tags(row)
    result['entities']=extract(row)
    result['article_url']=f"/api/finance-library/{row['id']}/article.html" if row['metadata'].get('html_path') or row['metadata'].get('artifact_id') else None
    if DATA_LAKE == _DEFAULT_DATA_LAKE:
        try:
            writable_docs_dir.mkdir(parents=True, exist_ok=True)
            tmp = write_cache_file.with_suffix('.tmp')
            tmp.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
            tmp.replace(write_cache_file)
        except OSError:
            pass
    return result


def article_asset(document_id,name):
    if not re.fullmatch(r'(article\.html|(?:charts/)?(?:figure|image|chart)-[0-9-]+\.(?:jpg|jpeg|png|webp))',name):raise ValueError('未找到文件')
    from .data_backend_client import artifact
    remote=artifact(document_id,name)
    if remote is not None:return remote
    with closing(connect()) as conn:
        row=conn.execute('SELECT * FROM source_documents WHERE id=?',(int(document_id),)).fetchone()
    if not row or row['document_type']!='social_video_article':raise ValueError('未找到图文')
    row=_decode(row)
    html=Path(row['metadata'].get('html_path','')).resolve()
    allowed=(DATA_LAKE/'research'/'video_articles').resolve()
    if not html.is_relative_to(allowed) or html.name!='article.html':raise ValueError('未找到图文')
    if name!='article.html' and name not in {f.get('file') for f in row['metadata'].get('figures',[])}:raise ValueError('未找到图表')
    target=(html.parent/name).resolve()
    if not target.is_relative_to(allowed) or not target.is_file():raise ValueError('未找到文件')
    return target
