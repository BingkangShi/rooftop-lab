"""Unified 3-Tool Dispatcher for RoofTop Lab (DSH Plugin Host & Cross-Platform CLI).

Consolidates granular research, quantitative backtest, skill authoring/visualization,
event forecasting, and finance library APIs into three structured JSON endpoints:
1. ``POST /api/tools/quant-lab`` (Tool 1: 因子、策略挖掘与回测)
2. ``POST /api/tools/event-forecast`` (Tool 2: 事件预测)
3. ``POST /api/tools/finance-library`` (Tool 3: 财经资料库)
"""

from __future__ import annotations

from contextlib import closing
from pathlib import Path, PurePosixPath
import time
from typing import Any, Dict, List, Optional
import uuid

from . import local_skills, skill_visualizer

QUANT_LAB_OPERATIONS = (
    "overview",
    "quotes",
    "kline",
    "catalog_list",
    "catalog_collect",
    "user_skills_list",
    "skill_inspect",
    "skill_save",
    "backtest_methods",
    "backtest_preflight",
    "backtest_run",
    "backtest_status",
    "watch_list",
    "watch_start",
    "watch_stop",
    "watch_snapshot",
    "rebalance_alerts",
    "portfolio_list",
    "portfolio_upsert",
    "portfolio_delete",
)

EVENT_FORECAST_OPERATIONS = (
    "graphs_list",
    "graph_detail",
    "graph_build",
    "simulation_list",
    "simulation_show",
    "simulation_preview",
    "simulation_run",
    "cases_list",
    "case_show",
    "case_summary",
    "case_evaluate",
)

FINANCE_LIBRARY_OPERATIONS = (
    "search",
    "list_documents",
    "read_document",
    "creator_evidence",
    "research_context",
    "sync_library",
)


def _wrap_tool_response(tool: str, operation: str, result: Any) -> Dict[str, Any]:
    if isinstance(result, dict):
        ok = bool(result.get("ok", True))
        return {"ok": ok, "tool": tool, "operation": operation, **result}
    if isinstance(result, list):
        return {"ok": True, "tool": tool, "operation": operation, "items": result, "count": len(result)}
    return {"ok": True, "tool": tool, "operation": operation, "result": result}


def _parse_symbols_param(raw: Any, default: Optional[List[str]] = None) -> List[str]:
    if isinstance(raw, (list, tuple)):
        items = [str(s).strip() for s in raw if str(s or "").strip()]
        return items if items else list(default or [])
    if isinstance(raw, str) and raw.strip():
        items = [s.strip() for s in raw.replace(";", ",").split(",") if s.strip()]
        return items if items else list(default or [])
    return list(default or [])


def _attach_heterogeneous_visualization(payload_out: Dict[str, Any], target: str) -> Dict[str, Any]:
    """Attach ``visualization`` to ``skill_inspect`` / ``skill_save`` responses iff ``is_heterogeneous == True``."""
    if not target:
        return payload_out
    try:
        vis = skill_visualizer.visualize_skill(target, write_svg=True)
        payload_out["is_heterogeneous"] = bool(vis.get("is_heterogeneous", False))
        if vis.get("is_heterogeneous") is True:
            payload_out["visualization"] = vis
        else:
            payload_out.pop("visualization", None)
    except Exception:
        pass
    return payload_out


