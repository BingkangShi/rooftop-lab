"""Page-aware exact and local semantic search."""

from __future__ import annotations

import hashlib
import json
import threading
from array import array
from datetime import datetime, timezone

from .analytics import policy_catalog
from .db import DATA_LAKE, connect, initialize

MODEL_NAME = "Qwen/Qwen3-Embedding-0.6B"
EMBEDDING_DIM = 512
_engine = None
_engine_lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _collect_source_documents(conn, document_type=None) -> list[dict]:
    if document_type == 'strategy_reference':
        return [dict(r) for r in conn.execute("SELECT id,title,document_type,body,source_url FROM source_documents WHERE document_type=?", (document_type,))]
    from . import on_demand_remote
    try:
        remote_rows = on_demand_remote.lightweight_source_documents(live_limit=80)
    except Exception:
        remote_rows = None
    if remote_rows is not None:
        items = [r for r in remote_rows if not document_type or r.get("document_type") == document_type]
        if items or not document_type:
            return items
    if document_type:
        return [dict(r) for r in conn.execute("SELECT id,title,document_type,body,source_url FROM source_documents WHERE document_type=?", (document_type,))]
    return [dict(r) for r in conn.execute("SELECT id,title,document_type,body,source_url FROM source_documents")]


def collect_documents(conn, page=None) -> list[dict]:
    docs = []
    if page == 'strategyrefs':
        return [{'doc_key':f"source-document:{row['id']}",'page':'strategyrefs','title':row['title'],
                 'body':row['body'],'source_ref':f"trad://source-documents/{row['id']}"}
                for row in _collect_source_documents(conn, 'strategy_reference')]
    for row in conn.execute("SELECT id,title,statement,falsification_rule,status FROM hypotheses"):
        docs.append({"doc_key": f"hypothesis:{row['id']}", "page": "research", "title": row["title"],
                     "body": f"{row['statement']} 状态：{row['status']}。反证条件：{row['falsification_rule']}",
                     "source_ref": f"trad://hypotheses/{row['id']}"})
    for row in conn.execute("""SELECT e.id,e.claim,e.label,e.status,e.independent_check,s.name,s.url
                               FROM evidence e LEFT JOIN sources s ON s.id=e.source_id"""):
        docs.append({"doc_key": f"evidence:{row['id']}", "page": "research", "title": row["claim"],
                     "body": f"{row['label']}；{row['status']}；{row['independent_check']}；来源：{row['name'] or '未知'}",
                     "source_ref": row["url"] or f"trad://evidence/{row['id']}"})
    for row in conn.execute("SELECT id,title,report_type,body FROM reports"):
        docs.append({"doc_key": f"report:{row['id']}", "page": "reports", "title": row["title"],
                     "body": f"{row['report_type']} {row['body']}", "source_ref": f"trad://reports/{row['id']}"})
    for row in _collect_source_documents(conn):
        docs.append({"doc_key": f"source-document:{row['id']}", "page": "strategyrefs" if row.get('document_type')=='strategy_reference' else "research", "title": row.get("title") or "",
                     "body": f"{row.get('document_type','')} {row.get('body','')}",
                     "source_ref": row.get("source_url") or f"trad://source-documents/{row['id']}"})
    local_graph_ids = set()
    for row in conn.execute("SELECT id,title,thesis,status FROM event_graphs"):
        local_graph_ids.add(int(row["id"]))
        docs.append({"doc_key": f"graph:{row['id']}", "page": "graphs", "title": row["title"],
                     "body": f"{row['thesis']} 状态：{row['status']}", "source_ref": f"trad://event-graphs/{row['id']}"})
    from . import on_demand_remote
    if on_demand_remote.is_live_remote_enabled():
        for rg in on_demand_remote.list_remote_event_graphs():
            gid = int(rg.get("id") or 0)
            if gid and gid not in local_graph_ids:
                docs.append({"doc_key": f"graph:{gid}", "page": "graphs", "title": rg.get("title") or "",
                             "body": f"{rg.get('thesis','')} 状态：{rg.get('status','')}", "source_ref": f"trad://event-graphs/{gid}"})
    for row in conn.execute("SELECT id,graph_id,label,node_type,fact_opinion,properties_json,source_url FROM graph_nodes"):
        docs.append({"doc_key": f"graph-node:{row['id']}", "page": "graphs", "title": row["label"],
                     "body": f"{row['node_type']}；{row['fact_opinion']}；{row['properties_json']}",
                     "source_ref": row["source_url"] or f"trad://graph-nodes/{row['id']}"})
    for row in conn.execute("SELECT symbol,name,market,asset_type,data_status FROM assets"):
        docs.append({"doc_key": f"asset:{row['symbol']}", "page": "research", "title": f"{row['name']} {row['symbol']}",
                     "body": f"{row['market']} {row['asset_type']} 数据状态 {row['data_status']}",
                     "source_ref": f"trad://assets/{row['symbol']}"})
    for index, policy in enumerate(policy_catalog()):
        docs.append({"doc_key": f"risk-policy:{index}", "page": "strategy",
                     "title": f"{policy['market']} {policy['asset_type']} 风险纪律",
                     "body": " ".join(f"{key}={value}" for key, value in policy.items()),
                     "source_ref": f"trad://risk-policies/{index}"})
    for row in conn.execute(
        """SELECT s.id,s.name,s.category,s.description,s.status,r.stop_loss_pct,r.take_profit_pct,
                  r.trailing_stop_pct,r.max_position_pct,r.max_drawdown_pct,r.liquidity_rule
           FROM strategies s JOIN strategy_risk_policies r ON r.strategy_id=s.id"""
    ):
        docs.append({"doc_key": f"strategy:{row['id']}", "page": "strategy", "title": row["name"],
                     "body": (f"{row['category']}；{row['description']}；状态 {row['status']}；"
                              f"止损 {row['stop_loss_pct']:.1%}；止盈 {row['take_profit_pct']:.1%}；"
                              f"移动止损 {row['trailing_stop_pct']:.1%}；仓位上限 {row['max_position_pct']:.1%}；"
                              f"回撤上限 {row['max_drawdown_pct']:.1%}；{row['liquidity_rule']}"),
                     "source_ref": f"trad://strategies/{row['id']}"})
    for row in conn.execute("SELECT id,name,family,expression,description,status FROM factors"):
        docs.append({"doc_key": f"factor:{row['id']}", "page": "strategy", "title": row["name"],
                     "body": f"{row['family']}；{row['expression']}；{row['description']}；状态 {row['status']}",
                     "source_ref": f"trad://factors/{row['id']}"})
    from .etf_lab import STYLES, UNIVERSE
    for key, style in STYLES.items():
        docs.append({'doc_key': f'etf-model:{key}', 'page': 'strategy', 'title': style['name'],
                     'body': json.dumps(style, ensure_ascii=False) + ' 标的池 ' + ' '.join(UNIVERSE),
                     'source_ref': f'trad://etf-models/{key}'})
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'etf_lab_runs' in tables:
        for row in conn.execute("SELECT id,experiment_id,model_key,metrics_json FROM etf_lab_runs WHERE phase='HOLDOUT' ORDER BY id DESC LIMIT 30"):
            docs.append({'doc_key': f'etf-run:{row["id"]}', 'page': 'strategy',
                         'title': f'ETF 历史研究 #{row["experiment_id"]} {row["model_key"]}',
                         'body': row['metrics_json'] + ' 前复权价格回测',
                         'source_ref': f'trad://etf-lab/runs/{row["id"]}'})
    return docs


