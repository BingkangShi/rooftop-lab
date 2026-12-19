"""Chronological out-of-sample workflow validation helper.

Never dispatches an unregistered ``sandbox_type="workflow_validation"`` to the Data Backend:
- If frozen local inputs ``(frames, calendar, warmup, members)`` and an executable ``executor``
  are supplied, executes chronological holdout / walk-forward segments directly.
- Otherwise validates parameters locally and delegates to registered Data Backend sandbox
  endpoints (``workflow_preflight`` when ``preflight_only=True``, or ``workflow_backtest``
  with ``config["validation"]`` enabled).
"""
from __future__ import annotations

import copy
from typing import Any, Callable


def _normalize_validation_config(config: dict[str, Any] | None) -> tuple[dict[str, Any], dict[str, Any]]:
    cfg = copy.deepcopy(dict(config or {}))
    raw_val = cfg.get("validation")
    if not isinstance(raw_val, dict):
        raw_val = {}
    mode = str(raw_val.get("mode") or "holdout").strip().lower()
    if mode not in ("holdout", "walk_forward"):
        if mode == "none":
            mode = "holdout"
        else:
            raise ValueError(f"无效的样本外检验模式: {mode!r}（仅支持 holdout 或 walk_forward）")
    train_fraction = float(raw_val.get("train_fraction", 0.7))
    if not (0.4 <= train_fraction <= 0.8):
        raise ValueError("train_fraction 必须在 0.4–0.8 之间")
    folds = 1 if mode == "holdout" else int(raw_val.get("folds", 3))
    if mode == "walk_forward" and not (2 <= folds <= 5):
        raise ValueError("walk_forward 滚动折数 folds 必须在 2–5 之间")
    val_cfg = {
        "mode": mode,
        "train_fraction": train_fraction,
        "folds": int(raw_val.get("folds", 3)) if mode == "holdout" else folds,
    }
    cfg["validation"] = val_cfg
    return cfg, val_cfg


def build_validation_schedule(
    config: dict[str, Any],
    calendar: list[str],
    warmup: int,
) -> list[dict[str, Any]]:
    """Compute strictly chronological train/test splits without peeking at test bars."""
    _cfg, val_cfg = _normalize_validation_config(config)
    n = len(calendar) - int(warmup)
    train = int(n * float(val_cfg["train_fraction"]))
    if train < 20 or n - train < 10:
        raise ValueError("样本外检验至少需要20个训练交易日和10个检验交易日")
    folds = 1 if val_cfg["mode"] == "holdout" else int(val_cfg["folds"])
    if (n - train) // folds < 5:
        raise ValueError("每个滚动检验段至少5个交易日，请延长区间")
    schedule: list[dict[str, Any]] = []
    for k in range(folds):
        start = int(warmup) + train + (n - train) * k // folds
        end = int(warmup) + train + (n - train) * (k + 1) // folds
        schedule.append(
            {
                "fold": k + 1,
                "train_start_idx": int(warmup),
                "train_end_idx": start,
                "test_start_idx": start,
                "test_end_idx": end,
                "training_start": calendar[int(warmup)],
                "training_end": calendar[start - 1],
                "test_start": calendar[start],
                "test_end": calendar[end - 1],
            }
        )
    return schedule


def evaluate(
    config: dict[str, Any] | None,
    frames: dict[str, Any] | None = None,
    calendar: list[str] | None = None,
    warmup: int | None = None,
    members: dict[str, Any] | None = None,
    *,
    executor: Callable[..., dict[str, Any]] | None = None,
    preflight_only: bool = False,
) -> dict[str, Any]:
    """Run chronological out-of-sample validation locally (when executor+inputs exist) or via registered backend sandbox."""
    cfg, val_cfg = _normalize_validation_config(config)

    if frames is not None and calendar is not None and warmup is not None:
        schedule = build_validation_schedule(cfg, calendar, int(warmup))
        exec_fn = executor
        if exec_fn is None:
            from . import backtest_workflow

            exec_fn = getattr(backtest_workflow, "execute", None)
        if callable(exec_fn):
            def _run_segment(start_i: int, end_i: int) -> dict[str, Any]:
                begin = max(0, start_i - int(warmup))
                subset = {}
                for sym, frame in frames.items():
                    part = frame.iloc[begin:end_i].copy().reset_index(drop=True)
                    part.attrs = copy.deepcopy(getattr(frame, "attrs", {}))
                    subset[sym] = part
                seg_params = copy.deepcopy(cfg)
                seg_params["validation"]["mode"] = "none"
                seg_params["start_date"] = calendar[start_i]
                seg_params["end_date"] = calendar[end_i - 1]
                return exec_fn(seg_params, subset, calendar[begin:end_i], start_i - begin, members)

            segments = []
            for seg in schedule:
                training = _run_segment(seg["train_start_idx"], seg["train_end_idx"])
                testing = _run_segment(seg["test_start_idx"], seg["test_end_idx"])
                segments.append(
                    {
                        "fold": seg["fold"],
                        "training_start": seg["training_start"],
                        "training_end": seg["training_end"],
                        "test_start": seg["test_start"],
                        "test_end": seg["test_end"],
                        "train_metrics": training["metrics"],
                        "test_metrics": testing["metrics"],
                        "equity_curve": testing["equity_curve"],
                        "drawdown_curve": testing["drawdown_curve"],
                        "trades": testing["trades"],
                        "orders": testing["orders"],
                        "pending_exits": testing["pending_exits"],
                    }
                )
            return {
                "mode": val_cfg["mode"],
                "parameters_selected_from_test": False,
                "automatic_optimization": False,
                "segments": segments,
                "note": "所有参数在运行前固定；按时间划分训练/后段检验，滚动模式扩大前段。每段重新配置虚拟本金、无承接仓位；历史仅用于预热。不是自动寻优，反复看后段再调参后不能称为盲测。",
            }

    from . import remote_backtest

    if preflight_only:
        return remote_backtest.run_remote_sandbox("workflow_preflight", parameters=cfg)

    if remote_backtest.has_remote_sandbox():
        res = remote_backtest.run_remote_sandbox("workflow_backtest", parameters=cfg)
        if isinstance(res, dict) and isinstance(res.get("validation"), dict):
            out = dict(res["validation"])
            if isinstance(res.get("execution_audit"), dict) and "execution_audit" not in out:
                out["execution_audit"] = res["execution_audit"]
            return out
        return res

    if calendar is not None and warmup is not None:
        schedule = build_validation_schedule(cfg, calendar, int(warmup))
        return {
            "ok": True,
            "status": "LOCAL_SCHEDULE_ONLY",
            "mode": val_cfg["mode"],
            "parameters_selected_from_test": False,
            "automatic_optimization": False,
            "segments": [
                {
                    "fold": s["fold"],
                    "training_start": s["training_start"],
                    "training_end": s["training_end"],
                    "test_start": s["test_start"],
                    "test_end": s["test_end"],
                }
                for s in schedule
            ],
            "note": "远程回测沙箱未连接，仅返回严格时间顺序样本外切分计划（未执行撮合仿真）。",
        }

    raise remote_backtest.RemoteSandboxUnavailableError(remote_backtest.SANDBOX_UNAVAILABLE_MSG)
