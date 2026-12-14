# -*- coding: utf-8 -*-
"""Same-origin connection configuration status & one-click JSON import helper."""
from __future__ import annotations

import json
from pathlib import Path
import threading
import uuid

from . import data_backend_client as dbc, easytier_client


def _is_placeholder(val: object) -> bool:
    if not isinstance(val, str):
        return True
    s = val.strip()
    return (not s) or s.startswith("YOUR_") or s.startswith("<")


def get_connection_status() -> dict:
    try:
        dbc.config()
    except Exception:
        pass
    cfg_path = dbc.API_CONFIG_PATH
    configured = False
    base_url = dbc.DEFAULT_BACKEND_URL
    et_enabled = False
    if cfg_path.is_file():
        try:
            raw = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict):
                base_url = str(raw.get("base_url") or base_url)
                key_ok = not _is_placeholder(raw.get("api_key"))
                et = raw.get("easytier")
                if isinstance(et, dict) and et.get("enabled"):
                    et_enabled = True
                    configured = key_ok and not _is_placeholder(et.get("network_name")) and not _is_placeholder(et.get("network_secret"))
                else:
                    configured = key_ok
        except Exception:
            configured = False
    return {
        "configured": configured,
        "base_url": base_url,
        "easytier_enabled": et_enabled,
        "config_path": str(cfg_path),
    }


def import_connection_config(payload: dict) -> dict:
    raw = payload.get("config") if isinstance(payload, dict) and isinstance(payload.get("config"), dict) else payload
    if not isinstance(raw, dict):
        raise ValueError("配置文件内容必须为 JSON 对象")
    base_url = str(raw.get("base_url") or "").strip()
    api_key = str(raw.get("api_key") or "").strip()
    if not base_url.startswith(("http://", "https://")):
        raise ValueError("base_url 必须以 http:// 或 https:// 开头")
    if _is_placeholder(api_key):
        raise ValueError("api_key 不能为空或占位符")

    api_path = dbc.API_CONFIG_PATH
    legacy_path = dbc.LEGACY_CLIENT_CONFIG_PATH
    api_path.parent.mkdir(parents=True, exist_ok=True)
    legacy_path.parent.mkdir(parents=True, exist_ok=True)

    tmp1 = api_path.with_name(f".{api_path.name}.{uuid.uuid4().hex}.tmp")
    tmp1.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp1.replace(api_path)

    client_sync = dict(raw)
    tmp2 = legacy_path.with_name(f".{legacy_path.name}.{uuid.uuid4().hex}.tmp")
    tmp2.write_text(json.dumps(client_sync, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp2.replace(legacy_path)

    dbc.CONFIG_PATH = api_path
    try:
        from . import maintenance_client
        maintenance_client.reset_state()
        maintenance_client.start_background_poller(5.0)
    except Exception:
        pass
    et_cfg = raw.get("easytier")
    if isinstance(et_cfg, dict) and et_cfg.get("enabled"):
        def _bg_start():
            try:
                easytier_client.stop_client_tunnel()
                easytier_client.ensure_client_tunnel(et_cfg, wait_seconds=6.0)
            except Exception:
                pass
        threading.Thread(target=_bg_start, name="easytier-reconfig", daemon=True).start()

    return {"ok": True, **get_connection_status()}
