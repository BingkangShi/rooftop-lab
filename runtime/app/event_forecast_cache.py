# -*- coding: utf-8 -*-
"""Local Event Forecast Cache, Process Inspector, User Override Layer & Anti-Reverse-Proxy Guard.

Implements:
1. Command prohibition against reverse-proxied (`反代`) third-party Agent App model APIs
   (`enforce_event_forecast_api_policy`, DSH exempt as native host while event forecast models
   always execute via RoofTop Data Backend workflows & official Data Backend model APIs).
2. Automatic local baseline caching under `DATA_LAKE / "State" / "event_forecast_local_cache.json"`
   whenever event graph details or completed multi-role simulation runs are fetched/finished from
   the Data Backend, keeping `backend_baseline` strictly separated from `user_overrides`.
3. Structured user modification (`cache_update`) and one-click/Agent restoration (`cache_reset`)
   of locally cached prediction conclusions, scenario probabilities, expected/scenario price curves
   (with automatic probability-weighted `expected.values` recomputation across `>= now_index`),
   stage judgements, decision bands, and causal node overrides.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import threading
from typing import Any
import uuid

from . import db

_CACHE_LOCK = threading.RLock()

ANTI_REVERSE_PROXY_POLICY_ERROR = (
    "【风控禁令】明令禁止通过第三方 Agent App 反代（Reverse Proxy）接口提供事件预测模型 API！"
    "主流 Agent App 均不支持反代调用，高并发多角色推演触发反代将导致您的 Agent 账号被封禁（DSH 除外，DSH 不封号）。"
    "事件预测固定使用 RoofTop 数据后端工作流及数据后端提供的官方模型 API。"
)

UI_API_POLICY_WARNING = (
    "⚠️ 模型 API 规范：事件预测统一由 RoofTop 数据后端工作流与后端模型 API 执行"
    "（支持通过 Agent 查询推演过程并修订本地缓存结果）。"
    "明令禁止使用第三方 Agent App 反代接口提供预测模型 API，否则极易触发平台风控导致封号（DSH 除外，DSH 不封号）。"
)

ALLOWED_BACKEND_API_IDS: frozenset[str] = frozenset({
    "deepseek-flash",
    "gpt-6.2-sol",
    "gpt-6.2-astra",
    "gemini-4-argon",
    "gemini-4-carbon",
    "gpt-6.1-sol",
    "gpt-6-astra",
})

ALLOWED_BACKEND_ROUTE_IDS: frozenset[str] = frozenset({
    "creator-analysis-deepseek",
    "creator-review-gpt62sol",
    "llm-gpt-6.2-astra",
    "llm-gemini-4-argon",
    "llm-gemini-4-carbon",
    "default-deepseek-flash",
    "creator-review-gpt61sol",
    "llm-gpt-6-astra",
})

ALLOWED_WORKFLOW_IDS: frozenset[str] = frozenset({
    "standard_causal_dag",
    "multi_agent_debate_dag",
    "supply_chain_shock_dag",
    "deepseek_harness",
    "standard",
    "dsh",
    "ptc",
    "dsh-ptc",
    "dsh-superagent",
    "dsh_superagent",
    "dsh-superagent-router",
    "dsh_superagent_router",
    "dsh-superagent-worker",
    "dsh_superagent_worker",
    "minimal",
    "dsh-minimal",
    "cordis",
    "dsh-cordis",
    "creator",
})

ALLOWED_MODEL_MODES: frozenset[str] = (
    ALLOWED_BACKEND_API_IDS
    | ALLOWED_BACKEND_ROUTE_IDS
    | ALLOWED_WORKFLOW_IDS
    | frozenset({"dual", "task-route", "deepseek", "deepseek-v4.1-flash", "deepseek-v4-flash", "workflow-config"})
)

FORBIDDEN_API_OVERRIDE_KEYS: frozenset[str] = frozenset({
    "api_base",
    "apibase",
    "base_url",
    "baseurl",
    "endpoint_url",
    "endpoint",
    "api_url",
    "llm_url",
    "model_url",
    "gateway_url",
    "proxy_url",
    "reverse_proxy",
    "reverseproxy",
    "proxy_api",
    "proxyapi",
    "agent_proxy",
    "cli_proxy",
    "cliproxy",
    "cc_switch_url",
    "custom_api_key",
    "llm_api_key",
    "openai_api_key",
    "anthropic_api_key",
    "claude_api_key",
    "gemini_api_key",
    "api_key",
    "apikey",
    "agent_token",
    "oauth_token",
    "bearer_token",
    "access_token",
    "auth_token",
    "session_token",
})

FORBIDDEN_PROXY_MARKERS: tuple[str, ...] = (
    "http://",
    "https://",
    "ws://",
    "wss://",
    "reverse-proxy",
    "reverse_proxy",
    "反代",
    "cli-proxy",
    "cli_proxy",
    "cliproxy",
    "one-api",
    "one_api",
    "new-api",
    "new_api",
    "claude",
    "anthropic",
    "cursor",
    "antigravity",
    "codex",
    "copilot",
    "windsurf",
    "openrouter",
)

_MODEL_CONFIG_KEYS: frozenset[str] = frozenset({
    "model",
    "model_id",
    "model_mode",
    "model_name",
    "route_id",
    "override_api_id",
    "api_id",
})

_PROVIDER_CONFIG_KEYS: frozenset[str] = frozenset({
    "provider",
    "llm_provider",
    "api_provider",
    "model_provider",
})

_ALLOWED_PROVIDERS: frozenset[str] = frozenset({
    "",
    "deepseek",
    "openai-compatible",
    "google gemini (经数据后端转发)",
    "数据后端",
    "数据后端中转",
    "rooftop",
    "rooftop-data-backend",
    "data_backend",
    "data-backend",
    "dsh",
})

_SAFE_PROSE_KEYS: frozenset[str] = frozenset({
    "prompt",
    "scenario",
    "topic",
    "query",
    "q",
    "summary",
    "thesis",
    "user_notes",
    "notes",
    "title",
    "subtitle",
    "description",
    "text",
    "body",
    "excerpt",
    "quote",
    "label",
    "name",
    "content",
    "trigger",
    "invalidation",
    "rationale",
    "objective",
    "source_url",
    "homepage",
    "stage",
    "stage_tag",
    "stage_judgement",
    "sell_band_label",
    "msrp_label",
    "metric_label",
    "unit",
    "fact_opinion",
    "probability_weight",
})

EVENT_FORECAST_API_POLICY: dict[str, Any] = {
    "provider_mode": "data_backend_workflow_only",
    "allow_reverse_proxy": False,
    "dsh_exempt": True,
    "dsh_ban_free": True,
    "allowed_models": ["deepseek-flash", "gpt-6.2-sol", "gpt-6.2-astra", "gemini-4-argon", "gemini-4-carbon"],
    "allowed_routes": [
        "creator-analysis-deepseek",
        "creator-review-gpt62sol",
        "llm-gpt-6.2-astra",
        "llm-gemini-4-argon",
        "llm-gemini-4-carbon",
        "default-deepseek-flash",
    ],
    "warning": UI_API_POLICY_WARNING,
    "enforcement_error": ANTI_REVERSE_PROXY_POLICY_ERROR,
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def cache_file_path() -> Path:
    return Path(db.DATA_LAKE) / "State" / "event_forecast_local_cache.json"


def _contains_forbidden_proxy_marker(raw_val: str) -> bool:
    low = raw_val.strip().lower()
    if not low:
        return False
    # Allow explicit DSH mentions as long as no reverse-proxy URL or 3rd-party proxy marker is attached
    for marker in FORBIDDEN_PROXY_MARKERS:
        if marker in low:
            return True
    if re.search(r"\b(?:127\.0\.0\.1|localhost):\d+\b", low):
        return True
    return False


def validate_backend_workflow_model_id(raw_model: Any, *, allow_modes: bool = False) -> str:
    """Validate a model identifier strictly against Data Backend workflow API catalog."""
    val = str(raw_model or "").strip()
    if not val:
        raise ValueError(ANTI_REVERSE_PROXY_POLICY_ERROR)
    if _contains_forbidden_proxy_marker(val):
        raise ValueError(ANTI_REVERSE_PROXY_POLICY_ERROR)
    allowed = ALLOWED_MODEL_MODES if allow_modes else (ALLOWED_BACKEND_API_IDS | ALLOWED_BACKEND_ROUTE_IDS)
    if val not in allowed and val.lower() not in allowed:
        raise ValueError(ANTI_REVERSE_PROXY_POLICY_ERROR)
    return val


def enforce_event_forecast_api_policy(payload: Any, *, strict_workflow_models: bool = False) -> None:
    """Inspect incoming request/config payloads and reject any attempt to supply reverse-proxied Agent model APIs."""
    if payload is None:
        return
    if not isinstance(payload, (dict, list)):
        return

    def _walk(obj: Any, parent_key: str = "", depth: int = 0) -> None:
        if depth > 12:
            return
        if isinstance(obj, dict):
            # Special check for ComfyUI workflow node definitions (`{"configurable": False, "kind": "io", ...}`)
            is_non_llm_wf_node = (
                "configurable" in obj
                and obj.get("configurable") is False
                and obj.get("kind") in ("io", "tool")
            )
            for raw_k, v in obj.items():
                k = str(raw_k or "").strip()
                k_norm = k.lower().replace("-", "_")
                if k_norm in FORBIDDEN_API_OVERRIDE_KEYS:
                    if v is not None and v != "" and v is not False:
                        raise ValueError(ANTI_REVERSE_PROXY_POLICY_ERROR)
                if k_norm == "node_models" and isinstance(v, dict):
                    for _nid, m_val in v.items():
                        validate_backend_workflow_model_id(m_val, allow_modes=False)
                    continue
                if k_norm in _MODEL_CONFIG_KEYS and v is not None and v != "":
                    if is_non_llm_wf_node:
                        continue
                    validate_backend_workflow_model_id(v, allow_modes=not strict_workflow_models)
                    continue
                if k_norm == "model_ids" and v is not None:
                    if not isinstance(v, (list, tuple)):
                        raise ValueError(ANTI_REVERSE_PROXY_POLICY_ERROR)
                    for item in v:
                        validate_backend_workflow_model_id(item, allow_modes=not strict_workflow_models)
                    continue
                if k_norm in _PROVIDER_CONFIG_KEYS and isinstance(v, str) and v.strip():
                    p_low = v.strip().lower()
                    if p_low not in _ALLOWED_PROVIDERS and _contains_forbidden_proxy_marker(p_low):
                        raise ValueError(ANTI_REVERSE_PROXY_POLICY_ERROR)
                    if p_low not in _ALLOWED_PROVIDERS and "dsh" not in p_low and "数据后端" not in p_low:
                        raise ValueError(ANTI_REVERSE_PROXY_POLICY_ERROR)
                    continue
                if k_norm == "workflow_id" and isinstance(v, str) and v.strip():
                    wf_s = v.strip()
                    if _contains_forbidden_proxy_marker(wf_s):
                        raise ValueError(ANTI_REVERSE_PROXY_POLICY_ERROR)
                if isinstance(v, str):
                    if k_norm not in _SAFE_PROSE_KEYS and parent_key not in ("theater_labels", "theater_descriptions", "impact_labels", "market_impacts", "impacts"):
                        if _contains_forbidden_proxy_marker(v):
                            raise ValueError(ANTI_REVERSE_PROXY_POLICY_ERROR)
                elif isinstance(v, (dict, list)):
                    # Skip deep inspection of graph static catalog `apis` metadata list when saving `wfState` back from UI
                    if k_norm == "apis" and depth == 0 and isinstance(v, list):
                        for api_entry in v:
                            if isinstance(api_entry, dict) and api_entry.get("id"):
                                validate_backend_workflow_model_id(api_entry["id"], allow_modes=False)
                        continue
                    _walk(v, parent_key=k_norm, depth=depth + 1)
        elif isinstance(obj, list):
            for item in obj:
                if isinstance(item, (dict, list)):
                    _walk(item, parent_key=parent_key, depth=depth + 1)
                elif isinstance(item, str) and parent_key not in _SAFE_PROSE_KEYS and parent_key not in ("inputs", "outputs", "keywords", "evidence_gaps", "responds_to", "trace_ids", "roles"):
                    if _contains_forbidden_proxy_marker(item):
                        raise ValueError(ANTI_REVERSE_PROXY_POLICY_ERROR)

    _walk(payload)


def _empty_store() -> dict[str, Any]:
    return {
        "version": 1,
        "updated_at": now_iso(),
        "graphs": {},
        "simulations": {},
    }


def _load_store_unlocked() -> dict[str, Any]:
    path = cache_file_path()
    if not path.is_file():
        return _empty_store()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return _empty_store()
        raw.setdefault("version", 1)
        if not isinstance(raw.get("graphs"), dict):
            raw["graphs"] = {}
        if not isinstance(raw.get("simulations"), dict):
            raw["simulations"] = {}
        return raw
    except (OSError, ValueError, TypeError):
        return _empty_store()


def _save_store_unlocked(store: dict[str, Any]) -> None:
    path = cache_file_path()
    store["updated_at"] = now_iso()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(json.dumps(store, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _safe_json_loads(raw: Any, default: Any = None) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            return json.loads(raw)
        except ValueError:
            return default
    return default


def _active_workflow_summary(workflow_id: str | None = None) -> dict[str, Any]:
    try:
        from . import workflow_configs
        wf_id, _mapping, wf_def = workflow_configs.get_workflow_node_models("event_graph", workflow_id)
        nodes_meta = []
        models_used = []
        for n in wf_def.get("nodes") or []:
            if not n.get("configurable"):
                continue
            api_id = str(n.get("model") or "deepseek-flash")
            spec = workflow_configs.API_BY_ID.get(api_id, workflow_configs.API_BY_ID["deepseek-flash"])
            nodes_meta.append({
                "node_id": n.get("id"),
                "node_title": n.get("title"),
                "stage": n.get("stage"),
                "model": spec["id"],
                "model_label": spec["label"],
                "route_id": spec["route_id"],
            })
            models_used.append(f"{n.get('title')}[{spec['short_label']}]")
        return {
            "workflow_id": wf_id,
            "workflow_name": wf_def.get("name"),
            "workflow_nodes": nodes_meta,
            "models_used": models_used,
        }
    except Exception:
        return {
            "workflow_id": workflow_id or "standard_causal_dag",
            "workflow_name": "标准因果溯源与条件推演工作流",
            "workflow_nodes": [],
            "models_used": ["creator-analysis-deepseek", "creator-review-gpt62sol", "llm-gpt-6.2-astra"],
        }


def _extract_graph_baseline(
    bundle: dict[str, Any],
    *,
    workflow_id: str | None = None,
    models_used: list[str] | None = None,
    workflow_trace: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    graph = bundle.get("graph") if isinstance(bundle.get("graph"), dict) else {}
    nodes = bundle.get("nodes") if isinstance(bundle.get("nodes"), list) else []
    edges = bundle.get("edges") if isinstance(bundle.get("edges"), list) else []
    wf_info = _active_workflow_summary(workflow_id)

    evidence_sources: list[dict[str, Any]] = []
    outcomes: list[dict[str, Any]] = []
    stages_and_factors: list[dict[str, Any]] = []
    counts_by_type: dict[str, int] = {}

    for n in nodes:
        if not isinstance(n, dict):
            continue
        ntype = str(n.get("node_type") or "EVENT")
        counts_by_type[ntype] = counts_by_type.get(ntype, 0) + 1
        props = _safe_json_loads(n.get("properties_json"), {})
        if not isinstance(props, dict):
            props = {}
        body_txt = str(n.get("content") or props.get("body") or props.get("quote") or props.get("summary") or "").strip()
        if ntype in ("source", "SOURCE", "source_claim"):
            if len(evidence_sources) < 24:
                evidence_sources.append({
                    "node_id": n.get("id"),
                    "node_key": n.get("node_key"),
                    "title": n.get("label"),
                    "source_url": n.get("source_url") or props.get("source_url"),
                    "published_at": n.get("published_at") or props.get("published_at") or n.get("observed_at"),
                    "publisher": n.get("publisher") or props.get("source_name"),
                    "excerpt": body_txt[:400],
                })
        elif ntype in ("prediction", "hypothesis", "war_iran", "war_yemen", "war_ru_ua", "war_outcome"):
            outcomes.append({
                "node_id": n.get("id"),
                "node_key": n.get("node_key"),
                "node_type": ntype,
                "label": n.get("label"),
                "probability": props.get("probability_weight") or props.get("prob"),
                "horizon": props.get("horizon"),
                "trigger": props.get("trigger"),
                "summary": props.get("summary") or body_txt[:400],
                "invalidation": props.get("invalidation"),
                "market_impacts": props.get("market_impacts"),
            })
        elif ntype in ("event", "EVENT", "factor", "FACTOR"):
            if len(stages_and_factors) < 30:
                stages_and_factors.append({
                    "node_id": n.get("id"),
                    "node_key": n.get("node_key"),
                    "node_type": ntype,
                    "label": n.get("label"),
                    "summary": props.get("summary") or body_txt[:300],
                })

    if not evidence_sources:
        for n in nodes:
            if not isinstance(n, dict) or str(n.get("node_type") or "") not in ("claim", "CLAIM"):
                continue
            props = _safe_json_loads(n.get("properties_json"), {}) or {}
            evidence_sources.append({
                "node_id": n.get("id"),
                "node_key": n.get("node_key"),
                "title": n.get("label"),
                "source_url": n.get("source_url"),
                "published_at": n.get("observed_at"),
                "excerpt": str(n.get("content") or props.get("body") or n.get("label") or "")[:400],
            })
            if len(evidence_sources) >= 12:
                break

    return {
        "process": {
            "execution_provider": "RoofTop Data Backend",
            "workflow_id": wf_info["workflow_id"],
            "workflow_name": wf_info["workflow_name"],
            "models_used": list(models_used) if models_used else wf_info["models_used"],
            "workflow_nodes": list(workflow_trace) if workflow_trace else wf_info["workflow_nodes"],
            "evidence_sources": evidence_sources,
            "causal_summary": {
                "node_count": len(nodes),
                "edge_count": len(edges),
                "nodes_by_type": counts_by_type,
                "stages_and_factors": stages_and_factors,
            },
        },
        "results": {
            "title": graph.get("title"),
            "thesis": graph.get("thesis") or "",
            "status": graph.get("status"),
            "forecast_as_of": graph.get("forecast_as_of"),
            "horizon_end": graph.get("horizon_end"),
            "scenario_count": graph.get("scenario_count"),
            "outcomes": outcomes,
            "price_curves": copy.deepcopy(graph.get("price_curves")) if isinstance(graph.get("price_curves"), dict) else None,
        },
    }


def _extract_simulation_baseline(run_item: dict[str, Any], *, workflow_id: str | None = None) -> dict[str, Any]:
    wf_info = _active_workflow_summary(workflow_id or (run_item.get("request") or {}).get("workflow_id"))
    seed = run_item.get("seed") if isinstance(run_item.get("seed"), dict) else {}
    report = run_item.get("report") if isinstance(run_item.get("report"), dict) else {}
    turns_raw = run_item.get("turns") if isinstance(run_item.get("turns"), list) else []
    turns_clean = []
    for t in turns_raw:
        if not isinstance(t, dict):
            continue
        out = t.get("output") if isinstance(t.get("output"), dict) else {}
        turns_clean.append({
            "round": t.get("round"),
            "role_id": t.get("role_id"),
            "role_name": t.get("role_name"),
            "turn_id": t.get("turn_id"),
            "stance": out.get("stance"),
            "action": out.get("action"),
            "rationale": out.get("rationale"),
            "invalidation": out.get("invalidation"),
            "source_ids": out.get("source_ids") or [],
            "responds_to": out.get("responds_to") or [],
            "evidence_gaps": out.get("evidence_gaps") or [],
            "created_at": t.get("created_at"),
        })
    models_used = list(wf_info["models_used"])
    if report.get("model") and str(report["model"]) not in models_used:
        models_used.append(str(report["model"]))
    return {
        "process": {
            "execution_provider": "RoofTop Data Backend",
            "execution_mode": run_item.get("execution_mode") or "backend_operator",
            "operator": run_item.get("operator") or "research.event_simulation",
            "workflow_id": wf_info["workflow_id"],
            "workflow_name": wf_info["workflow_name"],
            "models_used": models_used,
            "request": copy.deepcopy(run_item.get("request") or {}),
            "evidence_sources": copy.deepcopy(seed.get("sources") or []),
            "turns": turns_clean,
        },
        "results": {
            "summary": report.get("summary") or "",
            "sections": copy.deepcopy(report.get("sections") or []),
            "forecasts": copy.deepcopy(report.get("forecasts") or []),
        },
    }


def cache_graph_baseline(
    bundle: dict[str, Any] | None,
    *,
    workflow_id: str | None = None,
    models_used: list[str] | None = None,
    workflow_trace: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Persist/refresh the Data Backend baseline for an event graph while preserving any existing `user_overrides`."""
    if not isinstance(bundle, dict) or not isinstance(bundle.get("graph"), dict):
        return None
    graph = bundle["graph"]
    raw_gid = graph.get("id")
    if raw_gid is None:
        return None
    try:
        gid = int(raw_gid)
    except (TypeError, ValueError):
        return None
    gkey = str(gid)
    baseline = _extract_graph_baseline(
        bundle,
        workflow_id=workflow_id,
        models_used=models_used,
        workflow_trace=workflow_trace,
    )
    stamp = now_iso()
    with _CACHE_LOCK:
        store = _load_store_unlocked()
        existing = store["graphs"].get(gkey)
        preserved_overrides = (
            copy.deepcopy(existing.get("user_overrides"))
            if isinstance(existing, dict) and isinstance(existing.get("user_overrides"), dict)
            else {}
        )
        entry = {
            "graph_id": gid,
            "graph_key": str(graph.get("graph_key") or ""),
            "title": str(graph.get("title") or f"事件图 #{gid}"),
            "cached_at": existing.get("cached_at", stamp) if isinstance(existing, dict) else stamp,
            "baseline_refreshed_at": stamp,
            "backend_baseline": baseline,
            "user_overrides": preserved_overrides,
        }
        store["graphs"][gkey] = entry
        _save_store_unlocked(store)
        return entry


