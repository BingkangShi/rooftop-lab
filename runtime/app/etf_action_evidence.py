"""Fail-closed, read-only loading of locally reviewed corporate-action bundles.

Provider tables and issuer plans never become a verified ledger automatically.
A review must cover every requested symbol and date, reference archived evidence
by document ID plus exact raw hash, and pass the accounting schema validator.
"""
from contextlib import closing
from datetime import date
import hashlib
import json
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit

from .db import DATA_LAKE, connect

# Some official, image-heavy disclosures are 17–18 MB for only 6–9 pages.
# Match the bounded PDF collector, but hash in chunks rather than allocating
# another full response. This changes resource handling, not review authority.
MAX_EVIDENCE_BYTES = 64_000_000
HASH_CHUNK_BYTES = 1024 * 1024


def _day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("公司行动日期须为ISO日期")
    return value


def _verify_reference(ref, conn, raw_root):
    doc_id = ref.get("document_id")
    if isinstance(doc_id, bool) or not isinstance(doc_id, int) or doc_id <= 0:
        raise ValueError("公司行动证据缺少本地文档编号")
    row = conn.execute("SELECT source_url,raw_path FROM source_documents WHERE id=?", (doc_id,)).fetchone()
    if not row or row[0] != ref.get("url"):
        raise ValueError("公司行动证据URL与文档编号不一致")
    if not Path(row[1]).is_absolute():
        raise ValueError("公司行动原文须为本地绝对路径")
    path = Path(row[1]).resolve(strict=True)
    allowed = Path(raw_root).resolve(strict=True)
    if not path.is_relative_to(allowed) or not path.is_file() or path.stat().st_size > MAX_EVIDENCE_BYTES:
        raise ValueError("公司行动原文路径或大小不合规")
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as handle:
        while chunk := handle.read(min(HASH_CHUNK_BYTES, MAX_EVIDENCE_BYTES - total + 1)):
            total += len(chunk)
            if total > MAX_EVIDENCE_BYTES:
                raise ValueError("公司行动原文路径或大小不合规")
            digest.update(chunk)
    if digest.hexdigest() != ref.get("sha256"):
        raise ValueError("公司行动原文哈希已改变，须重新核验")


def validate_bundle(bundle, universe, start, end, conn, raw_root):
    from .etf_corporate_ledger import validate_actions
    _day(start)
    _day(end)
    if start > end or bundle.get("schema_version") != 1:
        raise ValueError("公司行动核验范围或版本非法")
    if sorted(bundle.get("universe", [])) != sorted(universe):
        raise ValueError("公司行动核验不能缩小或重复ETF池")
    rows = bundle.get("coverage", [])
    if not isinstance(rows, list) or len(rows) != len(universe):
        raise ValueError("缺少全ETF池公司行动覆盖核验")
    symbols = set()
    references = []
    for row in rows:
        symbol = row.get("symbol")
        if symbol not in universe or symbol in symbols:
            raise ValueError("公司行动覆盖标的重复或越界")
        symbols.add(symbol)
        if row.get("status") != "PRIMARY_AND_MARKET_RECONCILED" or _day(row.get("start")) > start or _day(row.get("end")) < end:
            raise ValueError(f"{symbol} 公司行动覆盖尚未核验到整个研究窗口")
        refs = row.get("evidence", [])
        if {r.get("role") for r in refs} != {"PRIMARY", "INDEPENDENT"} or len({r.get("url") for r in refs}) < 2:
            raise ValueError("覆盖核验须有主源及独立对照；空聚合表不是无行动证明")
        publishers = {role: set() for role in ("PRIMARY", "INDEPENDENT")}
        for ref in refs:
            url = ref.get("url")
            if not isinstance(url, str) or any(ord(char) <= 32 for char in url):
                raise ValueError("覆盖证据URL须为不含账户信息的HTTP(S)地址")
            try:
                parsed = urlsplit(url)
                if (parsed.scheme not in ("http", "https") or not parsed.hostname
                        or parsed.username is not None or parsed.password is not None):
                    raise ValueError
                publishers[ref["role"]].add(parsed.hostname)
            except ValueError:
                raise ValueError("覆盖证据URL须为不含账户信息的HTTP(S)地址") from None
        if not any(
                a != b for a in publishers["PRIMARY"] for b in publishers["INDEPENDENT"]):
            raise ValueError("覆盖核验不能把同站不同URL当成独立对照")
        references.extend(refs)
    events = validate_actions(bundle.get("events", []), execution_mode="none")
    for event in events:
        if event["symbol"] not in symbols:
            raise ValueError("公司行动事件越过已核验标的池")
        references.extend(event["verification"]["sources"])
    unique = {}
    for ref in references:
        key = ref.get("document_id")
        signature = (ref.get("url"), ref.get("sha256"))
        if key in unique and unique[key] != signature:
            raise ValueError("同一证据文档有冲突引用")
        if key not in unique:
            _verify_reference(ref, conn, raw_root)
            unique[key] = signature
    frozen = {"schema_version": 1, "universe": list(universe), "coverage": rows, "events": events}
    digest = hashlib.sha256(json.dumps(frozen, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()).hexdigest()
    return {**frozen, "digest": digest}


def load_verified_bundle(universe, start, end, connection_factory=connect, raw_root=None):
    """Never creates tables, writes defaults, fetches sources, or infers absence."""
    with closing(connection_factory()) as conn:
        try:
            row = conn.execute("""SELECT id,metadata_json FROM source_documents
                WHERE document_type='etf_corporate_action_review' ORDER BY id DESC LIMIT 1""").fetchone()
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc):
                raise
            row = None
        if row is None:
            raise ValueError("未复权总收益账本尚缺全池公司行动核验；聚合表、预告或单条结果公告不能替代完整覆盖")
        metadata = json.loads(row[1])
        bundle = validate_bundle(metadata.get("verified_bundle", {}), universe, start, end, conn,
                                 raw_root or DATA_LAKE / "raw/documents")
        return {**bundle, "review_document_id": row[0]}
