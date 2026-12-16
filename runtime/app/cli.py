"""RoofTop Lab Cross-Platform CLI (Windows + macOS).

Connects to the local RoofTop Lab HTTP sidecar (bypassing HTTP proxies on loopback)
and provides instant direct-Python offline fallbacks for ``tutorial``, ``skill-graph``,
``skills``, ``platform``, ``watch``, ``mail``, and local ``quant`` / ``event-forecast`` /
``finance-library`` inspection commands.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
from pathlib import Path
import re
import socket
import sys
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

DEFAULT_CANDIDATE_URLS = (
    "http://127.0.0.1:18765",
    "http://127.0.0.1:8765",
)


class CliError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise CliError("本地服务返回重定向；未向其他地址发送请求")


def _probe_loopback_port(host: str, port: int, timeout: float = 0.22) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def resolve_base_url(explicit_url: str | None = None) -> str:
    if explicit_url and str(explicit_url).strip():
        return str(explicit_url).strip()
    env_url = os.environ.get("ROOFTOP_LAB_URL", "").strip()
    if env_url:
        return env_url
    env_port = os.environ.get("ROOFTOP_LAB_PORT", "").strip()
    candidates = list(DEFAULT_CANDIDATE_URLS)
    if env_port.isdigit():
        preferred = f"http://127.0.0.1:{int(env_port)}"
        if preferred not in candidates:
            candidates.insert(0, preferred)
    for url in candidates:
        parsed = urlsplit(url)
        if parsed.hostname and parsed.port and _probe_loopback_port(parsed.hostname, parsed.port):
            return url
    return candidates[0]


class Client:
    def __init__(self, base: str | None = None, timeout: float = 120):
        resolved_base = resolve_base_url(base)
        parsed = urlsplit(resolved_base)
        if (
            parsed.scheme != "http"
            or parsed.hostname not in ("127.0.0.1", "localhost", "::1")
            or parsed.username
            or parsed.password
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise CliError("--url 只接受本机 HTTP 服务地址，例如 http://127.0.0.1:18765")
        try:
            parsed.port
        except ValueError as exc:
            raise CliError("端口无效") from exc
        self.base = resolved_base.rstrip("/")
        self.timeout = timeout
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def call(self, path: str, body=None):
        raw = None if body is None else json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
        clean_path = path.lstrip("/")
        if clean_path.startswith("api/"):
            full_url = f"{self.base}/{clean_path}"
        else:
            full_url = f"{self.base}/api/{clean_path}"
        request = Request(
            full_url,
            data=raw,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                return json.loads(response.read(50_000_001).decode("utf-8"))
        except HTTPError as exc:
            try:
                message = json.loads(exc.read(100_000)).get("error", "请求失败")
            except (ValueError, AttributeError):
                message = "本地服务请求失败"
            raise CliError(f"HTTP {exc.code}: {message}") from None
        except (URLError, TimeoutError, OSError) as exc:
            from . import platform_adapter
            start_hint = platform_adapter.start_service_hint()
            detail = start_hint if body is None else "请求结果未确认，不自动重发；请先查看任务记录"
            raise CliError(f"无法连接或等待本地服务超时。{detail}") from exc
        except (ValueError, UnicodeError):
            raise CliError("本地服务未返回有效 JSON；请确认端口对应 RoofTop Lab") from None


def read_config(path):
    source = Path(path)
    if source.stat().st_size > 200_000:
        raise CliError("配置文件超过200KB")
    value = json.loads(source.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise CliError("配置必须是 JSON 对象")
    return value


def write_json(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    return {"file": str(target.resolve())}


def checked_key(value):
    if not re.fullmatch("[a-f0-9]{32}", value):
        raise CliError("request-key 必须是32位小写十六进制字符")
    return value


def wait_job(client, lane, identifier, timeout, poll=2):
    deadline = time.monotonic() + timeout
    previous = None
    while True:
        path = ("data-sync/job?" if lane == "data" else "backtest-workflow/jobs?") + urlencode({"id": identifier})
        value = client.call(path)
        job = value.get("job") if lane == "data" else value
        if not job:
            raise CliError("任务不存在")
        progress = (job["status"], job.get("completed"), job.get("total"))
        if progress != previous:
            print(
                f"{identifier} {job['status']} {job.get('completed', '')}/{job.get('total', '')} ETA={job.get('eta_seconds')}",
                file=sys.stderr,
            )
            previous = progress
        if job["status"] not in ("QUEUED", "PLANNING", "RUNNING"):
            return job
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return {
                "id": identifier,
                "status": "WAIT_TIMEOUT",
                "running_status": job["status"],
                "note": "仅停止等待，后台任务继续；用 show/job 查询，不要重复提交",
            }
        time.sleep(min(poll, remaining))


def require_yes(args):
    if not getattr(args, "yes", False):
        raise CliError("这会下载、运行任务或修改配置；确认范围、费用与流量后加 --yes")


def positive_seconds(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("必须是有限正数")
    return number


def _load_inline_params(args) -> dict:
    payload: dict = {}
    if getattr(args, "config", None):
        payload.update(read_config(args.config))
    if getattr(args, "params", None):
        try:
            parsed = json.loads(args.params)
        except json.JSONDecodeError as exc:
            raise CliError(f"--params JSON 解析失败: {exc}") from None
        if not isinstance(parsed, dict):
            raise CliError("--params 必须是 JSON 对象")
        payload.update(parsed)
    return payload


def data_action(args, client):
    action = args.action
    if action == "status":
        value = client.call("data-sync")
        if args.json:
            return value
        return {key: value.get(key) for key in ("service_running", "catalogue_count", "by_type", "settings", "job", "live")}
    if action == "coverage":
        value = client.call("data-sync/coverage")
        if args.json:
            return value
        gaps = [
            {
                "symbol": row["symbol"],
                "name": row["name"],
                "daily_missing_days": row["daily_missing_calendar_days"],
                "calendar_error": row["calendar_error"],
                "minute_periods_with_gaps": [p["minutes"] for p in row["periods"] if p["status"] != "COMPLETE"],
            }
            for row in value["items"]
            if row["daily_missing_calendar_days"]
            or row["calendar_error"]
            or any(p["status"] != "COMPLETE" for p in row["periods"])
        ]
        return {
            "as_of": value["as_of"],
            "requirements": value["requirements"],
            "complete": value["complete"],
            "symbols_checked": len(value["items"]),
            "symbols_with_gaps": len(gaps),
            "gaps": gaps[:10],
            "note": "最多显示10个缺口标的；--json data coverage 查看全部标的与缺失日期",
        }
    if action == "job":
        return client.call("data-sync/job?" + urlencode({"id": args.id}))
    require_yes(args)
    if action == "settings":
        values = {}
        if args.network is not None:
            values["network_enabled"] = args.network == "on"
        if args.workers is not None:
            values["download_workers"] = args.workers
        if not values:
            raise CliError("至少指定 --network 或 --workers")
        return client.call("data-sync/settings", values)
    if action == "cancel":
        return client.call("data-sync/cancel", {"id": args.id})
    if action == "repair":
        body = {"symbols": args.symbols.split(",")} if args.symbols else {}
        body["region"] = args.region
        value = client.call("data-sync/repair-gaps", body)
    else:
        value = client.call(
            "data-sync/start",
            {"scope": {"watchlist": "watchlist", "pool": "all", "history": "all_history"}[args.scope], "region": args.region},
        )
    if args.wait and value.get("id"):
        return wait_job(client, "data", value["id"], args.timeout)
    return value


def backtest_action(args, client):
    action = args.action
    if action == "study-job":
        return client.call("etf-portfolio-research/jobs?" + urlencode({"id": args.id}))
    if action == "study":
        if args.run:
            if args.experiment is not None:
                raise CliError("--run 不能与 --experiment 同用")
            return client.call("etf-portfolio-research/run", {"initial_cash": args.cash, "max_candidates": args.candidates})
        value = client.call("etf-portfolio-research" + ("?" + urlencode({"experiment": args.experiment}) if args.experiment else ""))
        return value if args.json else {k: value.get(k) for k in ("styles", "experiments", "data_status", "data_error")}
    if action in ("methods", "init"):
        meta = client.call("backtest-workflow")
        if action == "methods":
            return {"methods": meta["methods"], "factors": meta["factors"]}
        if args.method not in meta["methods"]:
            raise CliError("未知方法；用 backtest methods 列出可用方法")
        config = copy.deepcopy(meta["defaults"])
        config.update(
            label=args.name or meta["methods"][args.method],
            method=args.method,
            symbols=args.symbols.split(","),
            start_date=args.start,
            end_date=args.end,
            initial_cash=args.cash,
            execution_mode="price_only",
            execution_interval=args.interval,
        )
        config["risk"] = copy.deepcopy(meta["risk_presets"][args.method])
        if args.method == "akquant_ma_5_20":
            config["rebalance_days"] = 1
        config["top_n"] = min(config["top_n"], len(config["symbols"]))
        config["validation"]["mode"] = args.validation
        config.pop("request_key", None)
        return write_json(args.output, config)
    if action in ("list", "show"):
        return client.call("backtest-workflow/jobs" + ("?" + urlencode({"id": args.id}) if action == "show" else ""))
    if action == "export":
        query = {"id": args.template}
        if args.revision is not None:
            query["revision"] = args.revision
        value = client.call("backtest-workflow/templates?" + urlencode(query))
        return write_json(args.output, value["config"])
    config = read_config(args.config)
    key = checked_key(args.request_key or uuid.uuid4().hex)
    config["request_key"] = key
    if action == "check":
        value = client.call("backtest-workflow/preflight", config)
        value["ready"] = next((row["ready"] for row in value["checks"] if row["mode"] == value["selected_mode"]), False)
        return value
    print(f"任务标识 bt-{key}；失败或超时后先查询此标识", file=sys.stderr)
    value = client.call("backtest-workflow/run", config)
    return wait_job(client, "backtest", value["id"], args.timeout) if args.wait else value


def tutorial_action(args, explicit_url: str | None = None):
    action = args.action
    chapter = getattr(args, "chapter", "") or ""
    query = getattr(args, "query", "") or getattr(args, "query_pos", "") or ""
    limit = int(getattr(args, "limit", 8) or 8)

    try:
        client = Client(explicit_url, timeout=1.8)
        qs = {"action": action}
        if chapter:
            qs["chapter"] = chapter
        if query:
            qs["q"] = query
        if limit != 8:
            qs["limit"] = str(limit)
        return client.call("tutorial?" + urlencode(qs))
    except (CliError, OSError):
        from . import tutorial_service
        return tutorial_service.dispatch_tutorial_action(action, chapter=chapter, query=query, limit=limit)


def skill_graph_action(args, explicit_url: str | None = None):
    target = str(args.target or "").strip()
    if not target:
        raise CliError("请提供 Skill 名称/ID 或目录/文件路径")

    # Prefer direct local inspection when target is a filesystem path so arbitrary paths resolve relative to caller CWD
    cand_path = Path(target).expanduser()
    if cand_path.exists():
        from . import skill_visualizer
        return skill_visualizer.visualize_skill(str(cand_path.resolve()), write_svg=True)

    try:
        client = Client(explicit_url, timeout=2.5)
        return client.call("skills/visualize?" + urlencode({"target": target}))
    except (CliError, OSError):
        from . import skill_visualizer
        return skill_visualizer.visualize_skill(target, write_svg=True)


def kline_board_action(args, explicit_url: str | None = None):
    action = args.action
    symbol = (getattr(args, "symbol", None) or getattr(args, "symbol_pos", None) or "").strip()

    if action == "url":
        if not symbol:
            raise CliError("请通过 --symbol 指定标的代码或名称")
        from . import db, kline_board
        try:
            db.initialize()
        except Exception:
            pass
        return kline_board.build_board_deep_link(
            symbol=symbol,
            period=getattr(args, "period", "1d") or "1d",
            view=getattr(args, "view", "marketquote") or "marketquote",
            base_url=resolve_base_url(explicit_url),
        )

    if action == "symbols":
        category = getattr(args, "category", None)
        query = getattr(args, "query", None)
        limit = int(getattr(args, "limit", 200) or 200)
        try:
            client = Client(explicit_url, timeout=3.0)
            qs: dict[str, str] = {"limit": str(limit)}
            if category:
                qs["category"] = str(category)
            if query:
                qs["query"] = str(query)
            return client.call("kline-board/symbols?" + urlencode(qs))
        except (CliError, OSError):
            from . import db, kline_board
            db.initialize()
            return kline_board.list_board_symbols(category=category, query=query, limit=limit)

    if not symbol:
        raise CliError("请通过 --symbol 指定标的代码或名称（如 000001.SH / HKI.HSI / 600519）")

    period = getattr(args, "period", "1d") or "1d"
    bars = int(getattr(args, "bars", 120) or 120)
    start_date = getattr(args, "start", None)
    end_date = getattr(args, "end", None)
    at_time = getattr(args, "at", None)
    at_index = getattr(args, "at_index", None)
    bins = int(getattr(args, "bins", 96) or 96)

    if action == "show":
        include_series = not bool(getattr(args, "no_series", False))
        try:
            client = Client(explicit_url, timeout=5.0)
            qs = {
                "symbol": symbol,
                "period": period,
                "bars": str(bars),
                "bins": str(bins),
                "include_series": "1" if include_series else "0",
            }
            if start_date:
                qs["start_date"] = str(start_date)
            if end_date:
                qs["end_date"] = str(end_date)
            if at_time:
                qs["at"] = str(at_time)
            if at_index is not None:
                qs["at_index"] = str(at_index)
            return client.call("kline-board?" + urlencode(qs))
        except (CliError, OSError):
            from . import db, kline_board
            db.initialize()
            return kline_board.get_kline_board_payload(
                symbol=symbol,
                period=period,
                bars=bars,
                start_date=start_date,
                end_date=end_date,
                at_time=at_time,
                at_index=at_index,
                bins=bins,
                include_series=include_series,
            )

    if action == "chip":
        req_body: dict = {
            "symbol": symbol,
            "period": period,
            "bars": bars,
            "bins": bins,
            "include_series": False,
        }
        if start_date:
            req_body["start_date"] = start_date
        if end_date:
            req_body["end_date"] = end_date
        if at_time:
            req_body["at_time"] = at_time
        if at_index is not None:
            req_body["at_index"] = int(at_index)
        try:
            client = Client(explicit_url, timeout=5.0)
            return client.call("kline-board/chip-profile", req_body)
        except (CliError, OSError):
            from . import db, kline_board
            db.initialize()
            return kline_board.compute_chip_profile_request(req_body)

    raise CliError(f"未知 kline-board 子命令: {action}")


def _load_target_analysis_operator(pillar: str):
    import importlib.util
    from . import local_skills

    slug_map = {
        "stock": ("da-stock-target-analysis", "stock_target_ops.py"),
        "etf": ("da-etf-target-analysis", "etf_target_ops.py"),
        "bond": ("da-bond-target-analysis", "bond_target_ops.py"),
    }
    if pillar not in slug_map:
        raise CliError(f"不支持的标的分析板块: {pillar!r}（仅支持 stock / etf / bond）")
    slug, op_filename = slug_map[pillar]
    repo_root = Path(__file__).resolve().parents[1]
    candidates = [
        repo_root / "CLI" / "skills" / "data_analysis" / slug / "operators" / op_filename,
        local_skills.official_domain_root() / local_skills.ensure_domain_suffix(slug, local_skills.OFFICIAL_DOMAIN) / "operators" / op_filename,
        repo_root / "skills" / "official" / f"{slug}-official" / "operators" / op_filename,
    ]
    op_path = next((p for p in candidates if p.is_file()), None)
    if op_path is None:
        raise CliError(f"未找到 {slug} 的 L2 算子文件 {op_filename}")
    mod_name = f"_rooftop_target_ops_{pillar}"
    spec = importlib.util.spec_from_file_location(mod_name, str(op_path))
    if spec is None or spec.loader is None:
        raise CliError(f"无法加载算子模块: {op_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def target_analysis_action(args):
    pillar = str(args.pillar or "").strip().lower()
    mod = _load_target_analysis_operator(pillar)
    action = str(getattr(args, "action", None) or "overview").strip().lower()
    refresh = bool(getattr(args, "refresh", False))
    top = int(getattr(args, "top", 20) or 20)
    symbol = str(getattr(args, "symbol", "") or "").strip()

    if pillar == "stock":
        return mod.dispatch_stock_target_analysis(
            action=action,
            industry=str(getattr(args, "industry", "") or ""),
            query=str(getattr(args, "query", "") or ""),
            sort_by=str(getattr(args, "sort_by", "composite") or "composite"),
            symbol=symbol,
            top=top,
            refresh=refresh,
        )
    if pillar == "etf":
        return mod.dispatch_etf_target_analysis(
            action=action,
            track=str(getattr(args, "track", "") or ""),
            query=str(getattr(args, "query", "") or ""),
            sort_by=str(getattr(args, "sort_by", "composite") or "composite"),
            symbol=symbol,
            top=top,
            refresh=refresh,
        )
    if pillar == "bond":
        return mod.dispatch_bond_target_analysis(
            action=action,
            symbol=symbol,
            pure_rate_only=bool(getattr(args, "pure_rate_only", False)),
            sort_by=str(getattr(args, "sort_by", "composite") or "composite"),
            top=top,
            refresh=refresh,
        )
    raise CliError(f"未知 target-analysis 板块: {pillar}")


def unified_tool_action(group: str, args, explicit_url: str | None = None):
    from . import unified_tools

    endpoint_map = {
        "quant": ("tools/quant-lab", unified_tools.dispatch_quant_lab),
        "event-forecast": ("tools/event-forecast", unified_tools.dispatch_event_forecast),
        "finance-library": ("tools/finance-library", unified_tools.dispatch_finance_library),
    }
    api_path, local_fn = endpoint_map[group]
    payload = _load_inline_params(args)
    payload["operation"] = args.action

    for attr, dest in (
        ("symbol", "symbol"),
        ("symbols", "symbols"),
        ("period", "period"),
        ("period_type", "period_type"),
        ("metrics", "metrics"),
        ("basis", "basis"),
        ("doc_token", "doc_token"),
        ("section", "section"),
        ("max_chars", "max_chars"),
        ("institutions", "institutions"),
        ("industry", "industry"),
        ("series_id", "series_id"),
        ("freq", "freq"),
        ("from_val", "from"),
        ("to_val", "to"),
        ("page", "page"),
        ("top_k", "top_k"),
        ("target", "target"),
        ("uid", "uid"),
        ("name", "name"),
        ("title", "title"),
        ("path", "path"),
        ("content", "content"),
        ("category", "category"),
        ("query", "query"),
        ("mode", "mode"),
        ("topic", "topic"),
        ("id", "id"),
        ("item_id", "item_id"),
        ("graph_id", "graph_id"),
        ("case", "case"),
        ("prompt", "prompt"),
        ("creator", "creator"),
        ("lang", "lang"),
        ("sandbox", "sandbox"),
        ("limit", "limit"),
    ):
        val = getattr(args, attr, None)
        if val is not None and dest not in payload:
            payload[dest] = val
    if getattr(args, "wait", False):
        payload["wait"] = True

    # For local filesystem targets in skill_inspect, resolve relative to caller's CWD first
    if group == "quant" and args.action == "skill_inspect" and payload.get("target"):
        p_cand = Path(str(payload["target"])).expanduser()
        if p_cand.exists():
            payload["target"] = str(p_cand.resolve())

    try:
        client = Client(explicit_url, timeout=120)
        return client.call(api_path, payload)
    except (CliError, OSError) as exc:
        # Offline fallback for local operations when sidecar is not running
        if explicit_url:
            raise
        try:
            from . import db
            db.initialize()
            return local_fn(payload)
        except Exception:
            raise exc


def watch_action(args, client=None):
    from .superagent_skills import email_notify_action, market_watch_snapshot
    if args.action == "snapshot":
        symbols = [s.strip() for s in args.symbols.split(",") if s.strip()] if getattr(args, "symbols", None) else None
        include_rankings = bool(getattr(args, "rankings", False) or getattr(args, "category", None))
        threshold = float(getattr(args, "threshold", 2.0) or 2.0)
        if client is not None:
            params = {"threshold_pct": threshold}
            if symbols:
                params["symbols"] = ",".join(symbols)
            if getattr(args, "category", None):
                params["category"] = args.category
            if include_rankings:
                params["include_rankings"] = "1"
            try:
                return client.call("market-watch?" + urlencode(params))
            except (CliError, OSError):
                pass
        return market_watch_snapshot(
            symbols=symbols,
            category=getattr(args, "category", None),
            include_rankings=include_rankings,
            threshold_pct=threshold,
        )
    if args.action == "alerts":
        send_now = bool(getattr(args, "send", False))
        if send_now:
            require_yes(args)
        if client is not None:
            try:
                return client.call("mail-notify", {"action": "alert_cycle", "send_now": send_now})
            except (CliError, OSError):
                pass
        return email_notify_action(action="alert_cycle", send_now=send_now)
    raise CliError(f"未知 watch 子命令: {args.action}")


def mail_action(args, client=None):
    from .superagent_skills import email_notify_action
    action = args.action
    if action == "status":
        if client is not None:
            try:
                return client.call("mail-notify?" + urlencode({"action": "status"}))
            except (CliError, OSError):
                pass
        return email_notify_action(action="status")
    require_yes(args)
    send_now = not bool(getattr(args, "queue_only", False))
    if action == "send":
        payload = {
            "action": "send",
            "subject": args.subject,
            "body": args.body,
            "dedupe_key": getattr(args, "dedupe_key", None),
            "send_now": send_now,
        }
        if client is not None:
            try:
                return client.call("mail-notify", payload)
            except (CliError, OSError):
                pass
        return email_notify_action(**payload)
    if action == "digest":
        symbols = [s.strip() for s in args.symbols.split(",") if s.strip()] if getattr(args, "symbols", None) else None
        payload = {
            "action": "market_digest",
            "symbols": symbols,
            "send_now": send_now,
        }
        if client is not None:
            try:
                return client.call("mail-notify", payload)
            except (CliError, OSError):
                pass
        return email_notify_action(**payload)
    if action == "flush":
        if client is not None:
            try:
                return client.call("mail-notify", {"action": "flush", "send_now": True})
            except (CliError, OSError):
                pass
        return email_notify_action(action="flush", send_now=True)
    raise CliError(f"未知 mail 子命令: {action}")


def research_action(args, client):
    if args.group == "cases":
        if args.action == "list":
            return {"cases": client.call("historical-cases")}
        if args.action in ("show", "summary"):
            value = client.call("historical-cases?" + urlencode({"case": args.case}))
            if args.action == "show":
                return value
            run = value.get("run") or {}
            report = run.get("report") or {}
            return {
                "case_key": args.case,
                "run_id": value.get("run_id"),
                "status": run.get("status"),
                "cutoff": value["manifest"]["cutoff"],
                "end": value["manifest"]["end"],
                "report": {
                    "summary": report.get("summary"),
                    "forecasts": report.get("forecasts", []),
                    "sections": [{k: s.get(k) for k in ("title", "text")} for s in report.get("sections", [])],
                },
                "evaluation": value.get("evaluation"),
                "sources": [
                    {
                        "id": i + 1,
                        "ref": s.get("source_url") or "trad://source-documents/" + str(s["document_id"]),
                        "kind": "historical_case_source",
                        "title": s["title"],
                        "as_of": s.get("published_at"),
                        "facts": {"excerpt": s.get("excerpt", "")},
                    }
                    for i, s in enumerate(value["manifest"]["primary_sources"])
                ],
            }
        require_yes(args)
        return client.call("historical-cases/" + args.action, {"case": args.case})
    if args.group == "research":
        if not 1 <= len(args.query.strip()) <= 6000:
            raise CliError("query 长度需为 1–6000 字符")
        return client.call("research/context?" + urlencode({"q": args.query}))
    if args.group == "sources":
        if args.action == "list":
            return client.call("source-watchlist")
        if args.run:
            require_yes(args)
            return client.call("source-latency", {"region": args.region})
        return client.call("source-latency")
    if args.group == "models":
        return client.call("model-routes")
    if args.action == "graphs":
        return client.call("event-graphs")
    if args.action in ("list", "show"):
        return client.call("event-simulation" + ("?" + urlencode({"id": args.id}) if args.action == "show" else ""))
    if args.action == "run":
        require_yes(args)
    return client.call("event-simulation/" + args.action, read_config(args.config))


def parser():
    from .unified_tools import (
        EVENT_FORECAST_OPERATIONS,
        FINANCE_LIBRARY_OPERATIONS,
        QUANT_LAB_OPERATIONS,
    )

    p = argparse.ArgumentParser(
        prog="rooftop-lab",
        description="RoofTop Lab CLI：复用本机 Sidecar 服务与离线引擎，不直接发起任何实盘交易",
    )
    p.add_argument(
        "--url",
        default=None,
        help="本机 HTTP Sidecar 地址（默认读取 ROOFTOP_LAB_URL，或自动探测 127.0.0.1:18765 / 8765）",
    )
    p.add_argument("--json", action="store_true", help="完整机器可读结果；应放在子命令前")
    groups = p.add_subparsers(dest="group", required=True)

    # 1. data
    d = groups.add_parser("data", help="数据状态、更新和补缺").add_subparsers(dest="action", required=True)
    d.add_parser("status")
    d.add_parser("coverage")
    d.add_parser("job").add_argument("id")
    for command in ("update", "repair"):
        q = d.add_parser(command)
        q.add_argument("--region", choices=["domestic", "overseas", "all"], default="domestic", help="接口访问分组，默认境内")
        if command == "update":
            q.add_argument("--scope", choices=["watchlist", "pool", "history"], default="watchlist")
        else:
            q.add_argument("--symbols", help="完整研究池代码，逗号分隔；省略表示整个研究池")
        q.add_argument("--yes", action="store_true")
        q.add_argument("--wait", action="store_true")
        q.add_argument("--timeout", type=positive_seconds, default=600)
    q = d.add_parser("cancel")
    q.add_argument("id")
    q.add_argument("--yes", action="store_true")
    q = d.add_parser("settings")
    q.add_argument("--network", choices=["on", "off"])
    q.add_argument("--workers", type=int, choices=range(1, 65), metavar="1..64")
    q.add_argument("--yes", action="store_true")

    # 2. backtest
    b = groups.add_parser("backtest", help="配置、预检、运行和结果").add_subparsers(dest="action", required=True)
    b.add_parser("methods")
    b.add_parser("list")
    b.add_parser("show").add_argument("id")
    q = b.add_parser("study", help="A股 ETF 三风格组合研究；--run才运行，使用该引擎前复权口径")
    q.add_argument("--run", action="store_true")
    q.add_argument("--experiment", type=int)
    q.add_argument("--cash", type=positive_seconds, default=9000)
    q.add_argument("--candidates", type=int, choices=range(1, 25), default=1, metavar="1..24")
    b.add_parser("study-job").add_argument("id")
    q = b.add_parser("init")
    q.add_argument("--method", default="ma_trend_20_60")
    q.add_argument("--symbols", required=True)
    q.add_argument("--start", required=True)
    q.add_argument("--end", required=True)
    q.add_argument("--cash", type=positive_seconds, default=9000)
    q.add_argument("--name")
    q.add_argument("--interval", choices=["1d", "1m", "5m", "15m", "30m", "60m"], default="1d")
    q.add_argument("--validation", choices=["none", "holdout", "walk_forward"], default="holdout")
    q.add_argument("--output", required=True)
    q = b.add_parser("export")
    q.add_argument("--template", required=True)
    q.add_argument("--revision", type=int)
    q.add_argument("--output", required=True)
    for command in ("check", "run"):
        q = b.add_parser(command)
        q.add_argument("config")
        q.add_argument("--request-key")
        if command == "run":
            q.add_argument("--wait", action="store_true")
            q.add_argument("--timeout", type=positive_seconds, default=600)

    # 3. skills
    s = groups.add_parser("skills", help="列出内置与私人策略 skill").add_subparsers(dest="action", required=True)
    s.add_parser("list")
    s.add_parser("sync", help="为已保存的私人策略生成 skill，不运行策略")
    s.add_parser("read").add_argument("name")

    # 4. tutorial (Heterogeneous chaptered tutorial)
    tut = groups.add_parser("tutorial", help="RoofTop Lab 交互式异构分章教程（离线与在线均可用）").add_subparsers(
        dest="action",
        required=True,
    )
    tut.add_parser("list", help="列出全部教程章节与异构结构")
    q = tut.add_parser("show", help="阅读指定章节（支持编号如 1 / 01、slug 或标题关键词）")
    q.add_argument("chapter", nargs="?", default="overview", help="章节编号、slug 或关键词（默认 overview）")
    q = tut.add_parser("search", help="跨章节全文检索教程问答片段")
    q.add_argument("-q", "--query", dest="query", help="检索关键词")
    q.add_argument("query_pos", nargs="?", default="", help="可选位置检索词")
    q.add_argument("--limit", type=int, default=8, help="最大返回条数")

    # 5. skill-graph (Pure-SVG heterogeneous skill visualizer)
    sg = groups.add_parser("skill-graph", help="检测异构 Skill 拓扑并生成纯 SVG 1.1 结构图").add_subparsers(
        dest="action",
        required=True,
    )
    for act in ("inspect", "render"):
        q = sg.add_parser(act, help="检查 Skill 目录/文件或 ID；仅当异构结构时输出纯 SVG 文件路径与 Markdown 内嵌代码")
        q.add_argument("target", help="Skill ID / 名称，或任意本地 SKILL.md / 子文件 / 目录路径")

    # 5b. kline-board (Fixed multi-granularity K-Line Board & causal point-in-time Chip Distribution)
    kb = groups.add_parser(
        "kline-board",
        help="固定 K 线看板：多粒度 K 线（1m..1y）、纵轴价格对齐与因果时点筹码分布（离线与在线均可用）",
    ).add_subparsers(dest="action", required=True)
    q = kb.add_parser("symbols", help="列出看板、持仓与研究池全部可用标的及支持周期")
    q.add_argument("--category", help="按分组/市场/资产类型过滤（如 market_board, portfolio, watchlist, CN, HK, US, CRYPTO）")
    q.add_argument("-q", "--query", dest="query", help="按代码或名称关键词过滤")
    q.add_argument("--limit", type=int, default=200, help="最大返回条数")

    for act, help_txt in (
        ("show", "读取指定标的与周期的 K 线看板、纵轴对齐范围及对应时点筹码分布"),
        ("chip", "计算指定标的在任意历史时点或索引处的因果换手衰减筹码分布"),
    ):
        q = kb.add_parser(act, help=help_txt)
        q.add_argument("symbol_pos", nargs="?", default="", help="可选位置参数：标的代码或名称")
        q.add_argument("--symbol", help="标的代码或名称（如 000001.SH, HKI.HSI, USI.IXIC, 600519）")
        q.add_argument(
            "--period",
            default="1d",
            choices=["time", "5d", "1m", "5m", "15m", "30m", "60m", "120m", "1d", "1w", "1mo", "1q", "1y"],
            help="K 线时间粒度（默认 1d，支持分钟级 1m..120m 至年线 1y）",
        )
        q.add_argument("--bars", type=int, default=120, help="可视窗口 K 线根数（默认 120）")
        q.add_argument("--start", help="可视窗口起始时间/日期（如 2025-01-01）")
        q.add_argument("--end", help="可视窗口截止时间/日期（如 2026-12-11）")
        q.add_argument("--at", help="筹码分布对应的目标历史时刻（如 2026-08-05 或 2026-08-05T14:30）")
        q.add_argument("--at-index", dest="at_index", type=int, help="筹码分布对应的全序列索引（支持负数如 -1）")
        q.add_argument("--bins", type=int, default=96, help="筹码价格轴分箱数（默认 96）")
        if act == "show":
            q.add_argument("--no-series", dest="no_series", action="store_true", help="仅返回坐标轴与筹码摘要，省略 K 线明细数组")

    q = kb.add_parser("url", help="生成在 RoofTop Lab 打开指定标的与周期 K 线看板的深链接")
    q.add_argument("symbol_pos", nargs="?", default="", help="可选位置参数：标的代码或名称")
    q.add_argument("--symbol", help="标的代码或名称")
    q.add_argument(
        "--period",
        default="1d",
        choices=["time", "5d", "1m", "5m", "15m", "30m", "60m", "120m", "1d", "1w", "1mo", "1q", "1y"],
        help="K 线时间粒度（默认 1d）",
    )
    q.add_argument("--view", choices=["marketquote", "overview"], default="marketquote", help="目标界面视图（默认独立K线看板 marketquote）")

    # 6. Unified Tool 1: quant
    qt = groups.add_parser("quant", help="工具 1：因子、策略挖掘、Skill 管理、回测与盯盘组合")
    qt.add_argument("action", choices=QUANT_LAB_OPERATIONS, help="quant-lab 操作名")
    qt.add_argument("--params", help="JSON 参数对象字符串")
    qt.add_argument("--config", help="JSON 配置文件路径")
    qt.add_argument("--symbol", help="单标的代码")
    qt.add_argument("--symbols", help="多标的代码，逗号分隔")
    qt.add_argument("--period", help="K 线周期（如 1d, 1w, 60m, minutes）")
    qt.add_argument("--target", help="Skill ID / 名称或本地文件/目录路径")
    qt.add_argument("--uid", help="Skill UID")
    qt.add_argument("--name", help="Skill 名称")
    qt.add_argument("--title", help="Skill 标题")
    qt.add_argument("--path", help="Skill 内相对节点路径（默认 SKILL.md）")
    qt.add_argument("--content", help="保存的文本内容")
    qt.add_argument("--category", help="分类过滤")
    qt.add_argument("--query", "-q", dest="query", help="检索词")
    qt.add_argument("--id", help="条目或任务 ID")
    qt.add_argument("--item-id", dest="item_id", help="因子&策略市场条目 ID")
    qt.add_argument("--sandbox", help="回测沙箱类型（strategy_skill, factor_skill, data_analysis_skill, factor）")
    qt.add_argument("--wait", action="store_true", help="等待回测任务完成")

    # 7. Unified Tool 2: event-forecast
    ef = groups.add_parser("event-forecast", help="工具 2：事件因果图谱、多角色情景推演与固定截止日历史案例")
    ef.add_argument("action", choices=EVENT_FORECAST_OPERATIONS, help="event-forecast 操作名")
    ef.add_argument("--params", help="JSON 参数对象字符串")
    ef.add_argument("--config", help="JSON 配置文件路径")
    ef.add_argument("--graph-id", dest="graph_id", type=int, help="事件图谱 ID")
    ef.add_argument("--id", help="推演任务或图谱 ID")
    ef.add_argument("--case", help="历史案例标识（ai_2026 或 iran_2026）")
    ef.add_argument("--prompt", help="构建事件图谱的研究命题描述")
    ef.add_argument("--lang", choices=["zh", "en"], default="zh", help="输出语言")

    # 8. Unified Tool 3: finance-library
    fl = groups.add_parser("finance-library", help="工具 3：财经资料库、全球财报、机构研报与配额查询")
    fl.add_argument("action", choices=FINANCE_LIBRARY_OPERATIONS, help="finance-library 操作名")
    fl.add_argument("--params", help="JSON 参数对象字符串")
    fl.add_argument("--symbol", help="单标的代码（用于 filing_*）")
    fl.add_argument("--period", help="目标报告期（如 2026Q2, 2025FY）")
    fl.add_argument("--period-type", dest="period_type", choices=["annual", "quarterly", "all"], help="财报周期过滤")
    fl.add_argument("--metrics", help="逗号分隔财务指标名（最多 8 个）")
    fl.add_argument("--basis", choices=["calendar", "fiscal"], help="财年/日历口径")
    fl.add_argument("--doc-token", dest="doc_token", help="单文档读取令牌")
    fl.add_argument("--section", help="章节名称")
    fl.add_argument("--max-chars", dest="max_chars", type=int, help="最大返回字符数")
    fl.add_argument("--institutions", help="逗号分隔机构列表")
    fl.add_argument("--industry", help="行业过滤")
    fl.add_argument("--series-id", dest="series_id", help="单条机构指标序列 ID")
    fl.add_argument("--freq", help="序列频率 D|W|M|Q|Y")
    fl.add_argument("--from", dest="from_val", help="起始周期或日期")
    fl.add_argument("--to", dest="to_val", help="截止周期或日期")
    fl.add_argument("--page", type=int, help="页码（1..3）")
    fl.add_argument("--top-k", dest="top_k", type=int, help="语义检索 Top-K")
    fl.add_argument("--query", "-q", dest="query", help="检索关键词")
    fl.add_argument("--mode", choices=["exact", "semantic", "summary", "key_tables", "section"], default=None, help="检索或阅读模式")
    fl.add_argument("--topic", help="主题聚类或共识研究主题")
    fl.add_argument("--id", type=int, help="资料文档数字 ID")
    fl.add_argument("--creator", help="创作者/来源名称过滤")
    fl.add_argument("--limit", type=int, default=None, help="返回条数上限")

    # 8b. Unified Filings & Institutional Research CLI v1.0 command groups
    groups.add_parser("filing", help="上市公司财报查询 (list|summary|metrics|section|search)")
    groups.add_parser("series", help="机构景气/高频指标序列查询 (search|get)")
    groups.add_parser("consensus", help="机构共识观点时间线查询 (timeline)")
    groups.add_parser("quota", help="账号与设备共享配额查询 (status)")

    # Legacy granular subcommands preserved for 100% compatibility (`research` also supports v1.0 `search`/`read`)
    r = groups.add_parser("research", help="机构研报检索/阅读 (search|read) 及本地研究上下文 (context)").add_subparsers(dest="action", required=True)
    r.add_parser("context").add_argument("--query", required=True)
    r.add_parser("search", help="检索券商与机构研报（v1.0 CLI）")
    r.add_parser("read", help="按 doc_token 节选阅读单篇研报（v1.0 CLI）")
    s2 = groups.add_parser("sources", help="自选信源与延迟").add_subparsers(dest="action", required=True)
    s2.add_parser("list")
    q = s2.add_parser("latency")
    q.add_argument("--run", action="store_true")
    q.add_argument("--region", choices=["domestic", "overseas"], default="domestic")
    q.add_argument("--yes", action="store_true")
    e = groups.add_parser("events", help="事件图和多角色模拟").add_subparsers(dest="action", required=True)
    e.add_parser("graphs")
    e.add_parser("list")
    e.add_parser("show").add_argument("id")
    for action in ("preview", "run"):
        q = e.add_parser(action)
        q.add_argument("config")
        if action == "run":
            q.add_argument("--yes", action="store_true")
    m = groups.add_parser("models", help="模型配置状态，不返回密钥").add_subparsers(dest="action", required=True)
    m.add_parser("status")
    h = groups.add_parser("cases", help="固定信息截止日的历史事件测试").add_subparsers(dest="action", required=True)
    h.add_parser("list")
    for action in ("show", "summary", "prepare", "run", "evaluate"):
        q = h.add_parser(action)
        q.add_argument("case", choices=["ai_2026", "iran_2026"])
        if action not in ("show", "summary"):
            q.add_argument("--yes", action="store_true")
    g = groups.add_parser("platform", help="跨 Agent 能力目录").add_subparsers(dest="action", required=True)
    g.add_parser("capabilities")
    w = groups.add_parser("watch", help="实时盯盘、国债利差、持仓纪律线与标的排名监控").add_subparsers(dest="action", required=True)
    q = w.add_parser("snapshot", help="获取实时行情、中美国债收益率利差、持仓纪律与异动快照")
    q.add_argument("--symbols", help="重点监控代码，逗号分隔，例如 510300,600036,CNGB.10Y")
    q.add_argument("--category", choices=["bond_fund", "etf", "stock", "bond", "all"], help="可选加载投资标的排名板块")
    q.add_argument("--rankings", action="store_true", help="包含投资标的分析排名摘要")
    q.add_argument("--threshold", type=positive_seconds, default=2.0, help="盘中涨跌幅异动阈值百分比，默认 2.0")
    q = w.add_parser("alerts", help="执行持仓纪律线与策略复核提醒扫描")
    q.add_argument("--send", action="store_true", help="立即通过 SMTP 发送待发提醒邮件")
    q.add_argument("--yes", action="store_true")
    ml = groups.add_parser("mail", help="邮件通知状态、自定义提醒、盯盘简报与队列发送").add_subparsers(dest="action", required=True)
    ml.add_parser("status", help="查看 SMTP 配置状态与发件箱队列")
    q = ml.add_parser("send", help="排队或立即发送邮件提醒")
    q.add_argument("--subject", required=True, help="邮件标题")
    q.add_argument("--body", required=True, help="邮件正文")
    q.add_argument("--dedupe-key", dest="dedupe_key", help="可选幂等去重键；省略时自动带时间戳")
    q.add_argument("--queue-only", dest="queue_only", action="store_true", help="仅写入发件箱队列，不立即触发 SMTP 发送")
    q.add_argument("--yes", action="store_true")
    q = ml.add_parser("digest", help="生成实时盯盘+国债利差+持仓纪律简报并发送邮件")
    q.add_argument("--symbols", help="简报重点包含的标的代码，逗号分隔")
    q.add_argument("--queue-only", dest="queue_only", action="store_true", help="仅写入发件箱队列，不立即触发 SMTP 发送")
    q.add_argument("--yes", action="store_true")
    q = ml.add_parser("flush", help="立即发送发件箱中所有待发送邮件")
    q.add_argument("--yes", action="store_true")

    # 9. target-analysis / targets (3 L0/L1/L2 heterogeneous Data Analysis Skills: stock / etf / bond)
    ta = groups.add_parser(
        "target-analysis",
        aliases=["targets"],
        help="投资标的三大异构数据分析 Skill 算子直调（stock 个股五步选股 | etf 赛道七维优选 | bond 国债利率与底层穿透）",
    ).add_subparsers(dest="pillar", required=True)

    ta_stock = ta.add_parser("stock", help="A股个股五步选股与深度诊断 (da-stock-target-analysis)")
    ta_stock.add_argument(
        "action",
        nargs="?",
        default="overview",
        choices=["overview", "industries", "rank", "diagnose"],
        help="动作：overview | industries | rank | diagnose",
    )
    ta_stock.add_argument("--industry", default="", help="按一级行业 ID 或名称关键词过滤")
    ta_stock.add_argument("-q", "--query", dest="query", default="", help="按股票代码、名称或选股结论搜索")
    ta_stock.add_argument(
        "--sort-by",
        dest="sort_by",
        default="composite",
        help="排序维度：composite | profitability | safety | valuation | return_risk | roe | deduct_yoy | return_60d | sharpe | max_drawdown",
    )
    ta_stock.add_argument("--symbol", default="", help="单股深度诊断代码或名称（如 600519.SH / 600519）")
    ta_stock.add_argument("--top", type=int, default=20, help="返回条数上限（默认 20）")
    ta_stock.add_argument("--refresh", action="store_true", help="强制向数据后端刷新缓存")

    ta_etf = ta.add_parser("etf", help="A股ETF赛道景气度与七维优选 (da-etf-target-analysis)")
    ta_etf.add_argument(
        "action",
        nargs="?",
        default="overview",
        choices=["overview", "tracks", "rotation", "rank", "diagnose"],
        help="动作：overview | tracks | rotation | rank | diagnose",
    )
    ta_etf.add_argument("--track", default="", help="按赛道 ID 或赛道名称关键词过滤")
    ta_etf.add_argument("-q", "--query", dest="query", default="", help="按 ETF 代码、名称或赛道关键词搜索")
    ta_etf.add_argument(
        "--sort-by",
        dest="sort_by",
        default="composite",
        help="7 维排序：composite | return_20d | return_60d | return_1y | sharpe | amount_20d | max_drawdown",
    )
    ta_etf.add_argument("--symbol", default="", help="单只 ETF 诊断代码或名称（如 512800 / SHSE.512800）")
    ta_etf.add_argument("--top", type=int, default=20, help="返回条数上限（默认 20）")
    ta_etf.add_argument("--refresh", action="store_true", help="强制向数据后端刷新缓存")

    ta_bond = ta.add_parser("bond", help="债基与固收利率期限结构及底层穿透 (da-bond-target-analysis)")
    ta_bond.add_argument(
        "action",
        nargs="?",
        default="overview",
        choices=["overview", "rates", "rank", "penetrate"],
        help="动作：overview | rates | rank | penetrate",
    )
    ta_bond.add_argument("--symbol", default="", help="单只债基或国债 ETF 穿透代码/名称（如 FUND.013138 / 511260）")
    ta_bond.add_argument("--pure-rate-only", dest="pure_rate_only", action="store_true", help="仅保留零次级永续债、零次级贷、零含权纯利率底仓")
    ta_bond.add_argument(
        "--sort-by",
        dest="sort_by",
        default="composite",
        help="排序维度：composite | return_1y | sharpe | calmar | max_drawdown | duration | credit_penetration",
    )
    ta_bond.add_argument("--top", type=int, default=20, help="返回条数上限（默认 20）")
    ta_bond.add_argument("--refresh", action="store_true", help="强制向数据后端刷新缓存")
    return p


def brief(value):
    if isinstance(value, dict) and value.get("result") and isinstance(value["result"], dict):
        return {
            **{k: value.get(k) for k in ("id", "status", "error")},
            "metrics": value["result"].get("metrics"),
            "note": "完整成交、曲线和输入使用 --json backtest show 查看",
        }
    if isinstance(value, dict) and isinstance(value.get("chip_distribution"), dict) and "y_axis" in value:
        chip = dict(value["chip_distribution"])
        bins_list = chip.pop("bins", None)
        if isinstance(bins_list, list):
            chip["bin_count"] = len(bins_list)
        summary = {k: v for k, v in value.items() if k != "series"}
        summary["chip_distribution"] = chip
        if "series" in value and isinstance(value["series"], list):
            summary["returned_series_bars"] = len(value["series"])
        summary["note"] = "使用 --json kline-board 查看完整 K 线数组与逐价格分箱筹码密度"
        return summary
    return value


def _extract_filings_research_passthrough(argv: list[str]) -> list[str] | None:
    """Detect v1.0 `filing` / `research (search|read)` / `series` / `consensus` / `quota` invocations.

    Strips leading global `--url <val>` and `--json` flags so `rooftop-lab [--json] filing ...`
    delegates directly to `app.filings_research_cli.main` (preserving anti-scrape guards and exit codes).
    """
    idx = 0
    saw_json = False
    while idx < len(argv):
        tok = str(argv[idx] or "")
        if tok == "--json":
            saw_json = True
            idx += 1
        elif tok == "--url":
            idx += 2
        elif tok.startswith("--url="):
            idx += 1
        else:
            break
    if idx >= len(argv):
        return None
    group = str(argv[idx] or "").strip()
    rest = list(argv[idx:])
    if group in ("filing", "series", "consensus", "quota"):
        if saw_json and not any(t == "--format" or t.startswith("--format=") for t in rest):
            rest.insert(0, "--format=json")
        return rest
    if group == "research":
        # Keep legacy `research context` on app.cli; delegate `research search|read` and other v1.0 calls
        next_tok = str(rest[1] if len(rest) > 1 else "").strip()
        if next_tok == "context":
            return None
        if saw_json and not any(t == "--format" or t.startswith("--format=") for t in rest):
            rest.insert(0, "--format=json")
        return rest
    return None


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    passthrough = _extract_filings_research_passthrough(raw_argv)
    if passthrough is not None:
        from . import filings_research_cli
        return filings_research_cli.main(passthrough)

    args = parser().parse_args(raw_argv)
    try:
        if args.group == "skills":
            from .skill_catalogue import list_skills, read_skill, sync_saved
            value = (
                sync_saved(Client(args.url))
                if args.action == "sync"
                else read_skill(args.name)
                if args.action == "read"
                else list_skills()
            )
        elif args.group == "tutorial":
            value = tutorial_action(args, args.url)
        elif args.group == "skill-graph":
            value = skill_graph_action(args, args.url)
        elif args.group == "kline-board":
            value = kline_board_action(args, args.url)
        elif args.group in ("target-analysis", "targets"):
            value = target_analysis_action(args)
        elif args.group in ("quant", "event-forecast", "finance-library"):
            value = unified_tool_action(args.group, args, args.url)
        elif args.group == "platform":
            from .platform_gateway import capabilities
            value = capabilities()
        elif args.group == "watch":
            value = watch_action(args, Client(args.url, timeout=2))
        elif args.group == "mail":
            value = mail_action(args, Client(args.url, timeout=2))
        else:
            client = Client(args.url)
            value = (
                data_action(args, client)
                if args.group == "data"
                else backtest_action(args, client)
                if args.group == "backtest"
                else research_action(args, client)
            )
        print(json.dumps(value if args.json else brief(value), ensure_ascii=False, indent=2, allow_nan=False))
        status = (value.get("job") or value).get("status") if isinstance(value, dict) else None
        if status == "WAIT_TIMEOUT":
            return 3
        if (
            status in ("FAILED", "INTERRUPTED", "PARTIAL", "CANCELLED", "EMPTY")
            or (isinstance(value, dict) and (value.get("ready") is False or value.get("ok") is False))
        ):
            return 1
        return 0
    except (CliError, OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("已停止等待；后台任务未取消，用 data cancel 或任务查询继续处理。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