def _snippet(body: str, query: str, length: int = 180) -> str:
    lower = body.lower()
    index = lower.find(query.lower())
    start = max(0, index - 50) if index >= 0 else 0
    text = body[start:start + length]
    return ("…" if start else "") + text + ("…" if start + length < len(body) else "")


def exact_search(query: str, page: str | None = None, limit: int = 20) -> list[dict]:
    query = query.strip()
    if not query:
        return []
    with connect() as conn:
        documents = collect_documents(conn, page)
    matches = []
    needle = query.casefold()
    for doc in documents:
        if page and doc["page"] not in ({'reports','research'} if page in ('reports','research') else {page}):
            continue
        title, body = doc["title"].casefold(), doc["body"].casefold()
        if needle not in title and needle not in body:
            continue
        score = 1.0 if title == needle else (.92 if needle in title else .75)
        matches.append({**doc, "score": score, "snippet": _snippet(doc["body"], query), "match_mode": "exact"})
    return sorted(matches, key=lambda item: (-item["score"], item["title"]))[:limit]


class EmbeddingEngine:
    def __init__(self):
        import torch
        from sentence_transformers import SentenceTransformer

        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        model_cache = DATA_LAKE / "models"
        model_cache.mkdir(parents=True, exist_ok=True)
        self.model = SentenceTransformer(
            MODEL_NAME,
            device=self.device,
            cache_folder=str(model_cache),
            local_files_only=True,
        )

    def encode_documents(self, texts: list[str]):
        vectors = self.model.encode(texts, batch_size=16, normalize_embeddings=True,
                                    convert_to_numpy=True, show_progress_bar=False)
        return self._truncate(vectors)

    def encode_query(self, text: str):
        instruction = "Instruct: Retrieve relevant passages from a local financial research database\nQuery:" + text
        vectors = self.model.encode([instruction], normalize_embeddings=True,
                                    convert_to_numpy=True, show_progress_bar=False)
        return self._truncate(vectors)[0]

    @staticmethod
    def _truncate(vectors):
        import numpy as np
        vectors = vectors[:, :EMBEDDING_DIM].astype("float32")
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.maximum(norms, 1e-12)


