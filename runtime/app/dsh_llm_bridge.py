"""DSH (DeepSeek Harness) LLM Provider Bridge for RoofTop Lab.

Discovers LLM models exposed by the RoofTop Data Backend (`/v1/models`),
persists the user's provider toggle and per-model selection in
`<DATA_LAKE>/config/dsh_llm_provider.json`, and proxies chat/reasoning
invocations to `/v1/models/invoke` through `app.data_backend_client` so raw
upstream provider API keys never leave the Data Backend.
"""

from __future__ import annotations

import json
from pathlib import Path
import threading
import time
from typing import Any
import uuid

from . import data_backend_client as data_backend
from .db import DATA_LAKE

PROVIDER_ID = "rooftop-backend"
PROVIDER_NAME = "RoofTop Lab (数据后端)"

_SETTINGS_LOCK = threading.RLock()

# Canonical metadata for RoofTop Data Backend LLM models (`category == "llm"`).
KNOWN_MODEL_SPECS: dict[str, dict[str, Any]] = {
    "deepseek-flash": {
        "id": "deepseek-flash",
        "label": "DeepSeek V4.1 Flash",
        "vendor": "DeepSeek",
        "description": "RoofTop 数据后端 · DeepSeek V4.1 Flash 高速推理与工具调用模型",
        "context_window": 131072,
        "max_output_tokens": 131072,
        "supports_reasoning": True,
        "reasoning_efforts": [
            {"id": "off", "name": "Off", "description": "关闭深度思考，极速响应"},
            {"id": "low", "name": "Low", "description": "轻量推理"},
            {"id": "high", "name": "High", "description": "标准深度思考"},
            {"id": "max", "name": "Max", "description": "最大推理预算 (128K 输出)"},
        ],
        "default_effort": "high",
    },
    "gpt-6.2-sol": {
        "id": "gpt-6.2-sol",
        "label": "GPT-6.2 Sol",
        "vendor": "OpenAI",
        "description": "RoofTop 数据后端 · OpenAI GPT-6.2 Sol 旗舰编码与量化研究模型",
        "context_window": 262144,
        "max_output_tokens": 128000,
        "supports_reasoning": True,
        "reasoning_efforts": [
            {"id": "low", "name": "Low", "description": "低推理强度"},
            {"id": "medium", "name": "Medium", "description": "均衡推理强度"},
            {"id": "high", "name": "High", "description": "高推理强度"},
            {"id": "xhigh", "name": "X-High", "description": "超高推理强度"},
        ],
        "default_effort": "high",
    },
    "gpt-6.2-astra": {
        "id": "gpt-6.2-astra",
        "label": "GPT-6.2 Astra",
        "vendor": "OpenAI",
        "description": "RoofTop 数据后端 · OpenAI GPT-6.2 Astra 深度规划与多步推演模型",
        "context_window": 262144,
        "max_output_tokens": 128000,
        "supports_reasoning": True,
        "reasoning_efforts": [
            {"id": "low", "name": "Low", "description": "低推理强度"},
            {"id": "medium", "name": "Medium", "description": "均衡推理强度"},
            {"id": "high", "name": "High", "description": "高推理强度"},
            {"id": "xhigh", "name": "X-High", "description": "超高推理强度"},
        ],
        "default_effort": "high",
    },
    "gemini-4-argon": {
        "id": "gemini-4-argon",
        "label": "Gemini 4 Argon",
        "vendor": "Google",
        "description": "RoofTop 数据后端 · Google Gemini 4 Argon 长上下文分析模型",
        "context_window": 262144,
        "max_output_tokens": 65536,
        "supports_reasoning": True,
        "reasoning_efforts": [
            {"id": "low", "name": "Low", "description": "快速推理"},
            {"id": "medium", "name": "Medium", "description": "标准推理"},
            {"id": "high", "name": "High", "description": "深度推理"},
        ],
        "default_effort": "high",
    },
    "gemini-4-carbon": {
        "id": "gemini-4-carbon",
        "label": "Gemini 4 Carbon",
        "vendor": "Google",
        "description": "RoofTop 数据后端 · Google Gemini 4 Carbon 高吞吐低延迟模型",
        "context_window": 262144,
        "max_output_tokens": 65536,
        "supports_reasoning": True,
        "reasoning_efforts": [
            {"id": "low", "name": "Low", "description": "快速推理"},
            {"id": "medium", "name": "Medium", "description": "标准推理"},
            {"id": "high", "name": "High", "description": "深度推理"},
        ],
        "default_effort": "medium",
    },
}

