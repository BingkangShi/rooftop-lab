"""Harness invokes the public RoofTop Lab CLI; no shell and no provider credentials in tools."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
READS = {
    "skills": {"list", "read"},
    "tutorial": {"list", "show", "search"},
    "skill-graph": {"inspect", "render"},
    "platform": {"capabilities"},
    "data": {"status", "coverage", "job"},
    "backtest": {"methods", "list", "show", "study", "study-job", "check"},
    "research": {"context"},
    "sources": {"list", "latency"},
    "events": {"graphs", "list", "show", "preview"},
    "models": {"status"},
    "cases": {"list", "show", "summary"},
    "watch": {"snapshot", "alerts"},
    "mail": {"status"},
    "quant": {
        "overview",
        "quotes",
        "kline",
        "catalog_list",
        "user_skills_list",
        "skill_inspect",
        "backtest_methods",
        "backtest_preflight",
        "backtest_status",
        "watch_list",
        "watch_snapshot",
        "portfolio_list",
    },
    "event-forecast": {
        "graphs_list",
        "graph_detail",
        "simulation_list",
        "simulation_show",
        "simulation_preview",
        "cases_list",
        "case_show",
        "case_summary",
    },
    "finance-library": {
        "search",
        "list_documents",
        "read_document",
        "creator_evidence",
        "research_context",
    },
}


def capabilities():
    return {
        "product": "RoofTop Lab",
        "protocol": "rooftop-lab-cli-v2",
        "entrypoint": ["python", "-m", "app.cli", "--json"],
        "launchers": {
            "posix": "CLI/rooftop-lab",
            "windows_cmd": "CLI/rooftop-lab.cmd",
            "windows_ps1": "CLI/rooftop-lab.ps1",
        },
        "skill_entry": "rooftop-platform",
        "tutorial_entry": "rooftop-lab-tutorial",
        "unified_tools": {
            "quant-lab": "POST /api/tools/quant-lab",
            "event-forecast": "POST /api/tools/event-forecast",
            "finance-library": "POST /api/tools/finance-library",
        },
        "reads": {k: sorted(v) for k, v in READS.items()},
        "workflows": {
            "data": "rooftop-data-update",
            "backtest": "rooftop-backtest",
            "research": "rooftop-research",
            "market_watch": "rooftop-market-watch",
            "email_notify": "rooftop-email-notify",
            "tutorial": "rooftop-lab-tutorial",
        },
        "superagent": {
            "presets": ["dsh-superagent-router", "dsh-superagent-worker"],
            "skills": {
                "market_watch": ["rooftop-market-watch", "dsh-superagent-market-watch"],
                "email_notify": ["rooftop-email-notify", "dsh-superagent-email-notify"],
            },
            "commands": {
                "tutorial": [
                    "python -m app.cli --json tutorial list",
                    "python -m app.cli --json tutorial show 01",
                    "python -m app.cli --json tutorial search --query <QUERY>",
                ],
                "skill_graph": [
                    "python -m app.cli --json skill-graph inspect <SKILL_ID_OR_PATH>",
                ],
                "market_watch": [
                    "python -m app.cli --json watch snapshot",
                    "python -m app.cli --json watch alerts",
                ],
                "email_notify": [
                    "python -m app.cli --json mail status",
                    "python -m app.cli --json mail send --subject <SUBJECT> --body <BODY> --yes",
                    "python -m app.cli --json mail digest --yes",
                    "python -m app.cli --json mail flush --yes",
                ],
            },
        },
        "execution": "DSH 插件界面、CLI 和 Coding Agent 共用本机 RoofTop Lab Sidecar 与主数据库",
        "writes": "下载、模拟运行、配置修改须由用户确认具体命令；查询不启动这些任务",
    }


def validate(argv):
    from .cli import parser
    if (
        not isinstance(argv, list)
        or not 2 <= len(argv) <= 30
        or any(not isinstance(x, str) or len(x) > 6000 or "\x00" in x for x in argv)
        or sum(map(len, argv)) > 12_000
        or argv[0].startswith("-")
    ):
        raise ValueError("CLI_ARGUMENTS_INVALID")
    if any(x == "--url" or x.startswith("--url=") for x in argv):
        raise ValueError("CLI_ENDPOINT_OVERRIDE_DENIED")
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        try:
            args = parser().parse_args(["--json", *argv])
        except SystemExit:
            raise ValueError("CLI_COMMAND_INVALID") from None
    readonly = (
        args.action in READS.get(args.group, set())
        and not getattr(args, "run", False)
        and not getattr(args, "send", False)
    )
    if readonly and getattr(args, "config", None):
        path = Path(args.config)
        path = (ROOT / path).resolve() if not path.is_absolute() else path.resolve()
        config_root = Path(os.environ.get("ARGUS_DATA_LAKE", ROOT / "data_lake")) / "user_configs"
        if not path.is_relative_to(config_root.resolve()) or path.suffix.lower() != ".json":
            raise ValueError("CLI_CONFIG_MUST_BE_IN_USER_CONFIGS")
    return readonly


def execute(argv):
    if not validate(argv):
        return {
            "status": "REQUIRES_CONFIRMATION",
            "argv": argv,
            "message": "尚未执行。请用户确认后在终端运行此命令，或使用界面对应操作。",
        }
    command = [sys.executable, "-m", "app.cli", "--json", *argv]
    result = subprocess.run(
        command,
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        timeout=90,
        shell=False,
        **__import__("app.platform_adapter", fromlist=["popen_background_kwargs"]).popen_background_kwargs(),
    )
    raw = result.stdout if result.stdout.strip() else result.stderr
    if len(raw.encode("utf-8")) > 250_000:
        return {"status": "RESULT_TOO_LARGE", "message": "结果超过工具读取上限，请按标的或任务编号缩小查询。"}
    try:
        value = json.loads(raw)
    except ValueError:
        raise RuntimeError("CLI_RESULT_INVALID") from None
    if result.returncode:
        return {
            "status": "CLI_FAILED",
            "exit_code": result.returncode,
            "result": value,
            "message": "命令未成功完成；读取失败原因，不把它当作已完成任务。",
        }
    return value
