"""Remote Backtest Sandbox Client (`/v1/backtest/sandbox/*`).

Packages local/official Skill definitions, verified Python operators, factor expressions,
and backtest configuration parameters and dispatches execution to the Data Backend's
isolated sandbox pool over the EasyTier P2P gateway.
"""
from __future__ import annotations

import json
import os
from typing import Any
from urllib.parse import urlsplit
import requests

from . import data_backend_client
from .easytier_client import LOCAL_TO_REMOTE_PORT_MAP

SANDBOX_UNAVAILABLE_MSG = "数据后端回测沙箱暂不可用，请检查网络连接后重试"


class RemoteSandboxUnavailableError(ValueError):
    """Raised when the Data Backend sandbox is unreachable or returns HTTP 503/504."""


class RemoteSandboxAuthError(ValueError):
    """Raised when the Data Backend rejects authentication or membership status (HTTP 401/402/403)."""


class RemoteSandboxSecurityError(ValueError):
    """Raised when the Data Backend sandbox rejects code/strategy due to lookahead bias or security policy."""

    def __init__(
        self,
        message: str,
        *,
        error_code: str = "SANDBOX_SECURITY_REJECTED",
        details: dict[str, Any] | None = None,
        execution_audit: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = str(error_code or "SANDBOX_SECURITY_REJECTED")
        self.details = dict(details) if isinstance(details, dict) else {}
        self.execution_audit = dict(execution_audit) if isinstance(execution_audit, dict) else {}


_SECURITY_ERROR_CODES = frozenset({
    "LOOKAHEAD_BIAS_DETECTED",
    "SANDBOX_SECURITY_VIOLATION",
    "UNSAFE_SKILL_CODE",
    "AST_VALIDATION_FAILED",
    "CAUSAL_PREFIX_VIOLATION",
})


def _load_sandbox_settings() -> dict[str, Any]:
    env_url = os.environ.get("ROOFTOP_DATA_BACKEND_URL", "").strip()
    try:
        settings = data_backend_client.config()
    except data_backend_client.BackendError:
        settings = {}
    if not settings and env_url:
        settings = {
            "base_url": env_url,
            "api_key": os.environ.get("ROOFTOP_DATA_BACKEND_API_KEY", "").strip(),
            "enabled": True,
        }
    return settings if isinstance(settings, dict) else {}


def has_remote_sandbox() -> bool:
    """Return True when `data_backend_client` has a configured `base_url` and remote sandbox is not disabled."""
    if os.environ.get("ROOFTOP_DISABLE_REMOTE_SANDBOX") == "1":
        return False
    settings = _load_sandbox_settings()
    if not settings or settings.get("enabled") is False:
        return False
    return bool(str(settings.get("base_url") or "").strip())


def _extract_error_code(err_json: Any) -> str:
    if not isinstance(err_json, dict):
        return ""
    for key in ("error", "code", "reason"):
        val = err_json.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _extract_error_message(err_json: Any) -> str:
    if not isinstance(err_json, dict):
        return ""
    msg = err_json.get("message")
    err = err_json.get("error")
    code = _extract_error_code(err_json)
    msg_s = msg.strip() if isinstance(msg, str) and msg.strip() else ""
    err_s = err.strip() if isinstance(err, str) and err.strip() else ""
    if msg_s:
        if code and code in _SECURITY_ERROR_CODES and code not in msg_s:
            return f"{code}: {msg_s}"
        return msg_s
    if err_s:
        return err_s
    return code


def _maybe_raise_security_error(err_json: Any) -> None:
    if not isinstance(err_json, dict):
        return
    code = _extract_error_code(err_json)
    raw_msg = str(err_json.get("message") or err_json.get("error") or "").strip()
    is_lookahead = (
        code == "LOOKAHEAD_BIAS_DETECTED"
        or "LOOKAHEAD_BIAS_DETECTED" in code.upper()
        or "LOOKAHEAD_BIAS_DETECTED" in raw_msg.upper()
    )
    if not is_lookahead and code not in _SECURITY_ERROR_CODES:
        return
    eff_code = "LOOKAHEAD_BIAS_DETECTED" if is_lookahead else code
    if not raw_msg or raw_msg == eff_code:
        if eff_code == "LOOKAHEAD_BIAS_DETECTED":
            base_msg = "回测沙箱已拦截存在未来函数/前视偏差的策略代码，禁止产出失真收益"
        else:
            base_msg = "回测沙箱安全门控已拒绝不合规的策略或因子代码"
        final_msg = f"{eff_code}: {base_msg}"
    elif eff_code not in raw_msg:
        final_msg = f"{eff_code}: {raw_msg}"
    else:
        final_msg = raw_msg
    max_diff = err_json.get("max_prefix_diff")
    if isinstance(max_diff, (int, float)) and "max_prefix_diff" not in final_msg:
        final_msg = f"{final_msg} (max_prefix_diff={float(max_diff):.2e})"
    exec_audit = err_json.get("execution_audit") if isinstance(err_json.get("execution_audit"), dict) else None
    raise RemoteSandboxSecurityError(
        final_msg,
        error_code=eff_code,
        details=err_json,
        execution_audit=exec_audit,
    )


def _post_sandbox_json(path: str, body: dict[str, Any], *, timeout: float = 120.0) -> dict[str, Any]:
    if os.environ.get("ROOFTOP_DISABLE_REMOTE_SANDBOX") == "1":
        raise RemoteSandboxUnavailableError(SANDBOX_UNAVAILABLE_MSG)

    settings = _load_sandbox_settings()
    base_url = str(settings.get("base_url") or "").strip()
    if not settings or settings.get("enabled") is False or not base_url:
        raise RemoteSandboxUnavailableError(SANDBOX_UNAVAILABLE_MSG)

    can_failover_port = data_backend_client._is_standard_easytier_loopback_url(base_url)
    if can_failover_port:
        init_lp = int(urlsplit(base_url).port or 19770)
        cur_pair: tuple[int, int] | None = (init_lp, LOCAL_TO_REMOTE_PORT_MAP.get(init_lp, 18770))
        active_settings = data_backend_client._apply_port_pair_to_settings(settings, cur_pair)
    else:
        cur_pair = None
        active_settings = dict(settings)

    if not os.environ.get("ROOFTOP_DATA_BACKEND_URL", "").strip() and os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1":
        try:
            data_backend_client._ensure_easytier_if_configured(active_settings)
        except data_backend_client.BackendError as exc:
            data_backend_client._record_transport_outcome(False, active_settings)
            raise RemoteSandboxUnavailableError(str(exc) or SANDBOX_UNAVAILABLE_MSG) from None

    connect_timeout = min(8.0, max(1.5, float(timeout)))
    read_timeout = max(5.0, float(timeout))
    did_port_failover = False
    max_attempts = 2 if can_failover_port else 1

    for _attempt in range(max_attempts):
        try:
            session = data_backend_client._session(active_settings)
            headers = data_backend_client._headers(active_settings)
            url = str(active_settings["base_url"]).rstrip("/") + path
            with session.request(
                "POST",
                url,
                json=body,
                headers=headers,
                timeout=(connect_timeout, read_timeout),
                allow_redirects=False,
            ) as response:
                status = int(response.status_code)
                try:
                    resp_json = response.json()
                except (ValueError, AttributeError):
                    resp_json = None

                err_code = str(resp_json.get("error") or "").strip() if isinstance(resp_json, dict) else ""
                if (
                    (status == 503 and err_code == "PORT_CAPACITY_FULL")
                    or (status == 421 and err_code == "GATEWAY_PORT_PLATFORM_MISMATCH")
                ):
                    if can_failover_port and not did_port_failover and cur_pair is not None:
                        did_port_failover = True
                        cur_pair = data_backend_client.failover_active_port_pair(
                            cur_pair,
                            resp_json if isinstance(resp_json, dict) else None,
                        )
                        active_settings = data_backend_client._apply_port_pair_to_settings(settings, cur_pair)
                        continue
                    if err_code == "PORT_CAPACITY_FULL":
                        raise RemoteSandboxUnavailableError(data_backend_client.PORT_CAPACITY_FULL_MESSAGE)

                if status == 200:
                    if not isinstance(resp_json, dict):
                        raise ValueError("数据后端回测沙箱返回格式异常")
                    data_backend_client.clear_access_block()
                    data_backend_client._record_transport_outcome(True, active_settings)
                    return resp_json

                msg = _extract_error_message(resp_json)

                if status in (400, 422):
                    _maybe_raise_security_error(resp_json)
                    raise ValueError(msg or f"回测参数校验失败 (HTTP {status})")

                if status in (401, 402, 403):
                    err_reason = str(resp_json.get("reason") or err_code or "").strip() if isinstance(resp_json, dict) else ""
                    if err_reason == "TRIAL_EXPIRED_ACCOUNT_DELETED" or err_code == "TRIAL_EXPIRED_ACCOUNT_DELETED":
                        block_msg = msg or "2周免费体验期已结束，请重新注册账号并开通正式会员（¥20/月）以继续使用服务。"
                        data_backend_client._record_access_block(
                            status_code=status,
                            code="TRIAL_EXPIRED_ACCOUNT_DELETED",
                            reason="TRIAL_EXPIRED_ACCOUNT_DELETED",
                            message=block_msg,
                            api_key=str(active_settings.get("api_key") or ""),
                            cooldown_seconds=30.0,
                        )
                        try:
                            from . import user_registration
                            user_registration.handle_trial_expired_account_deleted(
                                resp_json if isinstance(resp_json, dict) else {}
                            )
                        except Exception:
                            pass
                        raise RemoteSandboxAuthError(block_msg)
                    if (
                        status == 402
                        or err_code in ("MEMBERSHIP_PAYMENT_REQUIRED", "MEMBERSHIP_EXPIRED", "PAYMENT_REQUIRED")
                        or err_reason in ("MEMBERSHIP_PAYMENT_REQUIRED", "MEMBERSHIP_EXPIRED", "MAC_BLACKLISTED_UNPAID")
                    ):
                        block_msg = msg or "当前账号需开通或续费正式会员（¥20/月）以使用回测沙箱服务。"
                        data_backend_client._record_access_block(
                            status_code=status,
                            code=err_code or "MEMBERSHIP_PAYMENT_REQUIRED",
                            reason=err_reason or err_code or "MEMBERSHIP_PAYMENT_REQUIRED",
                            message=block_msg,
                            api_key=str(active_settings.get("api_key") or ""),
                            cooldown_seconds=15.0,
                        )
                        raise RemoteSandboxAuthError(block_msg)
                    raise RemoteSandboxAuthError(msg or f"数据后端密钥无效或权限不足 (HTTP {status})")

                if status in (503, 504) or status >= 500:
                    raise RemoteSandboxUnavailableError(msg or SANDBOX_UNAVAILABLE_MSG)

                raise ValueError(msg or f"数据后端回测沙箱请求失败 (HTTP {status})")

        except (requests.RequestException, json.JSONDecodeError) as exc:
            if (
                can_failover_port
                and not did_port_failover
                and cur_pair is not None
                and isinstance(exc, (requests.ConnectionError, requests.Timeout))
            ):
                did_port_failover = True
                cur_pair = data_backend_client.failover_active_port_pair(cur_pair)
                active_settings = data_backend_client._apply_port_pair_to_settings(settings, cur_pair)
                continue
            if isinstance(exc, requests.RequestException):
                data_backend_client._record_transport_outcome(False, active_settings)
            raise RemoteSandboxUnavailableError(SANDBOX_UNAVAILABLE_MSG) from None

    raise RemoteSandboxUnavailableError(SANDBOX_UNAVAILABLE_MSG)


def run_remote_sandbox(
    sandbox_type: str,
    *,
    skill_id: str = "",
    program_code: str = "",
    skill_markdown: str = "",
    skill_item: dict[str, Any] | None = None,
    peer_strategies: list[Any] | None = None,
    custom_expression: str = "",
    weights: dict[str, Any] | None = None,
    parameters: dict[str, Any] | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    """Execute a backtest job inside the Data Backend sandbox pool (`POST /v1/backtest/sandbox/run`)."""
    body: dict[str, Any] = {
        "sandbox_type": str(sandbox_type or ""),
        "skill_id": str(skill_id or ""),
        "program_code": str(program_code or ""),
        "skill_markdown": str(skill_markdown or ""),
        "skill_item": skill_item,
        "peer_strategies": peer_strategies,
        "custom_expression": str(custom_expression or ""),
        "weights": weights,
        "parameters": parameters or {},
        "timeout_sec": min(170.0, max(10.0, float(timeout) - 5.0)),
    }
    res = _post_sandbox_json("/v1/backtest/sandbox/run", body, timeout=float(timeout))
    if isinstance(res, dict) and res.get("ok") is False:
        _maybe_raise_security_error(res)
    return res


def verify_remote_skill_code(
    skill_kind: str,
    code: str = "",
    *,
    mode: str = "verify",
    skill_id: str = "",
    skill_markdown: str = "",
    title: str = "",
    custom_instruction: str = "",
    timeout: float = 45.0,
) -> dict[str, Any]:
    """Verify Skill Python operator code via the Data Backend sandbox (`POST /v1/backtest/sandbox/verify-code`)."""
    body: dict[str, Any] = {
        "skill_kind": str(skill_kind or ""),
        "code": str(code or ""),
        "program_code": str(code or ""),
        "mode": str(mode or "verify"),
        "skill_id": str(skill_id or ""),
        "skill_markdown": str(skill_markdown or ""),
        "title": str(title or ""),
        "custom_instruction": str(custom_instruction or ""),
        "timeout_sec": min(170.0, max(5.0, float(timeout) - 3.0)),
    }
    return _post_sandbox_json("/v1/backtest/sandbox/verify-code", body, timeout=float(timeout))
