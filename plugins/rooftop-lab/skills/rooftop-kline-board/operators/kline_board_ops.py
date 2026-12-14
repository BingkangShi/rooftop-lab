#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""L2 deterministic operator for `skills/infra/rooftop-kline-board/`.

Provides Agent-friendly programmatic & CLI operations over `app.kline_board`:
- `symbols`: discover available Overview board, portfolio, and watchlist symbols.
- `show`: fetch multi-granularity K-lines (`time`..`1y`), aligned Y-axis bounds, and causal chip profile.
- `chip`: compute point-in-time chip profile at a historical timestamp or bar index.
- `compare`: compare causal chip profiles across multiple historical timestamps or indices on one symbol.
- `multi-period`: inspect aligned chip profiles across multiple time granularities (`15m,60m,1d,1w,1y`).
- `url`: generate focused RoofTop Lab UI deep links.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

THIS_FILE = Path(__file__).resolve()
SKILL_ROOT = THIS_FILE.parents[1]
REPO_ROOT = THIS_FILE.parents[4] if len(THIS_FILE.parents) >= 5 else SKILL_ROOT.parent

if (REPO_ROOT / "app" / "kline_board.py").is_file() and str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _configure_utf8_stdio() -> None:
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _ensure_db() -> None:
    from app import db
    db.initialize()


def compare_chip_evolution(
    symbol: str,
    period: str = "1d",
    *,
    indices: list[int] | None = None,
    timestamps: list[str] | None = None,
    bars: int = 240,
    bins: int = 96,
) -> dict[str, Any]:
    """Compare strictly causal chip distributions across multiple historical points."""
    _ensure_db()
    from app import kline_board

    snapshots: list[dict[str, Any]] = []
    if timestamps:
        for ts in timestamps:
            res = kline_board.get_kline_board_payload(
                symbol=symbol,
                period=period,
                bars=bars,
                at_time=ts,
                bins=bins,
                include_series=False,
            )
            if not res.get("ok"):
                return res
            chip = dict(res["chip_distribution"])
            chip.pop("bins", None)
            snapshots.append(
                {
                    "requested_at": ts,
                    "as_of_time": chip["as_of_time"],
                    "at_index": chip["at_index"],
                    "close_price": chip["close_price"],
                    "avg_cost": chip["avg_cost"],
                    "profit_ratio_pct": chip["profit_ratio_pct"],
                    "p70_range": chip["p70_range"],
                    "c70_pct": chip["c70_pct"],
                    "p90_range": chip["p90_range"],
                    "c90_pct": chip["c90_pct"],
                }
            )
    else:
        pts = indices if indices else [-60, -20, -1]
        base = kline_board.get_kline_board_payload(
            symbol=symbol,
            period=period,
            bars=bars,
            bins=bins,
            include_series=False,
        )
        if not base.get("ok"):
            return base
        total = int(base["total_bars"])
        resolved_pts: list[int] = []
        for raw_i in pts:
            idx = total + raw_i if raw_i < 0 else raw_i
            idx = max(0, min(total - 1, idx))
            if idx not in resolved_pts:
                resolved_pts.append(idx)
        for idx in resolved_pts:
            res = kline_board.get_kline_board_payload(
                symbol=symbol,
                period=period,
                bars=bars,
                at_index=idx,
                bins=bins,
                include_series=False,
            )
            if not res.get("ok"):
                return res
            chip = dict(res["chip_distribution"])
            chip.pop("bins", None)
            snapshots.append(
                {
                    "as_of_time": chip["as_of_time"],
                    "at_index": chip["at_index"],
                    "close_price": chip["close_price"],
                    "avg_cost": chip["avg_cost"],
                    "profit_ratio_pct": chip["profit_ratio_pct"],
                    "p70_range": chip["p70_range"],
                    "c70_pct": chip["c70_pct"],
                    "p90_range": chip["p90_range"],
                    "c90_pct": chip["c90_pct"],
                }
            )

    delta_summary = None
    if len(snapshots) >= 2:
        first_s, last_s = snapshots[0], snapshots[-1]
        base_cost = first_s["avg_cost"] or 1.0
        delta_summary = {
            "from_time": first_s["as_of_time"],
            "to_time": last_s["as_of_time"],
            "avg_cost_change": round(last_s["avg_cost"] - first_s["avg_cost"], 6),
            "avg_cost_change_pct": round((last_s["avg_cost"] / base_cost - 1.0) * 100.0, 2),
            "profit_ratio_change_pct": round(last_s["profit_ratio_pct"] - first_s["profit_ratio_pct"], 2),
            "c70_change_pct": round(last_s["c70_pct"] - first_s["c70_pct"], 2),
        }

    link = kline_board.build_board_deep_link(symbol=symbol, period=period)
    return {
        "ok": True,
        "symbol": link["symbol"],
        "name": link["name"],
        "period": period,
        "snapshots": snapshots,
        "evolution": delta_summary,
        "ui_deep_link": link["ui_deep_link"],
    }