DEFAULT_MODEL_ORDER: tuple[str, ...] = (
    "deepseek-flash",
    "gpt-6.2-sol",
    "gpt-6.2-astra",
    "gemini-4-argon",
    "gemini-4-carbon",
)

ALLOWED_ROLES = frozenset({"system", "developer", "user", "assistant"})


def _settings_file() -> Path:
    return DATA_LAKE / "config" / "dsh_llm_provider.json"


def _load_persisted_prefs() -> dict[str, Any]:
    path = _settings_file()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        return dict(raw) if isinstance(raw, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _write_persisted_prefs(prefs: dict[str, Any]) -> None:
    path = _settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(prefs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _build_model_entry(
    wire_model: str,
    raw_item: dict[str, Any] | None = None,
) -> dict[str, Any]:
    known = KNOWN_MODEL_SPECS.get(wire_model, {})
    raw_item = raw_item or {}
    label = (
        str(raw_item.get("label") or raw_item.get("display_name") or raw_item.get("name") or "").strip()
        or str(known.get("label") or wire_model)
    )
    # Clean provider route suffix if present in backend label while keeping readable model title
    vendor = (
        str(raw_item.get("vendor") or raw_item.get("provider") or "").strip()
        or str(known.get("vendor") or "RoofTop Backend")
    )
    ctx_win = int(
        raw_item.get("context_window")
        or raw_item.get("context_tokens")
        or known.get("context_window")
        or 131072
    )
    max_out = int(
        raw_item.get("max_output_tokens")
        or raw_item.get("max_tokens")
        or known.get("max_output_tokens")
        or 65536
    )
    efforts = known.get("reasoning_efforts") or [
        {"id": "low", "name": "Low", "description": "轻量推理"},
        {"id": "medium", "name": "Medium", "description": "标准推理"},
        {"id": "high", "name": "High", "description": "深度推理"},
    ]
    return {
        "id": wire_model,
        "label": label,
        "vendor": vendor,
        "description": str(known.get("description") or f"RoofTop 数据后端 LLM · {label}"),
        "context_window": ctx_win,
        "max_output_tokens": max_out,
        "supports_reasoning": bool(known.get("supports_reasoning", True)),
        "reasoning_efforts": list(efforts),
        "default_effort": str(known.get("default_effort") or "high"),
    }


def discover_backend_llm_models(*, refresh: bool = False) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Discover `category == 'llm'` models from Data Backend `/v1/models` with clean fallback."""
    backend_url = ""
    try:
        cfg = data_backend.config()
        backend_url = str(cfg.get("base_url") or "").strip()
    except data_backend.BackendError:
        backend_url = ""

    catalog: dict[str, Any] | None = None
    backend_connected = False
    backend_error = ""
    source = "fallback"

    try:
        if refresh:
            res = data_backend.request("/v1/models", timeout=5, quiet_health=True)
            if isinstance(res, dict):
                catalog = res
                backend_connected = True
                source = "live"
        else:
            res = data_backend.model_catalog()
            if isinstance(res, dict):
                catalog = res
                backend_connected = not bool(res.get("local_fallback"))
                source = "catalog" if backend_connected else "local_config"
    except data_backend.BackendError as exc:
        backend_error = str(exc)
    except Exception as exc:
        backend_error = str(exc)

    discovered_by_id: dict[str, dict[str, Any]] = {}
    ordered_ids: list[str] = []

    raw_models = (catalog or {}).get("models") if isinstance(catalog, dict) else None
    if isinstance(raw_models, list):
        for item in raw_models:
            if not isinstance(item, dict):
                continue
            if item.get("enabled") is False:
                continue
            category = str(item.get("category") or "llm").strip().lower()
            if category != "llm":
                continue
            wire_model = str(item.get("model") or item.get("id") or "").strip()
            if not wire_model:
                continue
            if wire_model not in discovered_by_id:
                # Prefer canonical label from KNOWN_MODEL_SPECS when backend row label has slot suffix
                known_spec = KNOWN_MODEL_SPECS.get(wire_model)
                item_for_entry = dict(item)
                if known_spec and known_spec.get("label"):
                    item_for_entry["label"] = known_spec["label"]
                discovered_by_id[wire_model] = _build_model_entry(wire_model, item_for_entry)
                ordered_ids.append(wire_model)

    if not ordered_ids:
        for model_id in DEFAULT_MODEL_ORDER:
            discovered_by_id[model_id] = _build_model_entry(model_id)
            ordered_ids.append(model_id)
    else:
        # Sort known flagship models in canonical order first, followed by any newly added backend LLMs.
        canonical = [m for m in DEFAULT_MODEL_ORDER if m in discovered_by_id]
        extras = [m for m in ordered_ids if m not in canonical]
        ordered_ids = canonical + extras

    models = [discovered_by_id[m] for m in ordered_ids]
    meta = {
        "backend_url": backend_url or data_backend.DEFAULT_BACKEND_URL,
        "backend_connected": backend_connected,
        "backend_error": backend_error,
        "catalog_source": source,
    }
    return models, meta


def get_dsh_llm_settings(*, refresh: bool = False) -> dict[str, Any]:
    """Return current DSH LLM provider configuration and model selection state."""
    with _SETTINGS_LOCK:
        prefs = _load_persisted_prefs()
    models, meta = discover_backend_llm_models(refresh=refresh)
    available_ids = [m["id"] for m in models]

    provider_enabled = prefs.get("provider_enabled")
    if not isinstance(provider_enabled, bool):
        provider_enabled = True

    stored_enabled = prefs.get("enabled_models")
    if isinstance(stored_enabled, list):
        enabled_set = {str(x).strip() for x in stored_enabled if str(x).strip()}
    else:
        # By default all Data Backend LLM models are enabled for DSH selection.
        enabled_set = set(available_ids)

    default_model = str(prefs.get("default_model") or "").strip()
    if default_model not in enabled_set or default_model not in available_ids:
        enabled_in_order = [m_id for m_id in available_ids if m_id in enabled_set]
        default_model = enabled_in_order[0] if enabled_in_order else (available_ids[0] if available_ids else "deepseek-flash")

    enriched_models = []
    for item in models:
        m_id = item["id"]
        enriched_models.append(
            {
                **item,
                "enabled": m_id in enabled_set,
                "is_default": m_id == default_model,
            }
        )

    return {
        "ok": True,
        "provider_id": PROVIDER_ID,
        "provider_name": PROVIDER_NAME,
        "provider_enabled": provider_enabled,
        "default_model": default_model,
        "enabled_models": [m["id"] for m in enriched_models if m["enabled"]],
        "models": enriched_models,
        **meta,
    }


def save_dsh_llm_settings(payload: dict[str, Any]) -> dict[str, Any]:
    """Persist user's DSH LLM provider toggle, enabled model subset, and default model."""
    if not isinstance(payload, dict):
        raise ValueError("配置请求体必须是 JSON 对象")

    with _SETTINGS_LOCK:
        current = _load_persisted_prefs()
        models, _ = discover_backend_llm_models(refresh=False)
        available_ids = [m["id"] for m in models]

        if "provider_enabled" in payload:
            if not isinstance(payload["provider_enabled"], bool):
                raise ValueError("provider_enabled 必须是布尔值")
            provider_enabled = payload["provider_enabled"]
        else:
            provider_enabled = bool(current.get("provider_enabled", True))

        if "enabled_models" in payload:
            raw_list = payload["enabled_models"]
            if not isinstance(raw_list, list):
                raise ValueError("enabled_models 必须是模型 ID 数组")
            cleaned: list[str] = []
            seen: set[str] = set()
            for entry in raw_list:
                m_id = str(entry or "").strip()
                if m_id and m_id not in seen:
                    seen.add(m_id)
                    cleaned.append(m_id)
            enabled_models = cleaned
        else:
            prev_list = current.get("enabled_models")
            enabled_models = (
                [str(x).strip() for x in prev_list if str(x).strip()]
                if isinstance(prev_list, list)
                else list(available_ids)
            )

        requested_default = str(payload.get("default_model") or current.get("default_model") or "").strip()
        if requested_default and requested_default in enabled_models:
            default_model = requested_default
        elif enabled_models:
            default_model = enabled_models[0]
        elif available_ids:
            default_model = available_ids[0]
        else:
            default_model = "deepseek-flash"

        updated = {
            "provider_enabled": provider_enabled,
            "enabled_models": enabled_models,
            "default_model": default_model,
            "updated_at": int(time.time()),
        }
        _write_persisted_prefs(updated)

    return get_dsh_llm_settings(refresh=False)


def _normalize_gateway_messages(raw_messages: Any) -> list[dict[str, str]]:
    if not isinstance(raw_messages, list) or not raw_messages:
        raise ValueError("messages 必须是非空数组")
    normalized: list[dict[str, str]] = []
    for item in raw_messages:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "user").strip().lower()
        if role not in ALLOWED_ROLES:
            role = "user"
        content = item.get("content")
        if isinstance(content, list):
            parts: list[str] = []
            for part in content:
                if isinstance(part, dict) and part.get("text"):
                    parts.append(str(part["text"]))
                elif isinstance(part, str):
                    parts.append(part)
            text = "\n".join(parts)
        else:
            text = "" if content is None else str(content)
        if not text.strip() and role != "assistant":
            continue
        normalized.append({"role": role, "content": text})
    if not normalized:
        raise ValueError("messages 中没有有效文本消息")
    return normalized


def invoke_dsh_llm(payload: dict[str, Any]) -> dict[str, Any]:
    """Forward a DSH LlmAdapter chat/reasoning request to Data Backend `/v1/models/invoke`."""
    if not isinstance(payload, dict):
        raise ValueError("请求体必须是 JSON 对象")

    model = str(payload.get("model") or "").strip()
    if not model:
        raise ValueError("model 不能为空")

    messages = _normalize_gateway_messages(payload.get("messages"))
    reasoning_effort = payload.get("reasoning_effort")
    if isinstance(reasoning_effort, str):
        reasoning_effort = reasoning_effort.strip() or None
    else:
        reasoning_effort = None

    raw_max_tokens = payload.get("max_output_tokens") or payload.get("max_tokens")
    max_output_tokens: int | None = None
    if raw_max_tokens is not None:
        try:
            parsed = int(raw_max_tokens)
            if parsed > 0:
                max_output_tokens = parsed
        except (TypeError, ValueError):
            max_output_tokens = None

    t0 = time.monotonic()
    # For small auxiliary caps (e.g. session-title generation <= 4096 tokens), pass the exact cap directly.
    if max_output_tokens is not None and max_output_tokens <= 4096:
        body: dict[str, Any] = {
            "task": "chat",
            "task_kind": "llm",
            "model": model,
            "messages": messages,
            "max_output_tokens": max_output_tokens,
        }
        if reasoning_effort:
            if reasoning_effort.lower() in ("off", "disabled", "none") and model == "deepseek-flash":
                body["thinking"] = {"type": "disabled"}
            else:
                body["reasoning_effort"] = (
                    "high"
                    if model in ("gemini-4-argon", "gemini-4-carbon") and reasoning_effort.lower() in ("xhigh", "max")
                    else reasoning_effort
                )
        result = data_backend.request("/v1/models/invoke", body=body, timeout=120)
    else:
        result = data_backend.invoke(
            "chat",
            messages,
            task_kind="llm",
            model=model,
            max_output_tokens=max_output_tokens,
            reasoning_effort=reasoning_effort,
        )

    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 1)
    if not isinstance(result, dict):
        raise data_backend.BackendError("数据后端返回了无效的模型响应格式", "INVALID_BACKEND_RESPONSE")

    content = result.get("content")
    if content is None:
        content = result.get("output") or result.get("text") or ""
    usage_raw = result.get("usage") if isinstance(result.get("usage"), dict) else {}

    prompt_tokens = int(usage_raw.get("prompt_tokens") or usage_raw.get("input_tokens") or 0)
    completion_tokens = int(usage_raw.get("completion_tokens") or usage_raw.get("output_tokens") or 0)
    total_tokens = int(usage_raw.get("total_tokens") or (prompt_tokens + completion_tokens))
    reasoning_tokens = usage_raw.get("reasoning_tokens")

    usage: dict[str, int] = {
        "prompt_tokens": max(0, prompt_tokens),
        "completion_tokens": max(0, completion_tokens),
        "total_tokens": max(0, total_tokens),
    }
    if isinstance(reasoning_tokens, (int, float)) and int(reasoning_tokens) > 0:
        usage["reasoning_tokens"] = int(reasoning_tokens)

    return {
        "ok": True,
        "provider": PROVIDER_ID,
        "model": str(result.get("requested_model") or result.get("model") or model),
        "resolved_model": str(result.get("model") or model),
        "content": str(content),
        "reasoning": str(result.get("reasoning_content") or result.get("reasoning") or ""),
        "usage": usage,
        "elapsed_ms": elapsed_ms,
    }


def test_dsh_llm_model(model: str) -> dict[str, Any]:
    """Run a lightweight connectivity check against Data Backend `/v1/models/invoke` for `model`."""
    clean_model = str(model or "").strip() or "deepseek-flash"
    res = invoke_dsh_llm(
        {
            "model": clean_model,
            "messages": [{"role": "user", "content": "Reply with the single word OK."}],
            "max_output_tokens": 64,
            "reasoning_effort": "low",
        }
    )
    preview = str(res.get("content") or "").strip().replace("\n", " ")[:120]
    return {
        "ok": True,
        "model": clean_model,
        "resolved_model": res.get("resolved_model") or clean_model,
        "preview": preview or "OK",
        "elapsed_ms": res.get("elapsed_ms", 0.0),
        "usage": res.get("usage", {}),
    }
