"""Model routing using the unified application-side relay configuration (config/api_config.json).

The application accesses multiple models exclusively via the Data Backend relay
using a single unified LLM API Key stored in config/api_config.json.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_CONFIG = Path(os.environ.get('ARGUS_MODEL_CONFIG', str(Path(__file__).resolve().parents[1] / "config" / "api_config.json")))
ROLE_MODELS = {
    "test_llm": "deepseek-flash",
    "document_mllm": "qwen3.8-omni-flash",
    "research_codex": os.environ.get("ARGUS_CODEX_MODEL", "gpt-6.2-sol"),
}

LEGACY_MODEL_UPGRADE_MAP = {
    "gpt-6.1-sol": ("gpt-6.2-sol", "GPT-6.2 Sol"),
    "gpt-6-astra": ("gpt-6.2-astra", "GPT-6.2 Astra"),
}

CHAT_MODEL_SPECS = (
    ("deepseek-flash", "DeepSeek V4.1 Flash", "数据后端中转", "经由数据后端统一中转 · 累计上限 ¥30"),
)
CHAT_ALIASES = {"deepseek-flash", "deepseek-v4.1-flash", "deepseek-v4-flash"}


PLACEHOLDER_KEYS = {"", "YOUR_API_KEY_HERE"}


def _key(item: dict) -> str | None:
    value = item.get("llm_api_key") or item.get("api_key") or item.get("key")
    if (isinstance(value, str) and value.strip() and value.strip() not in PLACEHOLDER_KEYS
            and len(value) <= 4096 and "\r" not in value and "\n" not in value and not value.strip().startswith("<")):
        return value.strip()
    return None


@dataclass(frozen=True)
class ModelRoute:
    role: str
    model: str
    base_url: str
    api_style: str
    configured: bool


def _env_direct_items() -> list[dict]:
    cc_url = os.environ.get("CC_SWITCH_URL", "").strip()
    llm_url = os.environ.get("ROOFTOP_LLM_BASE_URL", "").strip()
    llm_key = os.environ.get("ROOFTOP_LLM_API_KEY", "").strip() or os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if cc_url:
        return [{
            "model": "deepseek-flash",
            "api_key": llm_key or "cc-switch-local",
            "llm_api_key": llm_key or "cc-switch-local",
            "base_url": cc_url.rstrip("/"),
            "relay_via_backend": False,
        }]
    if llm_key and llm_url:
        return [{
            "model": "deepseek-flash",
            "api_key": llm_key,
            "llm_api_key": llm_key,
            "base_url": llm_url.rstrip("/"),
            "relay_via_backend": False,
        }]
    if llm_key and not os.environ.get("ROOFTOP_DATA_BACKEND_API_KEY", "").strip():
        return [{
            "model": "deepseek-flash",
            "api_key": llm_key,
            "llm_api_key": llm_key,
            "base_url": "https://api.deepseek.com",
            "relay_via_backend": False,
        }]
    return []


def _items(path: Path = DEFAULT_CONFIG) -> list[dict]:
    use_default = (path == DEFAULT_CONFIG)
    if use_default:
        env_items = _env_direct_items()
        if env_items:
            return env_items
    if not path.exists():
        return []
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise ValueError("外部模型配置无法读取或 JSON 无效；未显示配置内容") from None
    if isinstance(value, dict):
        relay_key = _key(value) or ""
        relay_base = str(value.get("llm_base_url") or value.get("base_url") or "http://127.0.0.1:8770").rstrip("/")
        is_remote_relay = value.get("remote_models", True) is not False and not value.get("llm_base_url")
        if use_default and is_remote_relay and not relay_key:
            try:
                from . import data_backend_client as backend
                bcfg = backend.config()
                if bcfg.get("api_key"):
                    relay_key = bcfg["api_key"]
                if bcfg.get("base_url"):
                    relay_base = str(bcfg["base_url"]).rstrip("/")
            except Exception:
                pass
        parsed_base = urlsplit(relay_base)
        if not relay_key and not is_remote_relay and parsed_base.hostname in ("127.0.0.1", "localhost", "::1"):
            relay_key = "cc-switch-local"
        models_list = value.get("models")
        if isinstance(models_list, list) and models_list:
            synthesized = []
            seen_models: set[str] = set()
            for entry in models_list:
                if not isinstance(entry, dict):
                    continue
                raw_model_id = str(entry.get("model") or entry.get("id") or "").strip()
                if not raw_model_id:
                    continue
                entry_copy = dict(entry)
                if raw_model_id in LEGACY_MODEL_UPGRADE_MAP:
                    upgraded_id, upgraded_label = LEGACY_MODEL_UPGRADE_MAP[raw_model_id]
                    model_id = upgraded_id
                    if "id" in entry_copy:
                        entry_copy["id"] = upgraded_id
                    if entry_copy.get("label") in (None, "", "GPT-6.1 Sol", "GPT-6 Astra"):
                        entry_copy["label"] = upgraded_label
                    if raw_model_id == "gpt-6-astra" and entry_copy.get("category") == "vlm":
                        entry_copy["category"] = "llm"
                else:
                    model_id = raw_model_id
                if model_id in seen_models:
                    continue
                seen_models.add(model_id)
                entry_base = str(entry_copy.get("base_url") or relay_base)
                entry_key = _key(entry_copy) or relay_key
                is_entry_relay = bool(entry_copy.get("relay_via_backend", is_remote_relay))
                if not entry_key and not is_entry_relay and urlsplit(entry_base).hostname in ("127.0.0.1", "localhost", "::1"):
                    entry_key = "cc-switch-local"
                synthesized.append({
                    **entry_copy,
                    "model": model_id,
                    "api_key": entry_key,
                    "llm_api_key": entry_key,
                    "base_url": entry_base,
                    "relay_via_backend": is_entry_relay,
                })
            if any(item.get("relay_via_backend") for item in synthesized):
                for gem_id, gem_label in (("gemini-4-argon", "Gemini 4 Argon"), ("gemini-4-carbon", "Gemini 4 Carbon")):
                    if gem_id not in seen_models:
                        seen_models.add(gem_id)
                        synthesized.append({
                            "id": gem_id,
                            "model": gem_id,
                            "label": gem_label,
                            "category": "llm",
                            "api_style": "responses",
                            "api_key": relay_key,
                            "llm_api_key": relay_key,
                            "base_url": relay_base,
                            "relay_via_backend": True,
                        })
            return synthesized
        if relay_key:
            return [
                {"model": m, "api_key": relay_key, "llm_api_key": relay_key, "base_url": relay_base, "relay_via_backend": is_remote_relay}
                for m in (
                    "deepseek-flash",
                    "gpt-6.2-sol",
                    "gpt-6.2-astra",
                    "gemini-4-argon",
                    "gemini-4-carbon",
                    "qwen3-asr-flash-filetrans",
                    "qwen3.8-omni-flash",
                )
            ]
        return []
    if isinstance(value, list):
        output = []
        for item in value:
            if not isinstance(item, dict):
                continue
            row = dict(item)
            if not _key(row):
                host = urlsplit(str(row.get("base_url") or "")).hostname
                if host in ("127.0.0.1", "localhost", "::1") and urlsplit(str(row.get("base_url") or "")).port == 15721:
                    row["api_key"] = "cc-switch-local"
            output.append(row)
        return output
    return []


def route_status(path: Path = DEFAULT_CONFIG) -> list[dict]:
    items = {item.get("model"): item for item in _items(path)}
    routes = []
    for role, model in ROLE_MODELS.items():
        item = items.get(model, {}) if model else {}
        if role == "test_llm":
            try:
                item = require_chat_model(model, path)
            except ValueError:
                item = {}
        routes.append(ModelRoute(
            role=role,
            model=model or "需要设置 ARGUS_CODEX_MODEL",
            base_url=item.get("base_url", "https://api.openai.com/v1" if role == "research_codex" else ""),
            api_style="responses" if role == "research_codex" else "openai_compatible_chat",
            configured=bool(model and item and (item.get("api_key") or item.get("key"))),
        ).__dict__)
    return routes


def credential_for(model: str, path: Path = DEFAULT_CONFIG) -> dict:
    """Return a credential only to an in-process caller; never serialize it."""
    for item in _items(path):
        if item.get("model") == model:
            return dict(item)
    raise KeyError(f"model route not found: {model}")


def chat_model_options(path: Path = DEFAULT_CONFIG) -> list[dict]:
    try:
        require_chat_model("deepseek-flash", path)
        configured, reason = True, ""
    except ValueError as exc:
        configured, reason = False, str(exc)
    return [
        {"id": model, "label": label, "provider": provider, "description": description,
         "configured": configured, "available": configured, "unavailable_reason": reason,
         "api_model": "deepseek-flash", "default": True}
        for model, label, provider, description in CHAT_MODEL_SPECS
    ]


def require_chat_model(model: str, path: Path = DEFAULT_CONFIG) -> dict:
    if model not in CHAT_ALIASES:
        raise ValueError("本轮 Agent Chat 仅允许 DeepSeek V4.1 Flash，不会回退到其他模型")
    items = _items(path)
    # Reuse a credential, not the old route: the transmitted model is always the
    # officially verified V4.1 API ID. Never edit the user's private JSON.
    for alias in ("deepseek-flash", "deepseek-v4.1-flash", "deepseek-v4-flash", "deepseek-chat"):
        for item in items:
            key = _key(item)
            if item.get("model") != alias or not key:
                continue
            try:
                url = urlsplit(str(item.get("base_url") or "https://api.deepseek.com"))
                is_relay = bool(item.get("relay_via_backend")) or (
                    url.scheme in ("http", "https") and url.hostname in ("127.0.0.1", "localhost", "::1")
                )
                official = (url.scheme == "https" and url.hostname == "api.deepseek.com"
                            and url.port in (None, 443) and not url.username and not url.password
                            and not url.query and not url.fragment and url.path.rstrip("/") in ("", "/v1"))
            except ValueError:
                is_relay = False
                official = False
            if is_relay or official:
                return {"api_key": key, "model": "deepseek-flash", "api_model": "deepseek-flash",
                        "base_url": str(item.get("base_url") or "http://127.0.0.1:8770"),
                        "relay_via_backend": is_relay, "credential_alias": alias}
    raise ValueError("缺少有效模型密钥；请检查应用端 config/api_config.json 或数据后端中转配置")