def cache_simulation_baseline(
    run_item: dict[str, Any] | None,
    *,
    workflow_id: str | None = None,
) -> dict[str, Any] | None:
    """Persist/refresh the Data Backend baseline for a completed multi-role simulation run while preserving `user_overrides`."""
    if not isinstance(run_item, dict) or not run_item.get("id"):
        return None
    rid = str(run_item["id"]).strip()
    if not rid:
        return None
    gid = int(run_item.get("graph_id") or 0)
    seed = run_item.get("seed") if isinstance(run_item.get("seed"), dict) else {}
    baseline = _extract_simulation_baseline(run_item, workflow_id=workflow_id)
    stamp = now_iso()
    with _CACHE_LOCK:
        store = _load_store_unlocked()
        existing = store["simulations"].get(rid)
        preserved_overrides = (
            copy.deepcopy(existing.get("user_overrides"))
            if isinstance(existing, dict) and isinstance(existing.get("user_overrides"), dict)
            else {}
        )
        entry = {
            "run_id": rid,
            "graph_id": gid,
            "title": str(run_item.get("graph_title") or seed.get("title") or f"事件图 #{gid} 推演"),
            "status": str(run_item.get("status") or "COMPLETED"),
            "cached_at": existing.get("cached_at", stamp) if isinstance(existing, dict) else stamp,
            "baseline_refreshed_at": stamp,
            "backend_baseline": baseline,
            "user_overrides": preserved_overrides,
        }
        store["simulations"][rid] = entry
        _save_store_unlocked(store)
        return entry


