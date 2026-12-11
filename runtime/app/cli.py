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
    fl = groups.add_parser("finance-library", help="工具 3：财经资料库全文/向量语义检索、研报阅读与创作者证据")
    fl.add_argument("action", choices=FINANCE_LIBRARY_OPERATIONS, help="finance-library 操作名")
    fl.add_argument("--params", help="JSON 参数对象字符串")
    fl.add_argument("--query", "-q", dest="query", help="检索关键词")
    fl.add_argument("--mode", choices=["exact", "semantic"], default="exact", help="检索模式")
    fl.add_argument("--topic", help="主题聚类过滤")
    fl.add_argument("--id", type=int, help="资料文档数字 ID")
    fl.add_argument("--creator", help="创作者/来源名称过滤")
    fl.add_argument("--limit", type=int, default=30, help="返回条数上限")

    # Legacy granular subcommands preserved for 100% compatibility
    r = groups.add_parser("research", help="读取平台本地研究资料").add_subparsers(dest="action", required=True)
    r.add_parser("context").add_argument("--query", required=True)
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
    return p


def brief(value):
    if isinstance(value, dict) and value.get("result") and isinstance(value["result"], dict):
        return {
            **{k: value.get(k) for k in ("id", "status", "error")},
            "metrics": value["result"].get("metrics"),
            "note": "完整成交、曲线和输入使用 --json backtest show 查看",
        }
    return value


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = parser().parse_args(argv)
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
