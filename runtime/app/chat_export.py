"""Export one persisted Chat research session; no model, network or DB writes."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .db import DB_PATH

MAX_ROWS = 10_000
MAX_BYTES = 20 * 1024 * 1024
REDACTED = "<REDACTED>"


class ExportError(RuntimeError):
    """Safe error; never return DB paths or stored credentials."""


def _sensitive_key(key):
    normalized = re.sub(r"[^a-z0-9]", "", str(key).lower())
    return (any(word in normalized for word in ("apikey", "password", "passwd", "secret", "credential", "cookie", "authorization", "privatekey", "config"))
            or normalized.endswith("token")
            or normalized in {"token", "accesstoken", "refreshtoken", "bearertoken", "config", "configuration", "settings", "headers", "requestheaders", "environment", "env", "rawresponse", "rawpath", "path", "cwd", "systemprompt"})


def _safe_url(match):
    value = match.group(0)
    try:
        parsed = urlsplit(value)
        if parsed.scheme.lower() == "file":
            return REDACTED
        host = parsed.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        if parsed.port:
            host += f":{parsed.port}"
        query = [(key, REDACTED if _sensitive_key(key) or "signature" in key.lower() or key.lower() == "sig" else val)
                 for key, val in parse_qsl(parsed.query, keep_blank_values=True)]
        return urlunsplit((parsed.scheme, host, parsed.path, urlencode(query), ""))
    except (ValueError, TypeError):
        return REDACTED


def _safe_text(value):
    text = re.sub(r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----[\s\S]*?-----END (?:[A-Z ]+ )?PRIVATE KEY-----", REDACTED, value)
    text = re.sub(r"(?i)\b(?:https?|file)://[^\s<>\"']+", _safe_url, text)
    text = re.sub(r"(?i)\b(?:sk-[a-z0-9_-]{8,}|eyJ[a-z0-9_-]+\.[a-z0-9_-]+\.[a-z0-9_-]+)\b", REDACTED, text)
    text = re.sub(r"(?i)\bBearer\s+[^\s,;\"']+", "Bearer " + REDACTED, text)
    text = re.sub(r"(?i)((?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|token|password|passwd|secret|authorization|cookie|密码|密钥)[\"']?\s*[:=：]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s,;，；}\]]+)", lambda match: match.group(1) + REDACTED, text)
    return text


def _sanitize(value, depth=0):
    if depth > 35:
        raise ExportError("研究记录嵌套过深，未生成不完整导出")
    if isinstance(value, dict):
        return {str(key): _sanitize(item, depth + 1) for key, item in value.items() if not _sensitive_key(key)}
    if isinstance(value, list):
        return [_sanitize(item, depth + 1) for item in value]
    if isinstance(value, str):
        return _safe_text(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _object(raw):
    if not raw:
        return {}
    if len(raw.encode("utf-8")) > MAX_BYTES:
        raise ExportError("单条研究记录过大，未生成不完整导出")
    try:
        return json.loads(raw, parse_constant=lambda _: None)
    except (ValueError, TypeError):
        return {"record_warning": "此持久化 JSON 不可解析，未导出原始内容"}


def _pick(value, keys):
    return {key: value[key] for key in keys if isinstance(value, dict) and key in value}


def _rows(conn, sql, args=()):
    values = conn.execute(sql, args).fetchmany(MAX_ROWS + 1)
    if len(values) > MAX_ROWS:
        raise ExportError("会话记录超过单次导出上限，未截断或生成不完整文件")
    return [dict(value) for value in values]


def _decode(row, fields):
    result = dict(row)
    for field in fields:
        if field in result:
            result[field.removesuffix("_json")] = _object(result.pop(field))
    return result


def export_session(session_id: int, path: Path | None = None) -> dict:
    if type(session_id) is not int or not 1 <= session_id <= 9_223_372_036_854_775_807:
        raise ValueError("导出需要有效的正整数会话编号")
    try:
        with closing(sqlite3.connect((path or DB_PATH).resolve().as_uri() + "?mode=ro", uri=True, timeout=10)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only=ON")
            conn.execute("BEGIN")
            session = conn.execute("SELECT id,title,created_at,updated_at FROM chat_sessions WHERE id=?", (session_id,)).fetchone()
            if not session:
                raise ValueError("尚未找到该会话；请选择已保存的对话再导出")
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            messages = _rows(conn, "SELECT id,role,content,model_name,created_at FROM chat_messages WHERE session_id=? AND role IN ('user','assistant') ORDER BY id", (session_id,))
            audits = []
            if "analysis_runs" in tables:
                rows = _rows(conn, """SELECT id,agent_name,input_snapshot,output_snapshot,model_name,created_at
                    FROM analysis_runs WHERE agent_name IN ('Agent Chat','Investment Harness Planner')
                    AND json_valid(input_snapshot) AND json_type(input_snapshot,'$.session_id')='integer'
                    AND json_extract(input_snapshot,'$.session_id')=? ORDER BY id""", (session_id,))
                for row in rows:
                    original, output = _object(row.pop("input_snapshot")), _object(row.pop("output_snapshot"))
                    audits.append({**row, "input": _pick(original, ("session_id", "original_session_id", "request_id", "question", "purpose", "limits", "local_context")),
                                   "output": _pick(output, ("status", "content", "message_id", "plan", "run_key", "plan_hash", "accounting", "accounting_status", "citations", "context", "execution_started", "draft_outcome_unknown", "error_code", "error"))})
            runs = []
            if "harness_runs" in tables:
                linked = _rows(conn, """SELECT * FROM harness_runs WHERE json_valid(context_json)
                    AND json_extract(context_json,'$.investment_harness.origin')='main_agent_chat'
                    AND json_type(context_json,'$.investment_harness.metadata.chat_session_id')='integer'
                    AND json_extract(context_json,'$.investment_harness.metadata.chat_session_id')=? ORDER BY id""", (session_id,))
                for row in linked:
                    guard = _object(row["context_json"]).get("investment_harness", {})
                    safe_run = _pick(row, ("id", "run_key", "workflow", "intent", "status", "current_step", "error", "retry_of", "created_at", "started_at", "updated_at", "finished_at"))
                    safe_run.update({field.removesuffix("_json"): _object(row[field]) for field in ("input_json", "plan_json", "result_json")})
                    safe_run["guard"] = _pick(guard, ("origin", "plan_hash", "limits", "confirmed_at", "deadline_at"))
                    safe_run["guard"]["metadata"] = _pick(guard.get("metadata"), ("chat_session_id", "planner_request_id", "planner_analysis_id", "analysis_id", "assumptions", "read_only_evidence", "accounting"))
                    record = {"run": safe_run}
                    for key, table, columns, fields in (
                        ("events", "harness_run_events", "id,sequence,event_type,level,message,payload_json,created_at", ("payload_json",)),
                        ("tool_calls", "harness_tool_calls", "id,step_key,tool_name,risk_level,status,arguments_json,result_json,error,attempts,created_at,started_at,finished_at", ("arguments_json", "result_json")),
                        ("approvals", "harness_approvals", "id,approval_key,tool_call_id,action,summary,status,request_json,resolution_json,requested_at,resolved_at,resolved_by", ("request_json", "resolution_json")),
                    ):
                        record[key] = [_decode(item, fields) for item in _rows(conn, f"SELECT {columns} FROM {table} WHERE run_id=? ORDER BY id", (row["id"],))] if table in tables else []
                    runs.append(record)
            payload = {"schema": "rooftop.chat-research-export", "schema_version": 1,
                       "exported_at": datetime.now(timezone.utc).isoformat(), "session": dict(session),
                       "messages": messages, "analysis_audits": audits, "harness_runs": runs,
                       "scope": {"session_id": session_id, "snapshot": "single_read_transaction", "research_only": True, "order_execution": False,
                                 "message_count": len(messages), "audit_count": len(audits), "run_count": len(runs),
                                 "unavailable_sections": [table for table in ("analysis_runs", "harness_runs", "harness_run_events", "harness_tool_calls", "harness_approvals") if table not in tables]},
                       "warnings": ["仅导出已保存记录；运行中的任务为导出时快照，未知状态不代表未收费或未执行。",
                                    "研究对话与引用来源。",
                                    "不读取 API 配置；凭证字段与常见密钥文本已过滤。文件仍含研究对话和个人信息，分享前请自行复核。"]}
        clean = _sanitize(payload)
        if len(json.dumps(clean, ensure_ascii=False, allow_nan=False).encode("utf-8")) > MAX_BYTES:
            raise ExportError("会话导出超过 20 MiB，未截断或生成不完整文件")
        return clean
    except sqlite3.Error:
        raise ExportError("会话数据库暂不可读；未修改数据或启动模型，请稍后重试") from None