def inspect_multi_period_board(
    symbol: str,
    periods: list[str] | None = None,
    *,
    bars: int = 120,
    bins: int = 96,
) -> dict[str, Any]:
    """Inspect K-line & chip alignment across multiple granularities (e.g. 15m..1y)."""
    _ensure_db()
    from app import kline_board

    target_periods = periods or ["15m", "60m", "1d", "1w", "1mo", "1y"]
    matrix: list[dict[str, Any]] = []
    resolved_sym = symbol
    resolved_name = symbol

    for p in target_periods:
        res = kline_board.get_kline_board_payload(
            symbol=symbol,
            period=p,
            bars=bars,
            bins=bins,
            include_series=False,
        )
        if not res.get("ok"):
            matrix.append({"period": p, "ok": False, "error": res.get("error")})
            continue
        resolved_sym = res["symbol"]
        resolved_name = res["name"]
        chip = res["chip_distribution"]
        matrix.append(
            {
                "period": p,
                "period_label": res["period_label"],
                "ok": True,
                "total_bars": res["total_bars"],
                "as_of_time": chip["as_of_time"],
                "close_price": chip["close_price"],
                "avg_cost": chip["avg_cost"],
                "profit_ratio_pct": chip["profit_ratio_pct"],
                "p70_range": chip["p70_range"],
                "c70_pct": chip["c70_pct"],
                "p90_range": chip["p90_range"],
                "c90_pct": chip["c90_pct"],
                "y_axis_aligned": abs(res["target_bar"]["y_close"] - chip["close_y"]) < 1e-6,
                "ui_deep_link": res["ui_deep_link"],
            }
        )

    return {
        "ok": True,
        "symbol": resolved_sym,
        "name": resolved_name,
        "periods_checked": len(target_periods),
        "matrix": matrix,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="RoofTop Lab K-Line Board & Causal Chip Operator")
    sub = p.add_subparsers(dest="command", required=True)

    s_sym = sub.add_parser("symbols")
    s_sym.add_argument("--category")
    s_sym.add_argument("--query")
    s_sym.add_argument("--limit", type=int, default=200)

    for cmd in ("show", "chip"):
        sc = sub.add_parser(cmd)
        sc.add_argument("--symbol", required=True)
        sc.add_argument("--period", default="1d")
        sc.add_argument("--bars", type=int, default=120)
        sc.add_argument("--start")
        sc.add_argument("--end")
        sc.add_argument("--at")
        sc.add_argument("--at-index", dest="at_index", type=int)
        sc.add_argument("--bins", type=int, default=96)
        if cmd == "show":
            sc.add_argument("--no-series", dest="no_series", action="store_true")

    s_cmp = sub.add_parser("compare")
    s_cmp.add_argument("--symbol", required=True)
    s_cmp.add_argument("--period", default="1d")
    s_cmp.add_argument("--points", help="逗号分隔索引，如 -60,-20,-1")
    s_cmp.add_argument("--timestamps", help="逗号分隔时间，如 2025-06-30,2025-12-31")
    s_cmp.add_argument("--bars", type=int, default=240)
    s_cmp.add_argument("--bins", type=int, default=96)

    s_mp = sub.add_parser("multi-period")
    s_mp.add_argument("--symbol", required=True)
    s_mp.add_argument("--periods", default="15m,60m,1d,1w,1mo,1y")
    s_mp.add_argument("--bars", type=int, default=120)
    s_mp.add_argument("--bins", type=int, default=96)

    s_url = sub.add_parser("url")
    s_url.add_argument("--symbol", required=True)
    s_url.add_argument("--period", default="1d")
    s_url.add_argument("--view", choices=["marketquote", "overview"], default="marketquote")
    return p


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdio()
    args = build_arg_parser().parse_args(argv)
    _ensure_db()
    from app import kline_board

    if args.command == "symbols":
        out = kline_board.list_board_symbols(category=args.category, query=args.query, limit=args.limit)
    elif args.command == "show":
        out = kline_board.get_kline_board_payload(
            symbol=args.symbol,
            period=args.period,
            bars=args.bars,
            start_date=args.start,
            end_date=args.end,
            at_time=args.at,
            at_index=args.at_index,
            bins=args.bins,
            include_series=not args.no_series,
        )
    elif args.command == "chip":
        out = kline_board.compute_chip_profile_request(
            {
                "symbol": args.symbol,
                "period": args.period,
                "bars": args.bars,
                "start_date": args.start,
                "end_date": args.end,
                "at_time": args.at,
                "at_index": args.at_index,
                "bins": args.bins,
            }
        )
    elif args.command == "compare":
        ts_list = [s.strip() for s in args.timestamps.split(",") if s.strip()] if args.timestamps else None
        pt_list = [int(s.strip()) for s in args.points.split(",") if s.strip()] if args.points else None
        out = compare_chip_evolution(
            symbol=args.symbol,
            period=args.period,
            indices=pt_list,
            timestamps=ts_list,
            bars=args.bars,
            bins=args.bins,
        )
    elif args.command == "multi-period":
        p_list = [s.strip() for s in args.periods.split(",") if s.strip()]
        out = inspect_multi_period_board(symbol=args.symbol, periods=p_list, bars=args.bars, bins=args.bins)
    else:
        out = kline_board.build_board_deep_link(symbol=args.symbol, period=args.period, view=args.view)

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