def has_active_overrides(overrides: dict[str, Any] | None) -> bool:
    if not isinstance(overrides, dict) or not overrides:
        return False
    meaningful_keys = (
        "summary",
        "thesis",
        "user_notes",
        "points",
        "sections",
        "forecasts",
        "node_overrides",
        "price_curve_overrides",
    )
    for k in meaningful_keys:
        val = overrides.get(k)
        if val is not None and val != "" and val != {} and val != []:
            return True
    return False


def _parse_probability_weight(raw_prob: Any) -> float:
    if isinstance(raw_prob, str):
        s = raw_prob.strip()
        if s.endswith("%"):
            val = float(s[:-1].strip()) / 100.0
        else:
            val = float(s)
            if val > 1.0 and val <= 100.0:
                val = val / 100.0
    elif isinstance(raw_prob, (int, float)) and not isinstance(raw_prob, bool):
        val = float(raw_prob)
        if val > 1.0 and val <= 100.0:
            val = val / 100.0
    else:
        raise ValueError(f"无效的情景概率值: {raw_prob!r}")
    if not math.isfinite(val) or val < 0.0:
        raise ValueError(f"情景概率不能为负数或非有限数值: {raw_prob!r}")
    return val


def _format_prob_label(weight: float) -> str:
    pct = round(weight * 100.0, 2)
    if abs(pct - round(pct)) < 1e-6:
        return f"{int(round(pct))}%"
    return f"{pct:g}%"