def get_engine() -> EmbeddingEngine:
    global _engine
    with _engine_lock:
        if _engine is None:
            _engine = EmbeddingEngine()
    return _engine


def semantic_status() -> dict:
    import importlib.util
    import os
    from . import data_backend_client
    if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1":
        try:
            if data_backend_client.enabled():
                remote = data_backend_client.embedding_status()
                return {
                    "available": True,
                    "loaded": bool(remote.get("loaded", True)),
                    "model": remote.get("model_id", MODEL_NAME),
                    "dimension": remote.get("dimension", EMBEDDING_DIM),
                    "device": remote.get("device") or "data-backend",
                    "gpu": "Data Backend Remote Engine",
                    "indexed_documents": int(remote.get("indexed", 0)),
                    "backend_delegated": True,
                }
        except Exception:
            pass
    if _engine is not None:
        available = True
        device = getattr(_engine, "device", "cpu")
        gpu = None
    else:
        try:
            has_torch = importlib.util.find_spec("torch") is not None
            has_st = importlib.util.find_spec("sentence_transformers") is not None
            available = bool(has_torch and has_st)
        except Exception:
            available = False
        device = "auto" if available else "unavailable"
        gpu = None
    from contextlib import closing
    with closing(connect()) as conn:
        indexed = conn.execute(
            "SELECT COUNT(*) FROM semantic_documents WHERE embedding IS NOT NULL AND model_name=?",
            (MODEL_NAME,),
        ).fetchone()[0]
    return {
        "available": available,
        "loaded": _engine is not None,
        "model": MODEL_NAME,
        "dimension": EMBEDDING_DIM,
        "device": device,
        "gpu": gpu,
        "indexed_documents": indexed,
    }


