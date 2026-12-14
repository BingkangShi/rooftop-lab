#!/usr/bin/env python3
"""L2 CLI Operator for Infra Skill `rooftop-data-skill-tester`.

Executes statistical significance (`t-stat`, `p-value`), event calibration (`F1-Score`,
2x2 confusion matrix, `ROC-AUC`, `Brier Score`), AST & zero-lookahead causality
(`max_prefix_diff == 0.0`), and dirty-data/NaN/5-sigma robustness tests on any
`data_analysis_skill` (`analyze_market_series`).
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional
import urllib.error
import urllib.request


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8")
            except Exception:
                pass


def _locate_harness_root() -> Optional[Path]:
    candidates: List[Path] = []
    env_root = os.environ.get("ROOFTOP_HARNESS_ROOT", "").strip()
    if env_root:
        candidates.append(Path(env_root))

    here = Path(__file__).resolve()
    for anc in here.parents:
        candidates.append(anc)

    candidates.extend([
        Path(r"K:\rooftop-investment-harness"),
        Path.cwd(),
    ])
    for cand in candidates:
        try:
            if (cand / "app" / "skill_backtest.py").is_file():
                return cand.resolve()
        except OSError:
            continue
    return None


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    timeout: float = 15.0,
) -> Optional[Dict[str, Any]]:
    headers = {"Accept": "application/json"}
    body: Optional[bytes] = None
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
        headers["Origin"] = "http://127.0.0.1:18765"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None
    return None


def _fetch_catalogue(sidecar_url: str) -> Dict[str, Any]:
    remote = _http_json(f"{sidecar_url}/api/data-analysis-skill-backtest/catalogue", method="GET", timeout=3.5)
    if isinstance(remote, dict) and isinstance(remote.get("skills"), list) and remote["skills"]:
        return remote

    harness_root = _locate_harness_root()
    if harness_root is not None:
        if str(harness_root) not in sys.path:
            sys.path.insert(0, str(harness_root))
        from app import skill_backtest as h_sb

        return h_sb.data_analysis_skill_catalogue()

    backend_root = Path(r"K:\rooftop-data-backend")
    if (backend_root / "rooftop_data" / "backtest_engine" / "skill_backtest.py").is_file():
        if str(backend_root) not in sys.path:
            sys.path.insert(0, str(backend_root))
        from rooftop_data.backtest_engine import skill_backtest as b_sb

        return b_sb.data_analysis_skill_catalogue()

    raise RuntimeError("Unable to locate RoofTop Lab harness or sidecar at 127.0.0.1:18765.")


def _execute_test_payload(sidecar_url: str, req_payload: Dict[str, Any]) -> Dict[str, Any]:
    remote = _http_json(
        f"{sidecar_url}/api/data-analysis-skill-backtest/run",
        method="POST",
        payload=req_payload,
        timeout=30.0,
    )
    if isinstance(remote, dict) and remote.get("ok") and isinstance(remote.get("code_robustness"), dict):
        remote["_execution_channel"] = "sidecar_http_18765"
        return remote

    harness_root = _locate_harness_root()
    if harness_root is not None:
        if str(harness_root) not in sys.path:
            sys.path.insert(0, str(harness_root))
        try:
            from app import skill_backtest as h_sb

            res = h_sb.run_data_analysis_skill_backtest(req_payload)
            if isinstance(res, dict):
                res = dict(res)
                res["_execution_channel"] = "app.skill_backtest"
                return res
        except Exception:
            pass

    backend_root = Path(r"K:\rooftop-data-backend")
    if (backend_root / "rooftop_data" / "backtest_engine" / "skill_backtest.py").is_file():
        if str(backend_root) not in sys.path:
            sys.path.insert(0, str(backend_root))
        from rooftop_data.backtest_engine import skill_backtest as b_sb

        res = b_sb.run_data_analysis_skill_backtest(req_payload)
        res = dict(res)
        res["_execution_channel"] = "rooftop_data.backtest_engine"
        return res

    raise RuntimeError("Data analysis skill test execution failed across sidecar and local engines.")


def _parse_symbols(raw_values: Optional[List[str]]) -> List[str]:
    if not raw_values:
        return []
    out: List[str] = []
    seen: set[str] = set()
    for chunk in raw_values:
        for tok in str(chunk or "").replace(";", ",").split(","):
            s = tok.strip()
            if s and s not in seen:
                seen.add(s)
                out.append(s)
    return out


def _build_gate_summary(res: Dict[str, Any], alpha: float) -> Dict[str, Any]:
    sig = res.get("significance_stats") if isinstance(res.get("significance_stats"), dict) else {}
    det = res.get("detection_validation") if isinstance(res.get("detection_validation"), dict) else {}
    rob = res.get("code_robustness") if isinstance(res.get("code_robustness"), dict) else {}
    ver = res.get("code_verification") if isinstance(res.get("code_verification"), dict) else {}

    sym_bars = sig.get("symbol_bars") if isinstance(sig.get("symbol_bars"), list) else []
    p_list = [float(b["p_value"]) for b in sym_bars if isinstance(b, dict) and b.get("p_value") is not None]
    median_p = float(sig.get("median_p_value", 1.0) or 1.0)
    min_p = min(p_list) if p_list else median_p
    neg_log10_min_p = round(-math.log10(max(min_p, 1e-99)), 3)
    neg_log10_median_p = round(-math.log10(max(median_p, 1e-99)), 3)

    max_prefix_diff = float(rob.get("max_prefix_diff", ver.get("max_prefix_diff", 0.0)) or 0.0)
    lookahead_free = bool(rob.get("lookahead_free", True)) and max_prefix_diff <= 1e-9
    ast_safe = bool(ver.get("ast_safe", True))
    robustness_ok = bool(rob.get("all_assertions_passed", True))
    sig_passed = bool(min_p <= alpha or median_p <= alpha)

    return {
        "infra_skill": "rooftop-data-skill-tester",
        "skill_id": res.get("skill_id", ""),
        "title": res.get("title", ""),
        "execution_channel": res.get("_execution_channel", "local"),
        "alpha": alpha,
        "gates": {
            "ast_and_causality_passed": bool(ast_safe and lookahead_free),
            "dirty_data_robustness_passed": robustness_ok,
            "statistical_significance_passed": sig_passed,
            "overall_passed": bool(ast_safe and lookahead_free and robustness_ok),
        },
        "causality": {
            "ast_safe": ast_safe,
            "lookahead_free": lookahead_free,
            "max_prefix_diff": max_prefix_diff,
        },
        "statistical_significance": {
            "mean_abs_t_stat": sig.get("mean_abs_t_stat", 0.0),
            "min_p_value": min_p,
            "median_p_value": median_p,
            "neg_log10_min_p": neg_log10_min_p,
            "neg_log10_median_p": neg_log10_median_p,
            "sig_p05_ratio_pct": sig.get("sig_p05_ratio_pct", 0.0),
            "sig_p01_ratio_pct": sig.get("sig_p01_ratio_pct", 0.0),
            "mutual_info_bits": sig.get("mutual_info_bits", 0.0),
        },
        "event_calibration": {
            "f1_score": det.get("f1_score", 0.0),
            "precision_pct": det.get("precision_pct", 0.0),
            "recall_pct": det.get("recall_pct", 0.0),
            "roc_auc": det.get("roc_auc", 0.5),
            "brier_score": det.get("brier_score", 0.25),
            "confusion_matrix": {
                "tp": det.get("tp", 0),
                "fp": det.get("fp", 0),
                "fn": det.get("fn", 0),
                "tn": det.get("tn", 0),
            },
        },
        "dirty_data_robustness": {
            "all_assertions_passed": robustness_ok,
            "zero_exception_rate_pct": rob.get("zero_exception_rate_pct", 100.0),
            "nan_retention_pct": rob.get("nan_retention_pct", 100.0),
            "outlier_retention_pct": rob.get("outlier_retention_pct", 100.0),
            "jitter_retention_pct": rob.get("jitter_retention_pct", 100.0),
            "unit_assertions": rob.get("unit_assertions", []),
        },
        "parameters": res.get("parameters", {}),
        "per_symbol_significance": sym_bars,
    }


def main(argv: Optional[List[str]] = None) -> int:
    _configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="data_skill_tester_cli.py",
        description="RoofTop Lab Infra Skill: statistical significance, causality & dirty-data robustness tester for data_analysis_skill.",
    )
    parser.add_argument("--list", action="store_true", help="List all registered data_analysis_skill items.")
    parser.add_argument("--skill-id", default="", help="Target data_analysis_skill ID (e.g. da-ma60-pinbar-vs-breakdown).")
    parser.add_argument("--symbols", nargs="*", default=None, help="Comma-separated or space-separated symbol list (e.g. 600519,517520,688981).")
    parser.add_argument("--start-date", default="2025-01-02", help="Evaluation start date (YYYY-MM-DD).")
    parser.add_argument("--end-date", default="", help="Evaluation end date (YYYY-MM-DD, defaults to latest CN trading day).")
    parser.add_argument("--window", type=int, default=20, help="Rolling window length passed to analyze_market_series (default: 20).")
    parser.add_argument("--horizon", type=int, default=10, help="Forward event verification horizon in trading days (default: 10).")
    parser.add_argument("--dirty-noise-pct", type=float, default=5.0, help="NaN & dirty-data stress injection percentage (default: 5.0).")
    parser.add_argument("--alpha", type=float, default=0.05, help="Two-sided p-value significance threshold (default: 0.05).")
    parser.add_argument("--sidecar-url", default=os.environ.get("ROOFTOP_SIDECAR_URL", "http://127.0.0.1:18765"), help="Local harness sidecar base URL.")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    args = parser.parse_args(argv)

    sidecar_url = str(args.sidecar_url or "http://127.0.0.1:18765").rstrip("/")

    if args.list:
        cat = _fetch_catalogue(sidecar_url)
        skills = cat.get("skills") if isinstance(cat.get("skills"), list) else []
        rows = [
            {
                "skill_id": str(s.get("skill_id") or ""),
                "title": str(s.get("title") or s.get("name") or ""),
                "analysis_category": str(s.get("analysis_category") or s.get("skill_category_label") or "数据分析"),
                "function_signature": str(s.get("function_signature") or "analyze_market_series(df_bars, window=20)"),
                "ground_truth_mode": str(s.get("ground_truth_mode") or ""),
            }
            for s in skills
            if isinstance(s, dict) and s.get("skill_id")
        ]
        out_list = {
            "ok": True,
            "infra_skill": "rooftop-data-skill-tester",
            "count": len(rows),
            "default_skill_id": cat.get("default_skill_id", rows[0]["skill_id"] if rows else ""),
            "skills": rows,
        }
        if args.json:
            print(json.dumps(out_list, ensure_ascii=False, indent=2))
        else:
            print(f"[rooftop-data-skill-tester] Available data_analysis_skill items ({len(rows)}):")
            for idx, r in enumerate(rows, 1):
                print(f"  {idx:2d}. {r['skill_id']:36s} | {r['title']} ({r['analysis_category']})")
        return 0

    symbols = _parse_symbols(args.symbols)
    req_payload: Dict[str, Any] = {
        "skill_id": str(args.skill_id or "da-60d-resistance-double-top").strip(),
        "start_date": str(args.start_date or "2025-01-02").strip()[:10],
        "analysis_window": max(5, min(120, int(args.window))),
        "horizon_days": max(3, min(60, int(args.horizon))),
        "noise_level_pct": max(0.5, min(25.0, float(args.dirty_noise_pct))),
    }
    if str(args.end_date or "").strip():
        req_payload["end_date"] = str(args.end_date).strip()[:10]
    if symbols:
        req_payload["symbols"] = symbols

    res = _execute_test_payload(sidecar_url, req_payload)
    summary = _build_gate_summary(res, alpha=max(1e-6, min(0.5, float(args.alpha))))
    summary["ok"] = bool(res.get("ok", True)) and summary["gates"]["overall_passed"]

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        g = summary["gates"]
        sig = summary["statistical_significance"]
        cal = summary["event_calibration"]
        cm = cal["confusion_matrix"]
        caus = summary["causality"]
        print(f"=== [rooftop-data-skill-tester] {summary['skill_id']} · {summary['title']} ===")
        print(f"  Channel         : {summary['execution_channel']}")
        print(f"  Causality & AST : {'PASS' if g['ast_and_causality_passed'] else 'FAIL'} (max_prefix_diff={caus['max_prefix_diff']:.2e})")
        print(f"  Significance    : {'PASS' if g['statistical_significance_passed'] else 'WARN'} (min_p={sig['min_p_value']:.3e}, median_p={sig['median_p_value']:.3e}, |t|={sig['mean_abs_t_stat']})")
        print(f"  Calibration     : F1={cal['f1_score']} | ROC-AUC={cal['roc_auc']} | Brier={cal['brier_score']} | CM(TP={cm['tp']}, FP={cm['fp']}, FN={cm['fn']}, TN={cm['tn']})")
        print(f"  Dirty-Data Gate : {'PASS' if g['dirty_data_robustness_passed'] else 'FAIL'}")
        print(f"  Overall Verdict : {'PASS' if summary['ok'] else 'FAIL'}")

    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