def _round_like_baseline(value: float, reference_values: list[Any]) -> float | int:
    ints_only = bool(reference_values) and all(
        isinstance(v, int) or (isinstance(v, float) and v.is_integer() and abs(v) >= 500)
        for v in reference_values
        if isinstance(v, (int, float))
    )
    if ints_only and abs(value) >= 500:
        return int(round(value))
    return round(float(value), 4)


def _apply_value_vector_override(
    current_vals: list[Any],
    override_spec: Any,
    timestamps: list[dict[str, Any]],
    now_index: int,
) -> list[float | int]:
    n = len(current_vals)
    out: list[float | int] = list(current_vals)
    if isinstance(override_spec, list):
        nums = [_round_like_baseline(float(x), current_vals) for x in override_spec]
        if len(nums) == n:
            return nums
        if len(nums) == n - now_index:
            out[now_index:] = nums
            return out
        if now_index + 1 < n and len(nums) == n - now_index - 1:
            out[now_index + 1 :] = nums
            return out
        for i in range(min(n, len(nums))):
            out[i] = nums[i]
        return out
    if isinstance(override_spec, dict):
        key_to_idx: dict[str, int] = {}
        for idx, ts_item in enumerate(timestamps):
            if isinstance(ts_item, dict):
                if ts_item.get("key") is not None:
                    key_to_idx[str(ts_item["key"]).strip().upper()] = idx
                if ts_item.get("label") is not None:
                    key_to_idx[str(ts_item["label"]).strip()] = idx
        for raw_k, raw_v in override_spec.items():
            ks = str(raw_k).strip()
            target_idx: int | None = None
            if ks.isdigit() and 0 <= int(ks) < n:
                target_idx = int(ks)
            elif ks.upper() in key_to_idx:
                target_idx = key_to_idx[ks.upper()]
            elif ks in key_to_idx:
                target_idx = key_to_idx[ks]
            if target_idx is not None:
                out[target_idx] = _round_like_baseline(float(raw_v), current_vals)
    return out


def _apply_metric_price_override(
    metric: dict[str, Any],
    m_ov: dict[str, Any],
    timestamps: list[dict[str, Any]],
    now_index: int,
) -> None:
    series_list = metric.get("series") if isinstance(metric.get("series"), list) else []
    n_ts = len(timestamps) or (len(series_list[0].get("values") or []) if series_list else 0)
    now_idx = max(0, min(int(now_index), max(0, n_ts - 1)))

    recompute_expected = False

    # 1. Update scenario series values if specified
    series_values_ov = m_ov.get("series_values")
    if isinstance(series_values_ov, dict) and series_list:
        by_code = {str(k).strip().upper(): v for k, v in series_values_ov.items()}
        for s in series_list:
            if not isinstance(s, dict):
                continue
            code_up = str(s.get("code") or "").strip().upper()
            if code_up in by_code and isinstance(s.get("values"), list):
                s["values"] = _apply_value_vector_override(s["values"], by_code[code_up], timestamps, now_idx)
                recompute_expected = True

    # 2. Update scenario probabilities if specified
    probs_ov = m_ov.get("probabilities")
    if isinstance(probs_ov, dict) and probs_ov and series_list:
        parsed_probs = {str(k).strip().upper(): _parse_probability_weight(v) for k, v in probs_ov.items()}
        specified_codes = set()
        for s in series_list:
            if isinstance(s, dict) and str(s.get("code") or "").strip().upper() in parsed_probs:
                specified_codes.add(str(s.get("code") or "").strip().upper())
        if specified_codes:
            spec_sum = sum(parsed_probs[c] for c in specified_codes)
            unspec_series = [
                s for s in series_list
                if isinstance(s, dict) and str(s.get("code") or "").strip().upper() not in specified_codes
            ]
            if not unspec_series or spec_sum >= 1.0 - 1e-6:
                norm_div = spec_sum if spec_sum > 0 else 1.0
                for s in series_list:
                    if not isinstance(s, dict):
                        continue
                    c_up = str(s.get("code") or "").strip().upper()
                    w = (parsed_probs[c_up] / norm_div) if c_up in specified_codes else 0.0
                    s["weight"] = round(w, 6)
                    s["prob"] = _format_prob_label(w)
            else:
                rem_target = max(0.0, 1.0 - spec_sum)
                old_rem_sum = sum(float(s.get("weight") or 0.0) for s in unspec_series)
                for s in series_list:
                    if not isinstance(s, dict):
                        continue
                    c_up = str(s.get("code") or "").strip().upper()
                    if c_up in specified_codes:
                        w = parsed_probs[c_up]
                    elif old_rem_sum > 0:
                        w = float(s.get("weight") or 0.0) * (rem_target / old_rem_sum)
                    else:
                        w = rem_target / len(unspec_series)
                    s["weight"] = round(w, 6)
                    s["prob"] = _format_prob_label(w)
            recompute_expected = True

    # 3. Recompute probability-weighted expected.values across forecast horizons >= now_idx
    exp_obj = metric.get("expected")
    if not isinstance(exp_obj, dict) and series_list and n_ts:
        exp_obj = {
            "code": "EXP",
            "name": "概率加权期望均值曲线 (Expected)",
            "prob": "100%加权",
            "color": "#fbbf24",
            "values": list(series_list[0].get("values") or []),
        }
        metric["expected"] = exp_obj

    if recompute_expected and isinstance(exp_obj, dict) and isinstance(exp_obj.get("values"), list) and series_list:
        exp_vals = list(exp_obj["values"])
        valid_series = [
            s for s in series_list
            if isinstance(s, dict) and isinstance(s.get("values"), list) and len(s["values"]) == len(exp_vals)
        ]
        w_total = sum(max(0.0, float(s.get("weight") or 0.0)) for s in valid_series)
        if valid_series and w_total > 0:
            for idx in range(now_idx, len(exp_vals)):
                weighted_val = sum((max(0.0, float(s.get("weight") or 0.0)) / w_total) * float(s["values"][idx]) for s in valid_series)
                exp_vals[idx] = _round_like_baseline(weighted_val, exp_obj["values"])
            exp_obj["values"] = exp_vals

    # 4. Explicit expected_values override (applied after recomputation if user explicitly supplied targets)
    if m_ov.get("expected_values") is not None and isinstance(exp_obj, dict) and isinstance(exp_obj.get("values"), list):
        exp_obj["values"] = _apply_value_vector_override(exp_obj["values"], m_ov["expected_values"], timestamps, now_idx)

    # 5. Stage judgement & sell_band overrides
    if isinstance(m_ov.get("stage_judgement"), str) and m_ov["stage_judgement"].strip():
        metric["stage_judgement"] = m_ov["stage_judgement"].strip()
    if isinstance(m_ov.get("sell_band"), (list, tuple)) and len(m_ov["sell_band"]) == 2:
        low_b, high_b = float(m_ov["sell_band"][0]), float(m_ov["sell_band"][1])
        if low_b > high_b:
            low_b, high_b = high_b, low_b
        ref_v = (exp_obj or {}).get("values") if isinstance(exp_obj, dict) else []
        metric["sell_band"] = [_round_like_baseline(low_b, ref_v or []), _round_like_baseline(high_b, ref_v or [])]
    if isinstance(m_ov.get("sell_band_label"), str) and m_ov["sell_band_label"].strip():
        metric["sell_band_label"] = m_ov["sell_band_label"].strip()