def sync_semantic_index(page=None) -> int:
    from . import data_backend_client
    try:
        if page != 'strategyrefs' and data_backend_client.enabled():
            return 0
    except Exception:
        pass
    initialize()
    engine = get_engine()
    with connect() as conn:
        docs = collect_documents(conn, page)
        if page:
            scope={'reports','research'} if page in ('reports','research') else {page}
            docs=[doc for doc in docs if doc['page'] in scope]
        pending = []
        for doc in docs:
            digest = hashlib.sha256((doc["title"] + "\n" + doc["body"]).encode("utf-8")).hexdigest()
            current = conn.execute("SELECT content_hash,model_name,embedding_dim FROM semantic_documents WHERE doc_key=?",
                                   (doc["doc_key"],)).fetchone()
            doc["content_hash"] = digest
            if not current or current["content_hash"] != digest or current["model_name"] != MODEL_NAME or current["embedding_dim"] != EMBEDDING_DIM:
                pending.append(doc)
        if pending:
            vectors = engine.encode_documents([doc["title"] + "\n" + doc["body"] for doc in pending])
            for doc, vector in zip(pending, vectors):
                blob = array("f", vector.tolist()).tobytes()
                conn.execute(
                    """INSERT INTO semantic_documents(doc_key,page,title,body,source_ref,content_hash,embedding,embedding_dim,model_name,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(doc_key) DO UPDATE SET page=excluded.page,title=excluded.title,
                       body=excluded.body,source_ref=excluded.source_ref,content_hash=excluded.content_hash,
                       embedding=excluded.embedding,embedding_dim=excluded.embedding_dim,model_name=excluded.model_name,
                       updated_at=excluded.updated_at""",
                    (doc["doc_key"], doc["page"], doc["title"], doc["body"], doc["source_ref"], doc["content_hash"],
                     blob, EMBEDDING_DIM, MODEL_NAME, _now()),
                )
            conn.commit()
    return len(pending)


def semantic_search(query: str, page: str | None = None, limit: int = 20) -> list[dict]:
    if not query.strip():
        return []
    from . import data_backend_client
    try:
        if page != 'strategyrefs' and data_backend_client.enabled():
            res = data_backend_client.embedding_search(query, limit=limit)
            remote_items = res.get("items") or []
            if remote_items:
                from . import on_demand_remote
                light_docs = on_demand_remote.lightweight_source_documents(live_limit=80) or []
                by_id = {f"source-document:{r['id']}": r for r in light_docs if 'id' in r}
                out = []
                for item in remote_items:
                    rid = item.get("record_id", "")
                    doc = by_id.get(rid, {})
                    title = doc.get("title") or rid
                    body = doc.get("body") or ""
                    out.append({
                        "doc_key": rid,
                        "page": "reports",
                        "title": title,
                        "body": body[:240],
                        "source_ref": doc.get("source_url") or f"trad://source-documents/{doc.get('id', '')}",
                        "score": round(float(item.get("score", 0.0)), 6),
                        "snippet": _snippet(body, query) if body else title,
                        "match_mode": "semantic",
                    })
                return out[:limit]
    except Exception:
        pass
    try:
        sync_semantic_index(page)
        vector = get_engine().encode_query(query)
    except (OSError, ImportError) as exc:
        raise RuntimeError('本地嵌入模型文件不可用；未自动联网下载。请使用严格匹配并检查本地模型目录。') from exc
    with connect() as conn:
        if page in ('reports', 'research'):
            rows = conn.execute("SELECT * FROM semantic_documents WHERE embedding IS NOT NULL AND model_name=? AND page IN ('reports','research')",
                                (MODEL_NAME,)).fetchall()
        elif page:
            rows = conn.execute("SELECT * FROM semantic_documents WHERE embedding IS NOT NULL AND model_name=? AND page=?",
                                (MODEL_NAME, page)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM semantic_documents WHERE embedding IS NOT NULL AND model_name=?",
                                (MODEL_NAME,)).fetchall()
    scored = []
    for row in rows:
        stored = array("f")
        stored.frombytes(row["embedding"])
        score = sum(a * b for a, b in zip(vector, stored))
        scored.append({"doc_key": row["doc_key"], "page": row["page"], "title": row["title"],
                       "body": row["body"], "source_ref": row["source_ref"], "score": round(float(score), 6),
                       "snippet": _snippet(row["body"], query), "match_mode": "semantic"})
    return sorted(scored, key=lambda item: -item["score"])[:limit]