def _handle_skill_inspect(params: Dict[str, Any]) -> Dict[str, Any]:
    from . import skill_catalogue, skill_graph

    target = str(
        params.get("target")
        or params.get("uid")
        or params.get("skill_id")
        or params.get("name")
        or params.get("path")
        or ""
    ).strip()
    if not target:
        raise ValueError("skill_inspect 需要提供 target（或 skill_id / uid / name / path）")

    node_path = str(params.get("node_path") or params.get("file_path") or "").strip()

    # First run visualizer inspection (supports both arbitrary disk paths and registered skills)
    vis = skill_visualizer.visualize_skill(target, write_svg=True)
    if not vis.get("ok"):
        raise ValueError(str(vis.get("error") or f"无效的 Skill 目标：{target}"))

    skill_dir_str = str(vis.get("skill_dir") or "")
    out: Dict[str, Any] = {
        "skill_name": vis.get("skill_name"),
        "skill_title": vis.get("skill_title"),
        "skill_dir": skill_dir_str,
        "is_heterogeneous": bool(vis.get("is_heterogeneous", False)),
        "node_count": vis.get("node_count", 0),
        "edge_count": vis.get("edge_count", 0),
        "graph": vis.get("graph"),
    }

    # Enrich with skill content / specific node file content
    loaded_detail = False
    if not Path(target).exists():
        try:
            bundle = skill_graph.get_skill_graph(target)
            out["skill"] = bundle.get("skill")
            if node_path:
                out["selected_file"] = skill_graph.read_node_file(target, node_path)
            else:
                out["default_file"] = bundle.get("default_file")
            loaded_detail = True
        except Exception:
            try:
                cat_detail = skill_catalogue.read_skill(
                    target,
                    subskill=params.get("subskill"),
                    level=params.get("level"),
                )
                out["skill"] = {k: v for k, v in cat_detail.items() if k != "content"}
                out["content"] = cat_detail.get("content", "")
                loaded_detail = True
            except Exception:
                pass

    if not loaded_detail and skill_dir_str:
        sdir = Path(skill_dir_str)
        target_rel = node_path or "SKILL.md"
        cand = (sdir / target_rel).resolve()
        if not cand.is_file() and Path(target).is_file():
            cand = Path(target).resolve()
        if cand.is_file() and cand.is_relative_to(sdir.resolve()):
            out["selected_file"] = {
                "path": cand.relative_to(sdir.resolve()).as_posix(),
                "content": cand.read_text(encoding="utf-8-sig", errors="replace")[:200_000],
            }

    if vis.get("is_heterogeneous") is True:
        out["visualization"] = vis
    return out


def _sanitize_skill_rel(rel: str) -> str:
    clean = str(rel or "").replace("\\", "/").strip().lstrip("./")
    pp = PurePosixPath(clean)
    if not clean or pp.is_absolute() or ".." in pp.parts or any(p.startswith(".") or p == "__pycache__" for p in pp.parts):
        raise ValueError(f"非法的 Skill 相对文件路径：{rel}")
    if pp.suffix.lower() not in local_skills.IMPORT_ALLOWED_EXT:
        raise ValueError(f"不支持的文件扩展名：{pp.suffix}")
    return "/".join(p for p in pp.parts if p not in ("", "."))


def _handle_skill_save(params: Dict[str, Any]) -> Dict[str, Any]:
    from . import skill_graph

    uid_or_name = str(
        params.get("uid")
        or params.get("skill_id")
        or params.get("name")
        or params.get("target")
        or ""
    ).strip()
    title = str(params.get("title") or uid_or_name or "").strip()
    rel_path = str(params.get("path") or params.get("node_path") or "SKILL.md").strip()
    content = params.get("content")
    extra_files = params.get("files")
    category = str(params.get("category") or "strategy_skill").strip()
    description = str(params.get("description") or "").strip()

    saved_dir: Optional[Path] = None
    result: Dict[str, Any] = {}

    # Case A: Saving/updating a node file on an existing registered skill (supports Copy-on-Write from official -> user)
    existing_entry = None
    if uid_or_name:
        try:
            existing_entry = skill_graph._find_entry(uid_or_name)
        except Exception:
            existing_entry = None

    if existing_entry is not None and content is not None and not isinstance(extra_files, (dict, list)):
        saved = skill_graph.save_node_file(
            existing_entry["uid"],
            rel_path,
            str(content),
            create_if_missing=bool(params.get("create", True)),
        )
        new_uid = str((saved.get("skill") or {}).get("uid") or existing_entry["uid"])
        return _attach_heterogeneous_visualization(saved, new_uid)

    # Case B: Creating or updating a local user-domain skill (single SKILL.md or multi-file heterogeneous package)
    if existing_entry is not None and existing_entry.get("domain") == local_skills.USER_DOMAIN and existing_entry.get("_dir"):
        saved_dir = Path(existing_entry["_dir"]).resolve()
        if content is not None:
            local_skills.update_local_skill(
                saved_dir.name,
                {
                    "name": saved_dir.name,
                    "title": title or existing_entry.get("title"),
                    "description": description or existing_entry.get("description"),
                    "category": category or existing_entry.get("category"),
                    "content": str(content),
                },
            )
    else:
        if not title and not uid_or_name:
            raise ValueError("skill_save 需要提供 name / title")
        created = local_skills.create_local_skill({
            "name": uid_or_name or title,
            "title": title or uid_or_name,
            "description": description,
            "category": category,
            "tags": params.get("tags") or [],
            "content": str(content) if content is not None else f"# {title or uid_or_name}\n",
            "origin": "skills_page",
        })
        skill_item = created.get("skill") if isinstance(created.get("skill"), dict) else created
        dir_name = str(skill_item.get("name") or "")
        saved_dir = (local_skills.user_domain_root() / dir_name).resolve()
        result.update(created)

    # Write any additional heterogeneous files (`manifest.json`, `subskills/*.md`, `chapters/*.md`, `operators/*.py`)
    if saved_dir is not None and isinstance(extra_files, (dict, list)):
        items_iter = (
            extra_files.items()
            if isinstance(extra_files, dict)
            else [(it.get("path"), it.get("content", "")) for it in extra_files if isinstance(it, dict) and it.get("path")]
        )
        for f_rel, f_txt in items_iter:
            clean_rel = _sanitize_skill_rel(str(f_rel))
            fp = (saved_dir / clean_rel).resolve()
            if not fp.is_relative_to(saved_dir):
                raise ValueError("文件路径越界")
            fp.parent.mkdir(parents=True, exist_ok=True)
            txt_s = str(f_txt or "")
            fp.write_text(txt_s if (not txt_s or txt_s.endswith("\n")) else txt_s + "\n", encoding="utf-8")
        skill_graph.invalidate_local_index()

    vis_target = saved_dir.as_posix() if saved_dir is not None else uid_or_name
    if saved_dir is not None:
        result["skill"] = local_skills.read_local_skill(saved_dir.name)
        result["skill_dir"] = saved_dir.as_posix()
    return _attach_heterogeneous_visualization(result, vis_target)


