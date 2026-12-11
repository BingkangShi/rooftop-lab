"""Immutable internal research artifacts in the ONE existing shared data lake.

This is a ``run_research_round`` persistence callback, not an external-data
collector, evidence reviewer, schema initializer or account service. Construct
with the explicitly configured lake, round ID and style; construction is read
only. A first new write creates a consistent SQLite backup. Exact retries read
the existing artifact; conflicting stage payloads are never overwritten.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time
from urllib.parse import parse_qsl, urlsplit
from uuid import uuid4

from . import subjective_protocol

VERSION = "subjective-shared-artifact-store-1"
STAGES = ("training", "freeze", "validation", "factor_lifecycle")
DOCUMENT_TYPE = "subjective_research_artifact"
MAX_PAYLOAD_BYTES = 256 * 1024 * 1024
_SECRETS = {"password", "passwd", "api_key", "apikey", "token", "access_token", "refresh_token",
            "authorization", "cookie", "client_secret", "private_key"}


class ArtifactStoreError(ValueError):
    """Fixed diagnostic codes only; never embed private payloads or exceptions."""


def canonical(value):
    """Same finite UTF-8 canonical JSON used by the research callback contract."""
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        raise ArtifactStoreError("FINITE_JSON_ARTIFACT_REQUIRED") from None


def _inspect(value, citations, depth=0):
    if depth > 200:
        raise ArtifactStoreError("ARTIFACT_NESTING_BOUNDARY")
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ArtifactStoreError("STRING_JSON_KEYS_REQUIRED")
            if key.lower() in _SECRETS:
                raise ArtifactStoreError("CREDENTIAL_FIELD_FORBIDDEN_IN_RESEARCH_ARTIFACT")
            if key == "source_refs":
                if not isinstance(item, list):
                    raise ArtifactStoreError("SOURCE_REFERENCES_MUST_BE_LIST")
                for ref in item:
                    if isinstance(ref, str) and ref.strip():
                        citations.add(ref)
                    elif isinstance(ref, dict):
                        # Corporate-action audit entries retain the exact
                        # {role,url,sha256} reference objects. Index their URL
                        # without discarding the evidence object or approving it.
                        if (not isinstance(ref.get("role"), str) or not ref["role"].strip()
                                or not isinstance(ref.get("url"), str)
                                or not isinstance(ref.get("sha256"), str)
                                or not re.fullmatch(r"[0-9a-fA-F]{64}", ref["sha256"])):
                            raise ArtifactStoreError("STRUCTURED_SOURCE_REFERENCE_REQUIRED")
                        try:
                            parsed = urlsplit(ref["url"])
                            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                                raise ValueError()
                        except ValueError:
                            raise ArtifactStoreError("PUBLIC_STRUCTURED_SOURCE_URL_REQUIRED") from None
                        if parsed.username or parsed.password or any(k.lower() in _SECRETS for k, _ in parse_qsl(parsed.query)):
                            raise ArtifactStoreError("CREDENTIAL_URL_FORBIDDEN_IN_RESEARCH_ARTIFACT")
                        citations.add(ref["url"])
                    else:
                        raise ArtifactStoreError("SOURCE_REFERENCE_STRING_OR_OBJECT_REQUIRED")
            _inspect(item, citations, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _inspect(item, citations, depth + 1)
    elif isinstance(value, str):
        if value.startswith(("http://", "https://")):
            try:
                parsed = urlsplit(value)
                if parsed.username or parsed.password or any(key.lower() in _SECRETS for key, _ in parse_qsl(parsed.query)):
                    raise ArtifactStoreError("CREDENTIAL_URL_FORBIDDEN_IN_RESEARCH_ARTIFACT")
            except ValueError:
                raise ArtifactStoreError("INVALID_OR_CREDENTIAL_SOURCE_URL") from None
    elif value is not None and type(value) not in (bool, int, float):
        raise ArtifactStoreError("PLAIN_JSON_VALUES_REQUIRED")
    elif type(value) is float and not math.isfinite(value):
        raise ArtifactStoreError("FINITE_JSON_ARTIFACT_REQUIRED")


def _file_sha(path):
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _resolved(path):
    from . import platform_adapter
    return platform_adapter.normalize_resolved_path(path.resolve())


def _within(lake, relative):
    path = lake / relative
    if not _resolved(path).is_relative_to(lake):
        raise ArtifactStoreError("ARTIFACT_PATH_ESCAPES_SHARED_LAKE")
    return path


def _connect(path, *, readonly):
    conn = sqlite3.connect(path.as_uri() + ("?mode=ro" if readonly else "?mode=rw"), uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    if readonly:
        conn.execute("PRAGMA query_only=ON")
    else:
        conn.execute("PRAGMA synchronous=FULL")
    return conn


def _immutable_file(lake, path, body):
    """fsync a private temp, publish exclusively, never replace an existing file."""
    _within(lake, path.relative_to(lake))
    path.parent.mkdir(parents=True, exist_ok=True)
    _within(lake, path.relative_to(lake))
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".artifact-", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path)  # Atomic publish; unlike replace(), cannot overwrite.
        except FileExistsError:
            if path.read_bytes() != body:
                raise ArtifactStoreError("IMMUTABLE_ARTIFACT_FILE_CONFLICT") from None
        if path.read_bytes() != body:
            raise ArtifactStoreError("ARTIFACT_FILE_READBACK_MISMATCH")
        from . import platform_adapter
        platform_adapter.fsync_parent_dir(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)  # Only the exact temp created above.


class SharedArtifactStore:
    """``store(stage, payload)`` is directly reusable as persist_artifact.

    Allowed stages: training, freeze, validation, factor_lifecycle, in order.
    All artifacts of one round/style must reference the same complete frozen
    execution model. Known local document citations must exist. Citations and
    arbitrary upstream attestation flags are retained, NEVER upgraded.

    Files are durable before DB visibility; a crash before commit may leave
    unreferenced files. Identical later persistence can safely reuse them;
    differing contents fail closed. A failed post-commit readback never yields
    a success receipt. Call read_artifact to reconcile an uncertain outcome.
    """

    def __setattr__(self, name, value):
        if getattr(self, "_binding_locked", False) and name in {
                "lake", "db_path", "round_id", "style", "protocol_sha256"}:
            raise AttributeError("RESEARCH_STORE_IDENTITY_IS_IMMUTABLE")
        object.__setattr__(self, name, value)

    def __init__(self, lake, round_id, style, *, frozen_protocol=None):
        if lake is None or not os.environ.get("ARGUS_DATA_LAKE"):
            raise ArtifactStoreError("EXPLICIT_MATCHING_DATA_LAKE_REQUIRED")
        self.lake = _resolved(Path(lake))
        if self.lake != _resolved(Path(os.environ["ARGUS_DATA_LAKE"])):
            raise ArtifactStoreError("EXPLICIT_MATCHING_DATA_LAKE_REQUIRED")
        if (not isinstance(round_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,119}", round_id)
                or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", round_id)):
            raise ArtifactStoreError("SAFE_IMMUTABLE_ROUND_ID_REQUIRED")
        protocol = subjective_protocol.validate_frozen(
            subjective_protocol.freeze_protocol() if frozen_protocol is None else frozen_protocol)
        if style not in protocol["contract"]["styles"]:
            raise ArtifactStoreError("UNKNOWN_RESEARCH_STYLE")
        self.round_id, self.style, self.protocol_sha256 = round_id, style, protocol["sha256"]
        self.db_path = _within(self.lake, Path("db/market_intelligence.db"))
        if not self.db_path.is_file():
            raise ArtifactStoreError("EXISTING_SHARED_DATABASE_REQUIRED")
        with closing(_connect(self.db_path, readonly=True)) as conn:
            for table in ("source_documents", "source_document_versions"):
                conn.execute("SELECT * FROM " + table + " LIMIT 0")
        self._backup = None
        self._binding_locked = True

    def _location(self):
        if (not os.environ.get("ARGUS_DATA_LAKE")
                or _resolved(Path(os.environ["ARGUS_DATA_LAKE"])) != self.lake
                or _resolved(self.lake) != self.lake):
            raise ArtifactStoreError("CONFIGURED_SHARED_LAKE_CHANGED")
        _within(self.lake, self.db_path.relative_to(self.lake))

    def _identity(self, stage):
        if stage not in STAGES:
            raise ArtifactStoreError("UNKNOWN_RESEARCH_ARTIFACT_STAGE")
        return {"version": VERSION, "round_id": self.round_id, "style": self.style,
                "stage": stage, "protocol_sha256": self.protocol_sha256}

    def _key(self, stage):
        return sha256(canonical(self._identity(stage)).encode()).hexdigest()

    def _model(self, stage, payload):
        if not isinstance(payload, dict):
            raise ArtifactStoreError("RESEARCH_PAYLOAD_OBJECT_REQUIRED")
        if stage == "factor_lifecycle":
            if any(not isinstance(payload.get(phase), dict) or payload[phase].get("window") != phase
                   or payload[phase].get("kind") != "FACTOR_LIFECYCLE_RESULT" for phase in ("training", "validation")):
                raise ArtifactStoreError("FACTOR_LIFECYCLE_STAGE_BINDING_MISMATCH")
            return None
        backtest = payload.get("backtest") if stage == "training" else payload
        if stage == "training" and (not isinstance(payload.get("factor_lifecycle"), dict)
                or payload["factor_lifecycle"].get("kind") != "FACTOR_LIFECYCLE_RESULT"
                or payload["factor_lifecycle"].get("window") != "training"):
            raise ArtifactStoreError("TRAINING_LIFECYCLE_BINDING_REQUIRED")
        if stage != "freeze" and (not isinstance(backtest, dict) or backtest.get("style") != self.style
                or backtest.get("phase") != stage or backtest.get("kind") != "SUBJECTIVE_PHASE_BACKTEST"):
            raise ArtifactStoreError("BACKTEST_STAGE_OR_STYLE_BINDING_MISMATCH")
        model = payload if stage == "freeze" else backtest.get("frozen_execution_model")
        if (not isinstance(model, dict) or model.get("kind") != "FROZEN_EXECUTION_MODEL"
                or model.get("style") != self.style or model.get("protocol_sha256") != self.protocol_sha256
                or model.get("sha256") != sha256(canonical({k: v for k, v in model.items() if k != "sha256"}).encode()).hexdigest()):
            raise ArtifactStoreError("FROZEN_EXECUTION_IDENTITY_OR_HASH_MISMATCH")
        return model

    def _ensure_backup(self):
        if self._backup is None:
            self._backup = {"path": None, "disabled": True, "sqlite_consistent": True,
                            "quick_check": "ok", "before_first_new_artifact": True}
        return self._backup

    def _read(self, conn, stage):
        doc = conn.execute("SELECT * FROM source_documents WHERE doc_key=?", (self._key(stage),)).fetchone()
        if doc is None:
            return None
        versions = conn.execute("SELECT * FROM source_document_versions WHERE document_id=? ORDER BY id", (doc["id"],)).fetchall()
        if len(versions) != 1:
            raise ArtifactStoreError("IMMUTABLE_ARTIFACT_VERSION_COUNT_MISMATCH")
        version = versions[0]
        metadata = json.loads(doc["metadata_json"])
        if metadata.get("identity") != self._identity(stage) or doc["document_type"] != DOCUMENT_TYPE:
            raise ArtifactStoreError("STORED_ARTIFACT_BINDING_MISMATCH")
        for field in ("title", "body", "content_hash", "metadata_json", "raw_path", "captured_at"):
            if doc[field] != version[field]:
                raise ArtifactStoreError("DOCUMENT_VERSION_READBACK_MISMATCH")
        body = doc["body"].encode("utf-8")
        if (sha256(body).hexdigest() != metadata["payload_sha256"]
                or sha256((doc["title"] + "\n" + doc["body"]).encode()).hexdigest() != doc["content_hash"]):
            raise ArtifactStoreError("STORED_ARTIFACT_HASH_MISMATCH")
        payload = json.loads(doc["body"])
        if canonical(payload) != doc["body"]:
            raise ArtifactStoreError("STORED_PAYLOAD_IS_NOT_CANONICAL")
        self._model(stage, payload)
        citations = set()
        _inspect(payload, citations)
        digest = metadata["payload_sha256"]
        prefix = Path(self.round_id) / self.style
        expected_raw = _within(self.lake, Path("raw/documents/subjective_research") / prefix / (stage + "_" + digest + ".json"))
        expected_research = _within(self.lake, Path("research/subjective_models") / prefix / (stage + ".json"))
        expected_manifest = {"identity": self._identity(stage), "payload_sha256": digest,
                             "raw_path": str(expected_raw), "doc_key": self._key(stage), "evidence_verified": False}
        if (doc["title"] != f"Subjective research {self.round_id} / {self.style} / {stage}"
                or metadata.get("upstream_source_refs") != sorted(citations)
                or metadata.get("evidence_verified") is not False
                or doc["raw_path"] != str(expected_raw) or metadata["research_path"] != str(expected_research)
                or metadata["file_manifest"] != expected_manifest):
            raise ArtifactStoreError("STORED_MANIFEST_OR_CITATION_BINDING_MISMATCH")
        for field, expected in (("raw_path", body), ("research_path", canonical(metadata["file_manifest"]).encode())):
            path = Path(doc["raw_path"] if field == "raw_path" else metadata[field])
            if not path.is_absolute() or not _resolved(path).is_relative_to(self.lake) or path.read_bytes() != expected:
                raise ArtifactStoreError("STORED_ARTIFACT_FILE_READBACK_MISMATCH")
        return {"persisted": True, "payload_sha256": metadata["payload_sha256"], "stored_payload": payload,
                "source_refs": [f"trad://source-document-versions/{version['id']}", f"trad://source-documents/{doc['id']}"],
                "document_id": doc["id"], "document_version_id": version["id"], "raw_path": doc["raw_path"],
                "research_path": metadata["research_path"], "identity": metadata["identity"],
                "upstream_source_refs": metadata["upstream_source_refs"], "backup": metadata["backup"],
                "storage": "EXISTING_SHARED_SOURCE_DOCUMENTS", "evidence_verified": False}

    def read_artifact(self, stage):
        """Read/verify an existing stage without writes, migrations or backups."""
        self._location()
        self._identity(stage)
        with closing(_connect(self.db_path, readonly=True)) as conn:
            conn.execute("BEGIN")
            return self._read(conn, stage)

    def __call__(self, stage, payload):
        self._location()
        identity = self._identity(stage)
        citations = set()
        _inspect(payload, citations)
        body = canonical(payload)
        raw = body.encode("utf-8")
        if len(raw) > MAX_PAYLOAD_BYTES:
            raise ArtifactStoreError("RESEARCH_ARTIFACT_SIZE_BOUNDARY")
        model = self._model(stage, payload)
        digest = sha256(raw).hexdigest()
        existing = self.read_artifact(stage)
        if existing is not None:
            if existing["payload_sha256"] != digest:
                raise ArtifactStoreError("IMMUTABLE_RESEARCH_STAGE_CONFLICT")
            return {**existing, "idempotent": True}
        backup = self._ensure_backup()
        captured = datetime.now(timezone.utc).isoformat()
        title = f"Subjective research {self.round_id} / {self.style} / {stage}"
        prefix = Path(self.round_id) / self.style
        raw_path = _within(self.lake, Path("raw/documents/subjective_research") / prefix / (stage + "_" + digest + ".json"))
        research_path = _within(self.lake, Path("research/subjective_models") / prefix / (stage + ".json"))
        manifest = {"identity": identity, "payload_sha256": digest, "raw_path": str(raw_path),
                    "doc_key": self._key(stage), "evidence_verified": False}
        metadata = {"identity": identity, "payload_sha256": digest, "research_path": str(research_path),
                    "file_manifest": manifest, "backup": backup, "upstream_source_refs": sorted(citations),
                    "evidence_verified": False, "origin": "INTERNAL_RESEARCH_ARTIFACT_NOT_MARKET_SOURCE"}
        with closing(_connect(self.db_path, readonly=False)) as conn:
            try:
                conn.execute("BEGIN IMMEDIATE")
                existing = self._read(conn, stage)
                if existing is not None:
                    if existing["payload_sha256"] != digest:
                        raise ArtifactStoreError("IMMUTABLE_RESEARCH_STAGE_CONFLICT")
                    conn.rollback()
                    return {**existing, "idempotent": True}
                predecessors = {name: self._read(conn, name) for name in STAGES[:STAGES.index(stage)]}
                if any(item is None for item in predecessors.values()):
                    raise ArtifactStoreError("PREDECESSOR_ARTIFACT_MISSING")
                if stage != "training":
                    trained = predecessors["training"]["stored_payload"]["backtest"]["frozen_execution_model"]
                    if model is not None and model != trained:
                        raise ArtifactStoreError("FROZEN_MODEL_CHANGED_BETWEEN_STAGES")
                    if (stage == "factor_lifecycle" and payload["validation"].get("frozen_model_sha256")
                            != trained.get("factor_model", {}).get("model_sha256")):
                        raise ArtifactStoreError("LIFECYCLE_FROZEN_FACTOR_BINDING_MISMATCH")
                    if (stage == "factor_lifecycle" and payload["training"]
                            != predecessors["training"]["stored_payload"]["factor_lifecycle"]):
                        raise ArtifactStoreError("TRAINING_LIFECYCLE_CHANGED_AFTER_FREEZE")
                for ref in citations:
                    match = re.fullmatch(r"trad://(source-documents|source-document-versions)/(\d+)", ref)
                    if match:
                        table = "source_documents" if match[1] == "source-documents" else "source_document_versions"
                        if conn.execute("SELECT 1 FROM " + table + " WHERE id=?", (int(match[2]),)).fetchone() is None:
                            raise ArtifactStoreError("CITED_SHARED_DOCUMENT_DOES_NOT_EXIST")
                _immutable_file(self.lake, raw_path, raw)
                _immutable_file(self.lake, research_path, canonical(manifest).encode())
                content_hash = sha256((title + "\n" + body).encode()).hexdigest()
                meta = canonical(metadata)
                doc_id = conn.execute("""INSERT INTO source_documents
                    (doc_key,document_type,title,body,source_url,source_name,published_at,observed_at,
                     captured_at,raw_path,content_hash,metadata_json) VALUES(?,?,?,?,?,?,NULL,NULL,?,?,?,?)""",
                    (self._key(stage), DOCUMENT_TYPE, title, body,
                     "research://subjective/" + self.round_id + "/" + self.style + "/" + stage,
                     "RoofTop internal subjective research", captured, str(raw_path), content_hash, meta)).lastrowid
                conn.execute("""INSERT INTO source_document_versions
                    (document_id,captured_at,title,body,content_hash,metadata_json,raw_path) VALUES(?,?,?,?,?,?,?)""",
                    (doc_id, captured, title, body, content_hash, meta, str(raw_path)))
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        # A new connection after COMMIT proves visibility, rather than trusting
        # a write cursor, in-memory payload or state file as a success receipt.
        receipt = self.read_artifact(stage)
        if receipt is None or receipt["payload_sha256"] != digest:
            raise ArtifactStoreError("COMMITTED_ARTIFACT_READBACK_FAILED")
        return {**receipt, "idempotent": False}