def apply_graph_overrides(bundle: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return a copy of `bundle` with any locally cached `user_overrides` overlaid cleanly."""
    if not isinstance(bundle, dict) or not isinstance(bundle.get("graph"), dict):
        return bundle
    raw_gid = bundle["graph"].get("id")
    if raw_gid is None:
        return bundle
    try:
        gkey = str(int(raw_gid))
    except (TypeError, ValueError):
        return bundle

    with _CACHE_LOCK:
        store = _load_store_unlocked()
        entry = store["graphs"].get(gkey)
        overrides = copy.deepcopy(entry.get("user_overrides")) if isinstance(entry, dict) else None

    if not has_active_overrides(overrides):
        return bundle

    assert isinstance(overrides, dict)
    out = copy.deepcopy(bundle)
    graph = out["graph"]

    # 1. Thesis / summary / user_notes
    rev_thesis = overrides.get("thesis") if overrides.get("thesis") is not None else overrides.get("summary")
    if isinstance(rev_thesis, str) and rev_thesis.strip():
        graph["thesis"] = rev_thesis.strip()
    if isinstance(overrides.get("summary"), str) and overrides["summary"].strip():
        graph["summary"] = overrides["summary"].strip()

    # 2. Node overrides (matched by str(node.id) or node.node_key)
    node_ov_map = overrides.get("node_overrides")
    if isinstance(node_ov_map, dict) and node_ov_map and isinstance(out.get("nodes"), list):
        for n in out["nodes"]:
            if not isinstance(n, dict):
                continue
            nid_str = str(n.get("id") or "")
            nkey_str = str(n.get("node_key") or "")
            ov = node_ov_map.get(nid_str) or node_ov_map.get(nkey_str)
            if not isinstance(ov, dict):
                continue
            if isinstance(ov.get("label"), str) and ov["label"].strip():
                n["label"] = ov["label"].strip()
            if isinstance(ov.get("content"), str) and ov["content"].strip():
                n["content"] = ov["content"].strip()
            props = _safe_json_loads(n.get("properties_json"), {})
            if not isinstance(props, dict):
                props = {}
            changed_props = False
            if ov.get("probability") is not None:
                prob_txt = (
                    _format_prob_label(_parse_probability_weight(ov["probability"]))
                    if not (isinstance(ov["probability"], str) and "概率" in ov["probability"])
                    else str(ov["probability"]).strip()
                )
                props["probability_weight"] = f"修订概率 {prob_txt}" if not prob_txt.startswith(("概率", "分支", "综合", "修订")) else prob_txt
                changed_props = True
            for p_field in ("summary", "body", "trigger", "invalidation", "horizon"):
                if isinstance(ov.get(p_field), str) and ov[p_field].strip():
                    props[p_field] = ov[p_field].strip()
                    changed_props = True
            if isinstance(ov.get("content"), str) and ov["content"].strip() and "summary" in props and "summary" not in ov:
                props["summary"] = ov["content"].strip()
                changed_props = True
            if changed_props:
                n["properties_json"] = json.dumps(props, ensure_ascii=False, sort_keys=True)

    # 3. Price curve overrides
    pc = graph.get("price_curves")
    pc_ov_list = overrides.get("price_curve_overrides")
    if isinstance(pc, dict) and isinstance(pc.get("metrics"), list) and pc["metrics"] and isinstance(pc_ov_list, list):
        ts = pc.get("timestamps") if isinstance(pc.get("timestamps"), list) else []
        now_idx = int(pc.get("now_index") if pc.get("now_index") is not None else 0)
        metrics = pc["metrics"]
        for m_ov in pc_ov_list:
            if not isinstance(m_ov, dict):
                continue
            target_metric: dict[str, Any] | None = None
            target_mid = str(m_ov.get("metric_id") or "").strip()
            if target_mid:
                target_metric = next((m for m in metrics if isinstance(m, dict) and str(m.get("id") or "") == target_mid), None)
            if target_metric is None:
                m_idx = int(m_ov.get("metric_index") or 0)
                if 0 <= m_idx < len(metrics) and isinstance(metrics[m_idx], dict):
                    target_metric = metrics[m_idx]
            if target_metric is not None:
                _apply_metric_price_override(target_metric, m_ov, ts, now_idx)

            # Sync probability labels onto corresponding prediction nodes (`pred-<code>`) when probabilities changed
            if isinstance(target_metric, dict) and isinstance(m_ov.get("probabilities"), dict) and isinstance(out.get("nodes"), list):
                prob_by_node_key = {
                    str(s.get("node_key") or f"pred-{str(s.get('code') or '').lower()}"): str(s.get("prob") or "")
                    for s in (target_metric.get("series") or [])
                    if isinstance(s, dict) and s.get("prob")
                }
                for n in out["nodes"]:
                    if not isinstance(n, dict):
                        continue
                    nk = str(n.get("node_key") or "")
                    if nk in prob_by_node_key:
                        props = _safe_json_loads(n.get("properties_json"), {})
                        if isinstance(props, dict):
                            props["probability_weight"] = f"综合概率 {prob_by_node_key[nk]}"
                            n["properties_json"] = json.dumps(props, ensure_ascii=False, sort_keys=True)

    mod_at = str(overrides.get("modified_at") or now_iso())
    u_notes = str(overrides.get("user_notes") or "")
    graph["local_cache_modified"] = True
    graph["local_modified_at"] = mod_at
    graph["user_notes"] = u_notes
    out["local_cache_modified"] = True
    out["local_modified_at"] = mod_at
    out["user_notes"] = u_notes
    return out


def _normalize_sections_from_points(points_or_sections: list[Any], base_sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for idx, item in enumerate(points_or_sections):
        base_sec = base_sections[idx] if idx < len(base_sections) and isinstance(base_sections[idx], dict) else {}
        if isinstance(item, str):
            normalized.append({
                "title": base_sec.get("title") or f"修订要点 {idx + 1}",
                "text": item.strip(),
                "trace_ids": base_sec.get("trace_ids") or [],
                "source_ids": base_sec.get("source_ids") or [],
            })
        elif isinstance(item, dict):
            normalized.append({
                "title": str(item.get("title") or base_sec.get("title") or f"修订要点 {idx + 1}").strip(),
                "text": str(item.get("text") or item.get("content") or item.get("detail") or base_sec.get("text") or "").strip(),
                "trace_ids": item.get("trace_ids") if isinstance(item.get("trace_ids"), list) else (base_sec.get("trace_ids") or []),
                "source_ids": item.get("source_ids") if isinstance(item.get("source_ids"), list) else (base_sec.get("source_ids") or []),
            })
    return normalized


def apply_simulation_overrides(run_item: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return a copy of `run_item` with any locally cached `user_overrides` overlaid cleanly."""
    if not isinstance(run_item, dict) or not run_item.get("id"):
        return run_item
    rid = str(run_item["id"]).strip()
    gid_str = str(int(run_item.get("graph_id") or 0))

    with _CACHE_LOCK:
        store = _load_store_unlocked()
        sim_entry = store["simulations"].get(rid)
        sim_ov = copy.deepcopy(sim_entry.get("user_overrides")) if isinstance(sim_entry, dict) else None
        graph_entry = store["graphs"].get(gid_str)
        graph_ov = copy.deepcopy(graph_entry.get("user_overrides")) if isinstance(graph_entry, dict) else None

    sim_modified = has_active_overrides(sim_ov)
    graph_modified = has_active_overrides(graph_ov)
    if not sim_modified and not graph_modified:
        return run_item

    out = copy.deepcopy(run_item)
    eff_ov = sim_ov if (sim_modified and isinstance(sim_ov, dict)) else {}
    g_ov = graph_ov if (graph_modified and isinstance(graph_ov, dict)) else {}

    report = out.get("report")
    if not isinstance(report, dict):
        if any(eff_ov.get(k) or g_ov.get(k) for k in ("summary", "sections", "points", "forecasts")):
            report = {"summary": "", "sections": []}
            out["report"] = report

    if isinstance(report, dict):
        rev_sum = eff_ov.get("summary")
        if rev_sum is None and g_ov.get("points") is not None:
            rev_sum = g_ov.get("summary")
        if isinstance(rev_sum, str) and rev_sum.strip():
            report["summary"] = rev_sum.strip()
        pts_or_secs = (
            eff_ov.get("sections")
            or eff_ov.get("points")
            or g_ov.get("sections")
            or g_ov.get("points")
        )
        if isinstance(pts_or_secs, list) and pts_or_secs:
            report["sections"] = _normalize_sections_from_points(pts_or_secs, report.get("sections") or [])
        rev_fc = eff_ov.get("forecasts") or g_ov.get("forecasts")
        if isinstance(rev_fc, list) and rev_fc:
            report["forecasts"] = copy.deepcopy(rev_fc)

    mod_at = str(eff_ov.get("modified_at") or g_ov.get("modified_at") or now_iso())
    u_notes = str(eff_ov.get("user_notes") or g_ov.get("user_notes") or "")
    out["local_cache_modified"] = True
    out["local_modified_at"] = mod_at
    out["user_notes"] = u_notes
    return out


def _normalize_node_overrides_input(existing_map: dict[str, dict[str, Any]], raw_in: Any) -> dict[str, dict[str, Any]]:
    merged = copy.deepcopy(existing_map) if isinstance(existing_map, dict) else {}
    if isinstance(raw_in, dict):
        for k, v in raw_in.items():
            key_s = str(k).strip()
            if not key_s:
                continue
            if isinstance(v, dict):
                merged[key_s] = {**merged.get(key_s, {}), **v}
            elif isinstance(v, str):
                merged[key_s] = {**merged.get(key_s, {}), "content": v}
    elif isinstance(raw_in, list):
        for item in raw_in:
            if not isinstance(item, dict):
                continue
            key_s = str(item.get("node_key") if item.get("node_key") is not None else (item.get("id") if item.get("id") is not None else item.get("node_id") or "")).strip()
            if not key_s:
                continue
            cleaned = {k: v for k, v in item.items() if k not in ("id", "node_id", "node_key")}
            merged[key_s] = {**merged.get(key_s, {}), **cleaned}
    return merged


def _merge_metric_override_list(existing_list: list[dict[str, Any]], incoming_specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = copy.deepcopy(existing_list) if isinstance(existing_list, list) else []
    for inc in incoming_specs:
        if not isinstance(inc, dict):
            continue
        mid = str(inc.get("metric_id") or "").strip()
        midx = int(inc.get("metric_index") or 0)
        matched: dict[str, Any] | None = None
        for cur in out:
            if not isinstance(cur, dict):
                continue
            if mid and str(cur.get("metric_id") or "") == mid:
                matched = cur
                break
            if not mid and not cur.get("metric_id") and int(cur.get("metric_index") or 0) == midx:
                matched = cur
                break
        if matched is None:
            matched = {"metric_index": midx}
            if mid:
                matched["metric_id"] = mid
            out.append(matched)
        # If probabilities or series_values are updated without explicit expected_values in this call,
        # drop any stale explicit expected_values so expected.values auto-recomputes cleanly!
        if ("probabilities" in inc or "series_values" in inc) and "expected_values" not in inc:
            matched.pop("expected_values", None)
        for field in ("metric_id", "metric_index", "probabilities", "expected_values", "series_values", "stage_judgement", "sell_band", "sell_band_label"):
            if field in inc and inc[field] is not None:
                if field in ("probabilities", "series_values") and isinstance(inc[field], dict) and isinstance(matched.get(field), dict):
                    matched[field] = {**matched[field], **inc[field]}
                else:
                    matched[field] = copy.deepcopy(inc[field])
    return out


def _resolve_graph_id(raw_gid: Any, raw_gkey: str = "") -> int | None:
    if raw_gid is not None and str(raw_gid).strip().isdigit():
        return int(str(raw_gid).strip())
    lookup = raw_gkey.strip() or (str(raw_gid).strip() if raw_gid is not None else "")
    if lookup:
        try:
            from . import unified_tools
            for g in unified_tools._list_merged_event_graphs("zh").get("graphs") or []:
                if str(g.get("graph_key") or "") == lookup:
                    return int(g["id"])
        except Exception:
            pass
    return None


def _ensure_cached_targets(gid: int | None, rid: str | None) -> tuple[int | None, str | None]:
    if rid:
        with _CACHE_LOCK:
            has_sim = rid in _load_store_unlocked()["simulations"]
        if not has_sim:
            try:
                from . import event_simulation
                run_obj = event_simulation.get(rid)
                cache_simulation_baseline(run_obj)
                if gid is None and run_obj.get("graph_id"):
                    gid = int(run_obj["graph_id"])
            except Exception:
                pass
    if gid is not None:
        with _CACHE_LOCK:
            has_graph = str(gid) in _load_store_unlocked()["graphs"]
        if not has_graph:
            try:
                from . import server
                bundle = server.event_graph_payload(gid)
                if bundle is not None:
                    cache_graph_baseline(bundle)
            except Exception:
                pass
    return gid, rid


def cache_list(*, graph_id: int | str | None = None) -> dict[str, Any]:
    """List all locally cached event forecasts and their local user modification status."""
    filter_gid = _resolve_graph_id(graph_id) if graph_id is not None else None
    with _CACHE_LOCK:
        store = _load_store_unlocked()

    graphs_out = []
    for gkey, entry in sorted(store["graphs"].items(), key=lambda kv: str(kv[1].get("baseline_refreshed_at") or ""), reverse=True):
        if not isinstance(entry, dict):
            continue
        egid = int(entry.get("graph_id") or (int(gkey) if str(gkey).isdigit() else 0))
        if filter_gid is not None and egid != filter_gid:
            continue
        ov = entry.get("user_overrides") if isinstance(entry.get("user_overrides"), dict) else {}
        modified = has_active_overrides(ov)
        base_res = ((entry.get("backend_baseline") or {}).get("results") or {})
        base_proc = ((entry.get("backend_baseline") or {}).get("process") or {})
        graphs_out.append({
            "graph_id": egid,
            "graph_key": entry.get("graph_key") or "",
            "title": entry.get("title") or "",
            "cached_at": entry.get("cached_at"),
            "baseline_refreshed_at": entry.get("baseline_refreshed_at"),
            "workflow_id": base_proc.get("workflow_id"),
            "models_used": base_proc.get("models_used") or [],
            "has_price_curves": bool(base_res.get("price_curves")),
            "local_cache_modified": modified,
            "local_modified_at": ov.get("modified_at") if modified else None,
            "user_notes": ov.get("user_notes", "") if modified else "",
        })

    sims_out = []
    for rid, entry in sorted(store["simulations"].items(), key=lambda kv: str(kv[1].get("baseline_refreshed_at") or ""), reverse=True):
        if not isinstance(entry, dict):
            continue
        egid = int(entry.get("graph_id") or 0)
        if filter_gid is not None and egid != filter_gid:
            continue
        ov = entry.get("user_overrides") if isinstance(entry.get("user_overrides"), dict) else {}
        modified = has_active_overrides(ov)
        base_proc = ((entry.get("backend_baseline") or {}).get("process") or {})
        sims_out.append({
            "run_id": rid,
            "graph_id": egid,
            "title": entry.get("title") or "",
            "status": entry.get("status") or "COMPLETED",
            "cached_at": entry.get("cached_at"),
            "baseline_refreshed_at": entry.get("baseline_refreshed_at"),
            "turn_count": len(base_proc.get("turns") or []),
            "local_cache_modified": modified,
            "local_modified_at": ov.get("modified_at") if modified else None,
            "user_notes": ov.get("user_notes", "") if modified else "",
        })

    return {
        "cache_path": str(cache_file_path()),
        "updated_at": store.get("updated_at"),
        "graph_count": len(graphs_out),
        "simulation_count": len(sims_out),
        "modified_graph_count": sum(1 for g in graphs_out if g["local_cache_modified"]),
        "modified_simulation_count": sum(1 for s in sims_out if s["local_cache_modified"]),
        "graphs": graphs_out,
        "simulations": sims_out,
        "api_policy": EVENT_FORECAST_API_POLICY,
    }


def cache_get(
    *,
    graph_id: int | str | None = None,
    run_id: str | None = None,
    auto_populate: bool = True,
) -> dict[str, Any]:
    """Retrieve cached process, Data Backend baseline result, and active local user overrides."""
    gid = _resolve_graph_id(graph_id)
    rid = str(run_id or "").strip() or None
    if gid is None and rid is None:
        raise ValueError("cache_get 需要提供 graph_id 或 run_id")
    if auto_populate:
        gid, rid = _ensure_cached_targets(gid, rid)

    with _CACHE_LOCK:
        store = _load_store_unlocked()
        g_entry = copy.deepcopy(store["graphs"].get(str(gid))) if gid is not None else None
        s_entry = copy.deepcopy(store["simulations"].get(rid)) if rid is not None else None
        if s_entry is None and gid is not None:
            # Find latest cached simulation for this graph_id if any
            matches = [
                copy.deepcopy(v)
                for v in store["simulations"].values()
                if isinstance(v, dict) and int(v.get("graph_id") or 0) == gid
            ]
            if matches:
                matches.sort(key=lambda x: str(x.get("baseline_refreshed_at") or ""), reverse=True)
                s_entry = matches[0]

    if g_entry is None and s_entry is None:
        raise ValueError(f"本地缓存中未找到对应事件预测记录（graph_id={gid}, run_id={rid}）")

    g_ov = (g_entry or {}).get("user_overrides") if isinstance(g_entry, dict) else {}
    s_ov = (s_entry or {}).get("user_overrides") if isinstance(s_entry, dict) else {}
    g_mod = has_active_overrides(g_ov)
    s_mod = has_active_overrides(s_ov)

    # Also compute effective overlaid graph summary/price_curves for immediate Agent inspection
    effective_graph = None
    if gid is not None:
        try:
            from . import server
            live_bundle = server.event_graph_payload(gid)
            if isinstance(live_bundle, dict) and isinstance(live_bundle.get("graph"), dict):
                effective_graph = {
                    "id": gid,
                    "title": live_bundle["graph"].get("title"),
                    "thesis": live_bundle["graph"].get("thesis"),
                    "price_curves": live_bundle["graph"].get("price_curves"),
                    "local_cache_modified": bool(live_bundle["graph"].get("local_cache_modified", False)),
                    "local_modified_at": live_bundle["graph"].get("local_modified_at"),
                    "user_notes": live_bundle["graph"].get("user_notes", ""),
                }
        except Exception:
            effective_graph = None

    return {
        "cache_path": str(cache_file_path()),
        "graph_id": gid,
        "run_id": rid or (s_entry.get("run_id") if isinstance(s_entry, dict) else None),
        "local_cache_modified": bool(g_mod or s_mod),
        "local_modified_at": (g_ov.get("modified_at") if g_mod else None) or (s_ov.get("modified_at") if s_mod else None),
        "user_notes": (g_ov.get("user_notes") if g_mod else None) or (s_ov.get("user_notes") if s_mod else "") or "",
        "graph_cache": g_entry,
        "simulation_cache": s_entry,
        "effective_graph_result": effective_graph,
        "api_policy": EVENT_FORECAST_API_POLICY,
    }


def cache_update(payload: dict[str, Any]) -> dict[str, Any]:
    """Apply structured user modifications to locally cached prediction results without mutating `backend_baseline`."""
    if not isinstance(payload, dict):
        raise ValueError("cache_update 参数必须为 JSON 对象")
    enforce_event_forecast_api_policy(payload)

    if isinstance(payload.get("params"), dict):
        payload = {**payload["params"], **{k: v for k, v in payload.items() if k != "params"}}

    gid = _resolve_graph_id(payload.get("graph_id"), str(payload.get("graph_key") or ""))
    rid = str(payload.get("run_id") or payload.get("simulation_id") or "").strip() or None
    if gid is None and rid is None:
        raise ValueError("cache_update 需要提供有效的 graph_id 或 run_id")

    gid, rid = _ensure_cached_targets(gid, rid)

    # Collect metric price curve override specs from either top-level fields or nested `price_curve_overrides`
    incoming_pc_specs: list[dict[str, Any]] = []
    raw_pco = payload.get("price_curve_overrides")
    if isinstance(raw_pco, list):
        incoming_pc_specs.extend(x for x in raw_pco if isinstance(x, dict))
    elif isinstance(raw_pco, dict):
        if any(k in raw_pco for k in ("probabilities", "expected_values", "series_values", "stage_judgement", "sell_band", "sell_band_label")):
            incoming_pc_specs.append(raw_pco)
        else:
            for m_key, m_val in raw_pco.items():
                if isinstance(m_val, dict):
                    incoming_pc_specs.append({"metric_id": str(m_key), **m_val})

    top_pc_fields = {
        k: payload[k]
        for k in ("metric_id", "metric_index", "probabilities", "expected_values", "series_values", "stage_judgement", "sell_band", "sell_band_label")
        if k in payload and payload[k] is not None
    }
    if any(k in top_pc_fields for k in ("probabilities", "expected_values", "series_values", "stage_judgement", "sell_band", "sell_band_label")):
        incoming_pc_specs.append(top_pc_fields)

    # Validate probabilities eagerly so bad values fail fast before saving
    for spec in incoming_pc_specs:
        if isinstance(spec.get("probabilities"), dict):
            for _sc, pv in spec["probabilities"].items():
                _parse_probability_weight(pv)
        if spec.get("sell_band") is not None:
            sb = spec["sell_band"]
            if not isinstance(sb, (list, tuple)) or len(sb) != 2:
                raise ValueError("sell_band 必须是包含 [下沿, 上沿] 两个数值的数组")
            float(sb[0])
            float(sb[1])

    stamp = now_iso()
    updated_targets: list[str] = []

    with _CACHE_LOCK:
        store = _load_store_unlocked()

        if gid is not None:
            gkey = str(gid)
            g_entry = store["graphs"].get(gkey)
            if not isinstance(g_entry, dict):
                raise ValueError(f"未找到事件图 #{gid}，无法修改本地预测缓存")
            g_ov = dict(g_entry.get("user_overrides") or {})

            if isinstance(payload.get("thesis"), str) and payload["thesis"].strip():
                g_ov["thesis"] = payload["thesis"].strip()
            if isinstance(payload.get("summary"), str) and payload["summary"].strip():
                g_ov["summary"] = payload["summary"].strip()
                if "thesis" not in payload:
                    g_ov["thesis"] = payload["summary"].strip()
            if "user_notes" in payload or "notes" in payload:
                note_val = payload.get("user_notes") if "user_notes" in payload else payload.get("notes")
                g_ov["user_notes"] = str(note_val or "").strip()
            if isinstance(payload.get("points"), list):
                g_ov["points"] = copy.deepcopy(payload["points"])
            if isinstance(payload.get("sections"), list):
                g_ov["sections"] = copy.deepcopy(payload["sections"])
            if isinstance(payload.get("forecasts"), list):
                g_ov["forecasts"] = copy.deepcopy(payload["forecasts"])
            if payload.get("node_overrides") is not None:
                g_ov["node_overrides"] = _normalize_node_overrides_input(
                    g_ov.get("node_overrides") or {},
                    payload["node_overrides"],
                )
            if incoming_pc_specs:
                g_ov["price_curve_overrides"] = _merge_metric_override_list(
                    g_ov.get("price_curve_overrides") or [],
                    incoming_pc_specs,
                )

            if not has_active_overrides(g_ov) and rid is None:
                raise ValueError("请至少提供一项要修订的本地预测字段（如 summary / thesis / user_notes / probabilities / expected_values / series_values / stage_judgement / sell_band / node_overrides）")

            if has_active_overrides(g_ov):
                g_ov["modified_at"] = stamp
                g_entry["user_overrides"] = g_ov
                store["graphs"][gkey] = g_entry
                updated_targets.append(f"graph:{gid}")

        if rid is not None:
            s_entry = store["simulations"].get(rid)
            if not isinstance(s_entry, dict):
                raise ValueError(f"未找到推演任务 {rid}，无法修改本地预测缓存")
            s_ov = dict(s_entry.get("user_overrides") or {})
            if isinstance(payload.get("summary"), str) and payload["summary"].strip():
                s_ov["summary"] = payload["summary"].strip()
            if "user_notes" in payload or "notes" in payload:
                note_val = payload.get("user_notes") if "user_notes" in payload else payload.get("notes")
                s_ov["user_notes"] = str(note_val or "").strip()
            if isinstance(payload.get("points"), list):
                s_ov["points"] = copy.deepcopy(payload["points"])
            if isinstance(payload.get("sections"), list):
                s_ov["sections"] = copy.deepcopy(payload["sections"])
            if isinstance(payload.get("forecasts"), list):
                s_ov["forecasts"] = copy.deepcopy(payload["forecasts"])
            if has_active_overrides(s_ov):
                s_ov["modified_at"] = stamp
                s_entry["user_overrides"] = s_ov
                store["simulations"][rid] = s_entry
                updated_targets.append(f"simulation:{rid}")

        _save_store_unlocked(store)

    res = cache_get(graph_id=gid, run_id=rid, auto_populate=False)
    res["updated_targets"] = updated_targets
    try:
        from . import account_cloud_sync
        gk_val = str(((res.get("graph") or {}).get("graph_key")) or "").strip()
        if gk_val:
            account_cloud_sync.clear_tombstone("forecast_override", f"graph:{gk_val}")
        if rid:
            account_cloud_sync.clear_tombstone("forecast_override", f"sim:{rid}")
        account_cloud_sync.trigger_account_sync_async(force=True)
    except Exception:
        pass
    return res


def cache_reset(
    payload: dict[str, Any] | None = None,
    *,
    graph_id: int | str | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Clear local `user_overrides` for `graph_id` and/or `run_id`, restoring original Data Backend predictions."""
    body = dict(payload or {})
    if isinstance(body.get("params"), dict):
        body = {**body["params"], **{k: v for k, v in body.items() if k != "params"}}
    enforce_event_forecast_api_policy(body)

    raw_gid = graph_id if graph_id is not None else body.get("graph_id")
    raw_rid = run_id if run_id is not None else (body.get("run_id") or body.get("simulation_id"))
    reset_all = bool(body.get("all", False))

    gid = _resolve_graph_id(raw_gid, str(body.get("graph_key") or ""))
    rid = str(raw_rid or "").strip() or None
    if not reset_all and gid is None and rid is None:
        raise ValueError("cache_reset 需要提供 graph_id 或 run_id（或 all=true）")

    cleared_graphs: list[int] = []
    cleared_simulations: list[str] = []

    with _CACHE_LOCK:
        store = _load_store_unlocked()
        if reset_all:
            for gk, ge in store["graphs"].items():
                if isinstance(ge, dict) and has_active_overrides(ge.get("user_overrides")):
                    ge["user_overrides"] = {}
                    cleared_graphs.append(int(ge.get("graph_id") or (int(gk) if str(gk).isdigit() else 0)))
            for rk, se in store["simulations"].items():
                if isinstance(se, dict) and has_active_overrides(se.get("user_overrides")):
                    se["user_overrides"] = {}
                    cleared_simulations.append(rk)
        else:
            if gid is not None:
                ge = store["graphs"].get(str(gid))
                if isinstance(ge, dict):
                    ge["user_overrides"] = {}
                    cleared_graphs.append(gid)
                # When resetting by graph_id without a specific run_id, also reset overrides on simulations of this graph
                if rid is None:
                    for rk, se in store["simulations"].items():
                        if isinstance(se, dict) and int(se.get("graph_id") or 0) == gid and has_active_overrides(se.get("user_overrides")):
                            se["user_overrides"] = {}
                            cleared_simulations.append(rk)
            if rid is not None:
                se = store["simulations"].get(rid)
                if isinstance(se, dict):
                    se["user_overrides"] = {}
                    cleared_simulations.append(rid)
        _save_store_unlocked(store)

    try:
        from . import account_cloud_sync
        for cg_id in cleared_graphs:
            ge = store.get("graphs", {}).get(str(cg_id))
            gk_val = str((ge or {}).get("graph_key") or cg_id).strip()
            if gk_val:
                account_cloud_sync.record_tombstone("forecast_override", f"graph:{gk_val}")
        for cr_id in cleared_simulations:
            account_cloud_sync.record_tombstone("forecast_override", f"sim:{cr_id}")
        account_cloud_sync.trigger_account_sync_async(force=True)
    except Exception:
        pass

    restored_graph = None
    if gid is not None:
        try:
            from . import server
            live_bundle = server.event_graph_payload(gid)
            if isinstance(live_bundle, dict) and isinstance(live_bundle.get("graph"), dict):
                restored_graph = {
                    "id": gid,
                    "title": live_bundle["graph"].get("title"),
                    "thesis": live_bundle["graph"].get("thesis"),
                    "price_curves": live_bundle["graph"].get("price_curves"),
                    "local_cache_modified": bool(live_bundle["graph"].get("local_cache_modified", False)),
                }
        except Exception:
            restored_graph = None

    return {
        "reset": True,
        "graph_id": gid,
        "run_id": rid,
        "cleared_graphs": cleared_graphs,
        "cleared_simulations": cleared_simulations,
        "local_cache_modified": False,
        "restored_graph_result": restored_graph,
        "api_policy": EVENT_FORECAST_API_POLICY,
    }


def get_forecast_process(
    *,
    graph_id: int | str | None = None,
    graph_key: str = "",
    run_id: str | None = None,
    lang: str = "zh",
) -> dict[str, Any]:
    """Return full prediction process (Data Backend workflow routing, evidence sources, causal chain,
    11-role multi-round debate) AND current prediction results (including local cache revision status)."""
    from . import event_simulation, i18n_translate, server

    gid = _resolve_graph_id(graph_id, graph_key)
    rid = str(run_id or "").strip() or None
    if gid is None and rid is None:
        raise ValueError("forecast_process 需要提供 graph_id（或 graph_key）或 simulation_id / run_id")

    sim_detail: dict[str, Any] | None = None
    if rid:
        sim_detail = event_simulation.get(rid)
        if gid is None and sim_detail.get("graph_id"):
            gid = int(sim_detail["graph_id"])

    bundle: dict[str, Any] | None = None
    if gid is not None:
        bundle = server.event_graph_payload(gid)
        if bundle is None and sim_detail is None:
            raise ValueError(f"未找到事件图谱：#{gid}")

    if sim_detail is None and gid is not None:
        try:
            sim_list = event_simulation.listing(graph_id=gid)
            runs = sim_list.get("runs") or []
            chosen = next((r for r in runs if r.get("status") == "COMPLETED"), runs[0] if runs else None)
            if isinstance(chosen, dict) and chosen.get("id"):
                rid = str(chosen["id"])
                sim_detail = event_simulation.get(rid)
        except Exception:
            sim_detail = None

    if bundle is not None:
        cache_graph_baseline(bundle)
    if sim_detail is not None and sim_detail.get("status") == "COMPLETED":
        cache_simulation_baseline(sim_detail)

    if lang == "en":
        if bundle is not None:
            bundle = i18n_translate.localize_event_graph_detail(bundle, lang="en")
        if sim_detail is not None:
            sim_detail = i18n_translate.localize_event_simulation(sim_detail, lang="en")

    with _CACHE_LOCK:
        store = _load_store_unlocked()
        g_entry = copy.deepcopy(store["graphs"].get(str(gid))) if gid is not None else None
        s_entry = copy.deepcopy(store["simulations"].get(rid)) if rid is not None else None

    wf_info = _active_workflow_summary()
    g_meta = (bundle or {}).get("graph") or {}
    g_base = ((g_entry or {}).get("backend_baseline") or {})
    g_ov = ((g_entry or {}).get("user_overrides") or {})
    s_ov = ((s_entry or {}).get("user_overrides") or {})
    modified = bool(
        g_meta.get("local_cache_modified")
        or (sim_detail or {}).get("local_cache_modified")
        or has_active_overrides(g_ov)
        or has_active_overrides(s_ov)
    )

    evidence_sources = list((g_base.get("process") or {}).get("evidence_sources") or [])
    if not evidence_sources and sim_detail and isinstance(sim_detail.get("seed"), dict):
        evidence_sources = list(sim_detail["seed"].get("sources") or [])

    role_debate = None
    sim_report = None
    if isinstance(sim_detail, dict):
        role_debate = {
            "run_id": sim_detail.get("id"),
            "status": sim_detail.get("status"),
            "execution_mode": sim_detail.get("execution_mode") or "backend_operator",
            "operator": sim_detail.get("operator") or "research.event_simulation",
            "rounds": (sim_detail.get("request") or {}).get("rounds"),
            "scenario": (sim_detail.get("request") or {}).get("scenario"),
            "completed_calls": sim_detail.get("completed_calls"),
            "turn_count": len(sim_detail.get("turns") or []),
            "turns": sim_detail.get("turns") or [],
        }
        sim_report = sim_detail.get("report")

    return {
        "graph_id": gid,
        "run_id": rid,
        "title": g_meta.get("title") or (sim_detail or {}).get("graph_title") or ((sim_detail or {}).get("seed") or {}).get("title"),
        "local_cache_modified": modified,
        "local_modified_at": g_meta.get("local_modified_at") or (sim_detail or {}).get("local_modified_at"),
        "user_notes": g_meta.get("user_notes") or (sim_detail or {}).get("user_notes") or "",
        "process": {
            "execution_provider": "RoofTop Data Backend",
            "workflow_id": wf_info["workflow_id"],
            "workflow_name": wf_info["workflow_name"],
            "workflow_nodes": wf_info["workflow_nodes"],
            "models_used": (g_base.get("process") or {}).get("models_used") or wf_info["models_used"],
            "evidence_sources": evidence_sources,
            "causal_chain": (g_base.get("process") or {}).get("causal_summary") or {
                "node_count": len((bundle or {}).get("nodes") or []),
                "edge_count": len((bundle or {}).get("edges") or []),
            },
            "role_debate": role_debate,
        },
        "results": {
            "thesis": g_meta.get("thesis") or "",
            "status": g_meta.get("status"),
            "forecast_as_of": g_meta.get("forecast_as_of"),
            "horizon_end": g_meta.get("horizon_end"),
            "scenario_count": g_meta.get("scenario_count"),
            "outcomes": (g_base.get("results") or {}).get("outcomes") or [],
            "simulation_report": sim_report,
            "price_curves": g_meta.get("price_curves"),
        },
        "cache": {
            "cache_path": str(cache_file_path()),
            "has_graph_override": has_active_overrides(g_ov),
            "has_simulation_override": has_active_overrides(s_ov),
            "graph_overrides": g_ov if has_active_overrides(g_ov) else {},
            "simulation_overrides": s_ov if has_active_overrides(s_ov) else {},
        },
        "api_policy": EVENT_FORECAST_API_POLICY,
    }