def dispatch_quant_lab(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Tool 1 (``POST /api/tools/quant-lab``): 因子、策略挖掘与回测."""
    from . import (
        backtest_workflow,
        overview_strategies,
        portfolio_valuation,
        research_jobs,
        server,
        skill_backtest,
        strategy_references,
        superagent_skills,
    )
    from .analytics import policy_catalog
    from .data_sources.market import normalize_symbol

    op = str(payload.get("operation") or payload.get("action") or "").strip().lower()
    if op not in QUANT_LAB_OPERATIONS:
        raise ValueError(f"不支持的 quant-lab operation：{op!r}。可选值：{', '.join(QUANT_LAB_OPERATIONS)}")

    if op == "overview":
        return _wrap_tool_response("quant-lab", op, server.dashboard_payload())

    if op == "quotes":
        syms = _parse_symbols_param(
            payload.get("symbols") or payload.get("symbol"),
            default=["000001.SH", "399001.SZ", "510300", "512800"],
        )
        return _wrap_tool_response("quant-lab", op, server.market_quotes_payload(syms))

    if op == "kline":
        raw_sym = str(payload.get("symbol") or "").strip()
        if not raw_sym:
            raise ValueError("kline 操作需要提供 symbol 参数")
        period = str(payload.get("period") or "1d").strip()
        if period == "minutes" or payload.get("minutes_only"):
            res = server.market_minutes_payload(raw_sym, limit=int(payload.get("limit") or 300))
            return _wrap_tool_response("quant-lab", op, res)
        norm_sym = normalize_symbol(raw_sym)
        chart = server.chart_payload(norm_sym, period)
        if chart is None and norm_sym != raw_sym:
            chart = server.chart_payload(raw_sym, period)
        if chart is None:
            raise ValueError(f"未找到标的 K 线或报价数据：{raw_sym}")
        return _wrap_tool_response("quant-lab", op, chart)

    if op == "catalog_list":
        cat_data = strategy_references.payload()
        q = str(payload.get("query") or payload.get("q") or "").strip().lower()
        kind_filter = str(payload.get("kind") or payload.get("category") or "").strip().lower()
        if q or kind_filter:
            filtered_out = dict(cat_data)
            for list_key in ("items", "official_strategies", "daily_strategies", "classic_strategies", "factors", "cards"):
                if isinstance(filtered_out.get(list_key), list):
                    rows = filtered_out[list_key]
                    if kind_filter and kind_filter not in ("all",):
                        rows = [
                            r for r in rows
                            if kind_filter in str(r.get("item_kind") or r.get("skill_category") or r.get("family") or "").lower()
                        ]
                    if q:
                        rows = [
                            r for r in rows
                            if q in f"{r.get('title', '')} {r.get('item_id', '')} {r.get('key', '')} {r.get('thesis', '')} {r.get('operating_mode', '')}".lower()
                        ]
                    filtered_out[list_key] = rows
            return _wrap_tool_response("quant-lab", op, filtered_out)
        return _wrap_tool_response("quant-lab", op, cat_data)

    if op == "catalog_collect":
        req_body = dict(payload)
        if not req_body.get("item_id") and req_body.get("id"):
            req_body["item_id"] = req_body["id"]
        if req_body.get("sync_update"):
            res = strategy_references.sync_market_item_to_user(req_body)
        else:
            res = strategy_references.collect_market_item(req_body)
        return _wrap_tool_response("quant-lab", op, res)

    if op == "user_skills_list":
        res = local_skills.list_local_skills()
        cat_f = str(payload.get("category") or "").strip().lower()
        q_f = str(payload.get("query") or payload.get("q") or "").strip().lower()
        items = list(res.get("items") or [])
        if cat_f and cat_f != "all":
            items = [it for it in items if str(it.get("category") or "").lower() == cat_f]
        if q_f:
            items = [
                it for it in items
                if q_f in f"{it.get('title', '')} {it.get('name', '')} {it.get('description', '')}".lower()
            ]
        return _wrap_tool_response("quant-lab", op, {**res, "items": items, "count": len(items)})

    if op == "skill_inspect":
        return _wrap_tool_response("quant-lab", op, _handle_skill_inspect(payload))

    if op == "skill_save":
        return _wrap_tool_response("quant-lab", op, _handle_skill_save(payload))

    if op == "backtest_methods":
        wf_meta = backtest_workflow.metadata()
        out = {
            "workflow": wf_meta,
            "methods": wf_meta.get("methods", {}),
            "factors": wf_meta.get("factors", {}),
            "strategy_skills_count": len(skill_backtest.catalogue_payload().get("strategies") or []),
            "factor_skills_count": len(skill_backtest.factor_skill_catalogue().get("skills") or []),
            "data_analysis_skills_count": len(skill_backtest.data_analysis_skill_catalogue().get("skills") or []),
        }
        return _wrap_tool_response("quant-lab", op, out)

    if op == "backtest_preflight":
        cfg = dict(payload.get("config") if isinstance(payload.get("config"), dict) else payload)
        cfg.pop("operation", None)
        cfg.setdefault("request_key", uuid.uuid4().hex)
        res = backtest_workflow.preflight(cfg)
        res["ready"] = next(
            (row.get("ready", False) for row in (res.get("checks") or []) if row.get("mode") == res.get("selected_mode")),
            False,
        )
        return _wrap_tool_response("quant-lab", op, res)

    if op == "backtest_run":
        cfg = dict(payload.get("config") if isinstance(payload.get("config"), dict) else payload)
        sandbox = str(payload.get("sandbox") or cfg.get("sandbox") or "").strip().lower()
        cfg.pop("operation", None)
        if sandbox == "factor_skill":
            return _wrap_tool_response("quant-lab", op, skill_backtest.run_factor_skill_backtest(cfg))
        if sandbox == "data_analysis_skill":
            return _wrap_tool_response("quant-lab", op, skill_backtest.run_data_analysis_skill_backtest(cfg))
        if sandbox in ("strategy_skill", "skill") or (
            (cfg.get("strategy_id") or cfg.get("skill_id")) and not cfg.get("method")
        ):
            return _wrap_tool_response("quant-lab", op, skill_backtest.run_skill_backtest(cfg))
        if sandbox == "factor" or cfg.get("factor_eval"):
            return _wrap_tool_response("quant-lab", op, backtest_workflow.evaluate_factor_backtest(cfg))
        if cfg.get("factor_key") and not cfg.get("method"):
            return _wrap_tool_response("quant-lab", op, server.run_factor(str(cfg["factor_key"])))
        if cfg.get("strategy_key") and not cfg.get("method"):
            return _wrap_tool_response(
                "quant-lab",
                op,
                server.run_backtest(str(cfg["strategy_key"]), str(cfg.get("symbol") or "512400")),
            )

        cfg.setdefault("request_key", uuid.uuid4().hex)
        job = research_jobs.start_job("BACKTEST", cfg)
        if payload.get("wait") and isinstance(job, dict) and job.get("id"):
            wait_sec = min(120.0, max(1.0, float(payload.get("wait_seconds") or 30.0)))
            deadline = time.monotonic() + wait_sec
            while time.monotonic() < deadline:
                cur = research_jobs.job_payload(job["id"], readonly=True, kind="BACKTEST")
                if isinstance(cur, dict) and cur.get("status") not in ("QUEUED", "PLANNING", "RUNNING"):
                    return _wrap_tool_response("quant-lab", op, cur)
                time.sleep(0.5)
        return _wrap_tool_response("quant-lab", op, job)

    if op == "backtest_status":
        job_id = payload.get("id") or payload.get("job_id")
        return _wrap_tool_response(
            "quant-lab",
            op,
            research_jobs.job_payload(str(job_id) if job_id else None, readonly=True, kind="BACKTEST"),
        )

    if op == "watch_list":
        return _wrap_tool_response("quant-lab", op, overview_strategies.payload())

    if op == "watch_start":
        return _wrap_tool_response("quant-lab", op, overview_strategies.add_or_update_watch_strategy(payload))

    if op == "watch_stop":
        return _wrap_tool_response("quant-lab", op, overview_strategies.archive_watch_strategy(payload))

    if op == "watch_snapshot":
        syms = _parse_symbols_param(payload.get("symbols")) or None
        snap = superagent_skills.market_watch_snapshot(
            symbols=syms,
            category=payload.get("category"),
            include_yields=bool(payload.get("include_yields", True)),
            include_portfolio=bool(payload.get("include_portfolio", True)),
            include_alerts=bool(payload.get("include_alerts", True)),
            include_rankings=bool(payload.get("include_rankings", False)),
            threshold_pct=float(payload.get("threshold_pct") or 2.0),
        )
        return _wrap_tool_response("quant-lab", op, snap)

    if op == "rebalance_alerts":
        sid = str(payload.get("strategy_id") or "").strip() or None
        watch_eval = overview_strategies.evaluate_watch_strategies_and_notify(
            strategy_id=sid,
            force=bool(payload.get("force", True)),
        )
        discipline_eval = superagent_skills.email_notify_action(
            action="alert_cycle",
            send_now=bool(payload.get("send_now", False)),
        )
        return _wrap_tool_response(
            "quant-lab",
            op,
            {"watch_alerts": watch_eval, "portfolio_alerts": discipline_eval},
        )

    if op == "portfolio_list":
        with closing(server.connect()) as conn:
            port = portfolio_valuation.portfolio_payload(conn)
        return _wrap_tool_response("quant-lab", op, {"portfolio": port, "risk_policies": policy_catalog()})

    if op == "portfolio_upsert":
        with closing(server.connect()) as conn:
            res = portfolio_valuation.upsert_manual_position(conn, payload)
        return _wrap_tool_response("quant-lab", op, res)

    if op == "portfolio_delete":
        with closing(server.connect()) as conn:
            res = portfolio_valuation.delete_manual_position(conn, payload)
        return _wrap_tool_response("quant-lab", op, res)

    raise ValueError(f"未处理的 quant-lab operation：{op}")


def _list_merged_event_graphs(lang: str = "zh") -> Dict[str, Any]:
    from . import i18n_translate, on_demand_remote, server
    from .seed_client_graphs import ensure_showcase_graphs, is_real_client_runtime

    synthetic_fallback_keys = {
        "rtx-5080-pearl-pouw-gddr7-price-surge-20261027",
        "bank-etf-512800-macro-liquidity-independent-forecast-20261027",
        "ai-open-source-valuation",
    }
    remote_graphs = on_demand_remote.list_remote_event_graphs() if on_demand_remote.is_live_remote_enabled() else []
    if not remote_graphs and is_real_client_runtime():
        try:
            ensure_showcase_graphs()
        except Exception:
            pass
    with closing(server.connect()) as conn:
        local_graphs = [dict(r) for r in conn.execute("SELECT * FROM event_graphs ORDER BY updated_at DESC").fetchall()]
    if remote_graphs:
        seen_keys = {g.get("graph_key") for g in remote_graphs if g.get("graph_key")}
        seen_ids = {int(g.get("id") or 0) for g in remote_graphs if g.get("id") is not None}
        filtered_local = [
            g for g in local_graphs
            if g.get("graph_key") not in seen_keys
            and g.get("graph_key") not in synthetic_fallback_keys
            and int(g.get("id") or 0) not in seen_ids
        ]
        local_forecast = [g for g in filtered_local if g.get("status") == "CONDITIONAL_FORECAST"]
        local_other = [g for g in filtered_local if g.get("status") != "CONDITIONAL_FORECAST"]
        top_remote = [g for g in remote_graphs if g.get("status") == "CONDITIONAL_FORECAST"]
        rest_remote = [g for g in remote_graphs if g.get("status") != "CONDITIONAL_FORECAST"]
        graphs = top_remote + local_forecast + rest_remote + local_other
    else:
        graphs = local_graphs

    for rtx_key in (
        "rtx-5080-5090-gpu-price-surge-forecast-2026",
        "rtx-5080-pearl-pouw-gddr7-price-surge-20261027",
    ):
        rtx_first = [g for g in graphs if g.get("graph_key") == rtx_key]
        if rtx_first:
            graphs = rtx_first + [g for g in graphs if g.get("graph_key") != rtx_key]
            break
    if lang == "en":
        graphs = i18n_translate.localize_event_graph_list(graphs, lang="en")
    return {"graphs": graphs, "count": len(graphs)}


def dispatch_event_forecast(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Tool 2 (``POST /api/tools/event-forecast``): 事件预测."""
    from . import event_graph_builder, event_simulation, historical_cases, i18n_translate, server

    op = str(payload.get("operation") or payload.get("action") or "").strip().lower()
    if op not in EVENT_FORECAST_OPERATIONS:
        raise ValueError(f"不支持的 event-forecast operation：{op!r}。可选值：{', '.join(EVENT_FORECAST_OPERATIONS)}")

    lang = str(payload.get("lang") or "zh").strip().lower()

    if op == "graphs_list":
        return _wrap_tool_response("event-forecast", op, _list_merged_event_graphs(lang=lang))

    if op == "graph_detail":
        raw_gid = payload.get("graph_id") if payload.get("graph_id") is not None else payload.get("id")
        graph_key = str(payload.get("graph_key") or "").strip()
        gid: Optional[int] = None
        if raw_gid is not None and str(raw_gid).strip().isdigit():
            gid = int(str(raw_gid).strip())
        elif graph_key or (raw_gid is not None and str(raw_gid).strip()):
            lookup_key = graph_key or str(raw_gid).strip()
            for g in _list_merged_event_graphs(lang="zh")["graphs"]:
                if str(g.get("graph_key") or "") == lookup_key:
                    gid = int(g["id"])
                    break
        if gid is None:
            raise ValueError("graph_detail 需要有效的 graph_id（或已存在的 graph_key）")
        detail = server.event_graph_payload(gid)
        if detail is None:
            raise ValueError(f"未找到事件图谱：#{gid}")
        if lang == "en":
            detail = i18n_translate.localize_event_graph_detail(detail, lang="en")
        return _wrap_tool_response("event-forecast", op, detail)

    if op == "graph_build":
        if isinstance(payload.get("graph"), dict):
            res = server.persist_event_graph(
                payload["graph"],
                payload.get("nodes", []),
                payload.get("edges", []),
            )
            return _wrap_tool_response("event-forecast", op, res)
        prompt = str(payload.get("prompt") or "").strip()
        if not prompt:
            raise ValueError("graph_build 需要提供 prompt（或结构化 graph 对象）")
        res = event_graph_builder.build_event_graph(
            prompt,
            workflow_id=str(payload.get("workflow_id") or "") or None,
            model_mode=str(payload.get("model_mode") or "dual"),
            use_web_search=bool(payload.get("use_web_search", True)),
        )
        return _wrap_tool_response("event-forecast", op, res)

    if op == "simulation_list":
        gid_param = payload.get("graph_id")
        gid_val = int(gid_param) if gid_param is not None and str(gid_param).isdigit() else None
        res = event_simulation.listing(graph_id=gid_val)
        return _wrap_tool_response("event-forecast", op, i18n_translate.localize_event_simulation(res, lang=lang))

    if op == "simulation_show":
        sim_id = str(payload.get("id") or payload.get("run_id") or "").strip()
        if not sim_id:
            raise ValueError("simulation_show 需要提供 id / run_id")
        res = event_simulation.get(sim_id)
        return _wrap_tool_response("event-forecast", op, i18n_translate.localize_event_simulation(res, lang=lang))

    if op == "simulation_preview":
        cfg = dict(payload.get("config") if isinstance(payload.get("config"), dict) else payload)
        cfg.pop("operation", None)
        return _wrap_tool_response("event-forecast", op, event_simulation.preview(cfg))

    if op == "simulation_run":
        cfg = dict(payload.get("config") if isinstance(payload.get("config"), dict) else payload)
        cfg.pop("operation", None)
        return _wrap_tool_response("event-forecast", op, event_simulation.create(cfg))

    if op == "cases_list":
        cases = historical_cases.listing()
        return _wrap_tool_response("event-forecast", op, {"cases": cases, "count": len(cases) if isinstance(cases, list) else 0})

    if op in ("case_show", "case_summary", "case_evaluate"):
        case_key = str(payload.get("case") or payload.get("case_key") or "").strip()
        if not case_key:
            raise ValueError(f"{op} 需要提供 case（例如 ai_2026 或 iran_2026）")
        spec = historical_cases.case_spec(case_key)
        if op in ("case_show", "case_summary"):
            try:
                val = historical_cases.detail(case_key)
                prepared = True
            except ValueError as exc:
                if "请先准备历史案例资料" not in str(exc):
                    raise
                prepared = False
                prim_sources = [
                    {
                        "document_id": idx + 1,
                        "source_key": sk,
                        "title": historical_cases.SOURCES[sk]["title"],
                        "source_url": historical_cases.SOURCES[sk]["url"],
                        "published_at": historical_cases.SOURCES[sk]["published_at"],
                        "excerpt": historical_cases.SOURCES[sk]["summary"],
                    }
                    for idx, sk in enumerate(spec.get("primary") or [])
                    if sk in historical_cases.SOURCES
                ]
                val = {
                    "case_key": case_key,
                    "prepared": False,
                    "status": "UNPREPARED",
                    "run_id": None,
                    "run": None,
                    "evaluation": None,
                    "manifest": {
                        "title": spec["title"],
                        "cutoff": spec["cutoff"],
                        "end": spec["end"],
                        "scenario": spec["scenario"],
                        "targets": spec["targets"],
                        "references": spec["references"],
                        "checkpoints": spec["checkpoints"],
                        "primary_sources": prim_sources,
                    },
                }
            if op == "case_show":
                return _wrap_tool_response("event-forecast", op, {**val, "prepared": prepared})
            run = val.get("run") or {}
            report = run.get("report") or {}
            manifest = val.get("manifest") or {}
            summary_out = {
                "case_key": case_key,
                "prepared": prepared,
                "run_id": val.get("run_id"),
                "status": run.get("status") or ("PREPARED" if prepared else "UNPREPARED"),
                "cutoff": manifest.get("cutoff"),
                "end": manifest.get("end"),
                "scenario": manifest.get("scenario"),
                "report": {
                    "summary": report.get("summary"),
                    "forecasts": report.get("forecasts", []),
                    "sections": [{k: s.get(k) for k in ("title", "text")} for s in (report.get("sections") or [])],
                },
                "evaluation": val.get("evaluation"),
                "sources": [
                    {
                        "id": i + 1,
                        "ref": s.get("source_url") or f"trad://source-documents/{s.get('document_id')}",
                        "kind": "historical_case_source",
                        "title": s.get("title"),
                        "as_of": s.get("published_at"),
                        "facts": {"excerpt": s.get("excerpt", "")},
                    }
                    for i, s in enumerate(manifest.get("primary_sources") or [])
                ],
            }
            return _wrap_tool_response("event-forecast", op, summary_out)
        stage = str(payload.get("stage") or "evaluate").strip().lower()
        fn = {
            "prepare": historical_cases.prepare,
            "run": historical_cases.run,
            "evaluate": historical_cases.evaluate,
        }.get(stage, historical_cases.evaluate)
        return _wrap_tool_response("event-forecast", op, fn(case_key))

    raise ValueError(f"未处理的 event-forecast operation：{op}")


def dispatch_finance_library(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Tool 3 (``POST /api/tools/finance-library``): 财经资料库."""
    from . import chat, finance_library, reports, search, server, video_backend

    op = str(payload.get("operation") or payload.get("action") or "").strip().lower()
    if op not in FINANCE_LIBRARY_OPERATIONS:
        raise ValueError(f"不支持的 finance-library operation：{op!r}。可选值：{', '.join(FINANCE_LIBRARY_OPERATIONS)}")

    query = str(payload.get("query") or payload.get("q") or "").strip()
    mode = str(payload.get("mode") or "exact").strip().lower()
    topic = str(payload.get("topic") or "").strip()
    limit = max(1, min(int(payload.get("limit") or 30), 200))

    if op == "search":
        page = payload.get("page")
        search_rows: List[Dict[str, Any]] = []
        search_err: Optional[str] = None
        if query:
            try:
                raw_hits = (
                    search.semantic_search(query, page)
                    if mode == "semantic"
                    else search.exact_search(query, page)
                )
                if isinstance(raw_hits, list):
                    search_rows = raw_hits[:limit]
            except Exception as exc:
                search_err = str(exc)

        lib_matches: List[Dict[str, Any]] = []
        try:
            lib_data = finance_library.payload(query, "exact" if mode not in ("exact", "semantic") else mode, topic, sync=False)
            nodes = lib_data.get("nodes") or []
            matched_nodes = [n for n in nodes if n.get("matched")] if (query or topic) else nodes
            lib_matches = matched_nodes[:limit]
        except Exception:
            lib_matches = []

        return _wrap_tool_response(
            "finance-library",
            op,
            {
                "query": query,
                "mode": mode,
                "topic": topic,
                "results": search_rows if search_rows else lib_matches,
                "library_matches": lib_matches,
                "count": len(search_rows if search_rows else lib_matches),
                "semantic": search.semantic_status(),
                **({"search_warning": search_err} if search_err else {}),
            },
        )

    if op == "list_documents":
        doc_type = str(payload.get("document_type") or payload.get("category") or "").strip()
        lib_data = finance_library.payload(query, "exact", topic, sync=False)
        nodes = list(lib_data.get("nodes") or [])
        if query or topic:
            nodes = [n for n in nodes if n.get("matched")]
        if doc_type:
            nodes = [
                n for n in nodes
                if doc_type.lower() in f"{n.get('document_type', '')} {n.get('category_label', '')}".lower()
            ]
        offset = max(0, int(payload.get("offset") or 0))
        sliced = nodes[offset : offset + limit]
        out: Dict[str, Any] = {
            "documents": sliced,
            "count": len(sliced),
            "total_matched": len(nodes),
            "library_total": lib_data.get("library_total", len(lib_data.get("nodes") or [])),
            "clusters": lib_data.get("clusters", []),
            "distributions": lib_data.get("distributions", {}),
        }
        if payload.get("include_reports"):
            out["reports_library"] = reports.report_library_payload(source_key=str(payload.get("source") or ""))
        return _wrap_tool_response("finance-library", op, out)

    if op == "read_document":
        raw_id = payload.get("document_id") if payload.get("document_id") is not None else payload.get("id")
        if raw_id is None or not str(raw_id).strip().isdigit():
            raise ValueError("read_document 需要提供有效的数字 document_id / id")
        doc_id = int(str(raw_id).strip())
        try:
            doc = finance_library.document(doc_id)
        except ValueError:
            with closing(server.connect()) as conn:
                row = conn.execute("SELECT * FROM source_documents WHERE id=?", (doc_id,)).fetchone()
            if not row:
                raise ValueError(f"未找到财经资料：#{doc_id}") from None
            doc = dict(row)
        return _wrap_tool_response("finance-library", op, {"document": doc})

    if op == "creator_evidence":
        if payload.get("job_id"):
            return _wrap_tool_response("finance-library", op, video_backend.job_status(str(payload["job_id"])))
        if payload.get("submit_video") and isinstance(payload.get("video_payload"), dict):
            return _wrap_tool_response("finance-library", op, video_backend.submit_from_payload(payload["video_payload"]))

        creator = str(payload.get("creator") or payload.get("author") or "").strip().lower()
        creator_types = {"social_video_article", "video_article", "social_article", "social_video_metadata"}
        lib_data = finance_library.payload(query, "exact", topic, sync=False)
        items = [
            n for n in (lib_data.get("nodes") or [])
            if str(n.get("document_type") or "") in creator_types
            and (not (query or topic) or n.get("matched"))
            and (not creator or creator in str(n.get("author") or n.get("source_name") or "").lower())
        ]
        return _wrap_tool_response(
            "finance-library",
            op,
            {
                "query": query,
                "creator": creator or None,
                "items": items[:limit],
                "count": len(items[:limit]),
                "total_creator_items": len(items),
            },
        )

    if op == "research_context":
        q_ctx = query or topic or "市场总览"
        if len(q_ctx) > 6000:
            q_ctx = q_ctx[:6000]
        return _wrap_tool_response("finance-library", op, chat.local_context(q_ctx))

    if op == "sync_library":
        synced = finance_library.payload(query, "exact", topic, sync=True)
        out_sync: Dict[str, Any] = {
            "synced_at": synced.get("synced_at"),
            "library_total": synced.get("library_total", len(synced.get("nodes") or [])),
            "pending_count": synced.get("pending_count", 0),
            "refreshing": synced.get("refreshing", False),
        }
        if payload.get("reindex_semantic"):
            out_sync["semantic_indexed"] = server.sync_semantic_index()
        if payload.get("refresh_reports"):
            out_sync["reports_refresh"] = server.trigger_report_refresh(str(payload.get("region") or "domestic"))
        return _wrap_tool_response("finance-library", op, out_sync)

    raise ValueError(f"未处理的 finance-library operation：{op}")
