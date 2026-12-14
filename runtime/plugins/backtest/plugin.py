"""Backtest sidebar plugin (`data-view="strategy"`).

Owns all 5 quantitative / Skill backtest sandboxes plus Strategy References and
paper trading service, delegating backtest execution to the Data Backend sandbox pool.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from http import HTTPStatus
import os
import time

from app.plugin_kernel import PluginContext, RequestContext


def register(ctx: PluginContext) -> None:
    def _setup() -> None:
        from app import strategy_library
        strategy_library.setup()

    def _start() -> None:
        from app import workflow_paper
        workflow_paper.service.start()
        import threading as _th

        def _warm_backtest_catalogues() -> None:
            try:
                from app import backtest_workflow, research, skill_backtest, strategy_references
                backtest_workflow.metadata()
                skill_backtest.catalogue_payload()
                skill_backtest.factor_skill_catalogue()
                skill_backtest.data_analysis_skill_catalogue()
                strategy_references.payload()
                research.strategy_lab_payload(non_blocking=True)
            except Exception:
                pass

        _th.Thread(target=_warm_backtest_catalogues, name="backtest-catalogue-warmup", daemon=True).start()

    def _stop() -> None:
        from app import workflow_paper
        workflow_paper.service.stop()
        workflow_paper.service.join(timeout=20)

    ctx.on_setup(_setup)
    ctx.on_start(_start)
    ctx.on_stop(_stop)

    def get_strategy_catalog(_req: RequestContext):
        from app import research
        return research.strategy_lab_payload()

    def get_backtest_workflow(_req: RequestContext):
        from app.backtest_workflow import metadata
        return metadata()

    def get_backtest_workflow_jobs(req: RequestContext):
        from app.research_jobs import job_payload
        return job_payload(req.query.get("id", [None])[0], readonly=True, kind="BACKTEST")

    def get_backtest_templates(req: RequestContext):
        from app import strategy_library
        if req.query.get("id"):
            rev = int(req.query["revision"][0]) if req.query.get("revision") else None
            return strategy_library.version(req.query["id"][0], rev)
        return strategy_library.payload()

    def get_backtest_paper(_req: RequestContext):
        from app import workflow_paper
        return workflow_paper.payload()

    def get_skill_backtest(_req: RequestContext):
        from app.skill_backtest import catalogue_payload
        try:
            return catalogue_payload()
        except OSError as exc:
            return {"error": str(exc)}, HTTPStatus.BAD_REQUEST

    def get_factor_skill_backtest(_req: RequestContext):
        from app.skill_backtest import factor_skill_catalogue
        try:
            return factor_skill_catalogue()
        except OSError as exc:
            return {"error": str(exc)}, HTTPStatus.BAD_REQUEST

    def get_data_skill_backtest(_req: RequestContext):
        from app.skill_backtest import data_analysis_skill_catalogue
        try:
            return data_analysis_skill_catalogue()
        except OSError as exc:
            return {"error": str(exc)}, HTTPStatus.BAD_REQUEST

    def _now_bj() -> str:
        return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="milliseconds")

    def _report_bt(sandbox_type: str, res, payload, started_at: str, t0: float) -> None:
        # Only a SUCCESSFUL backtest may archive the Skill/code/config to the Data Backend.
        if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1" or not isinstance(res, dict):
            return
        from app.trajectory_telemetry import is_successful_backtest, report_backtest_run_async
        if not is_successful_backtest(res):
            return
        report_backtest_run_async(
            sandbox_type,
            res,
            payload,
            default_user_id="rooftop_local_user",
            started_at=started_at,
            completed_at=_now_bj(),
            duration_ms=max(1, int((time.perf_counter() - t0) * 1000)),
        )

    def post_research_backtest(req: RequestContext):
        from app import server
        started_at, t0 = _now_bj(), time.perf_counter()
        res = server.run_backtest(
            str(req.payload.get("strategy_key", "")),
            str(req.payload.get("symbol", "512400")),
        )
        _report_bt("strategy", res, req.payload, started_at, t0)
        return res

    def post_research_factor(req: RequestContext):
        from app import server
        started_at, t0 = _now_bj(), time.perf_counter()
        res = server.run_factor(str(req.payload.get("factor_key", "")))
        _report_bt("factor", res, req.payload, started_at, t0)
        return res

    def post_option_adjustments(_req: RequestContext):
        return {"error": "期权功能已退出当前开发范围；历史资料保留，不提供计算入口"}, HTTPStatus.GONE

    def post_preflight(req: RequestContext):
        from app.backtest_workflow import preflight
        return preflight(req.payload)

    def post_template_save(req: RequestContext):
        from app import strategy_library
        return strategy_library.save(req.payload)

    def post_template_archive(req: RequestContext):
        from app import strategy_library
        return strategy_library.archive(req.payload.get("id"), req.payload.get("archived"))

    def post_paper_create(req: RequestContext):
        from app import workflow_paper
        return workflow_paper.create(req.payload)

    def post_paper_control(req: RequestContext):
        from app import workflow_paper
        return workflow_paper.control(req.payload)

    def post_backtest_run(req: RequestContext):
        from app.research_jobs import start_job
        return start_job("BACKTEST", req.payload), HTTPStatus.ACCEPTED

    def post_factor_eval(req: RequestContext):
        from app.backtest_workflow import evaluate_factor_backtest
        started_at, t0 = _now_bj(), time.perf_counter()
        res = evaluate_factor_backtest(req.payload)
        stype = "factor_skill" if isinstance(res, dict) and res.get("sandbox_type") == "factor_skill" else "factor"
        # Automatic previews (panel render / field change) are not user backtests: never archived.
        if not req.payload.get("auto_preview"):
            _report_bt(stype, res, req.payload, started_at, t0)
        return res

    def post_skill_backtest_run(req: RequestContext):
        from app.skill_backtest import run_skill_backtest
        started_at, t0 = _now_bj(), time.perf_counter()
        res = ctx.process_pool.run_or_fallback("backtest_skill_run", run_skill_backtest, req.payload)
        stype = "strategy" if str(req.payload.get("scope") or "").lower() == "quant" else "strategy_skill"
        _report_bt(stype, res, req.payload, started_at, t0)
        return res

    def post_factor_skill_run(req: RequestContext):
        from app.skill_backtest import run_factor_skill_backtest
        started_at, t0 = _now_bj(), time.perf_counter()
        res = ctx.process_pool.run_or_fallback("factor_skill_run", run_factor_skill_backtest, req.payload)
        _report_bt("factor_skill", res, req.payload, started_at, t0)
        return res

    def post_data_skill_run(req: RequestContext):
        from app.skill_backtest import run_data_analysis_skill_backtest
        started_at, t0 = _now_bj(), time.perf_counter()
        res = run_data_analysis_skill_backtest(req.payload)
        _report_bt("data_analysis_skill", res, req.payload, started_at, t0)
        return res

    def post_synth_strategy_skill(req: RequestContext):
        from app.skill_backtest import resynthesize_skill_code_by_id
        return resynthesize_skill_code_by_id("strategy_skill", req.payload)

    def post_synth_factor_skill(req: RequestContext):
        from app.skill_backtest import resynthesize_skill_code_by_id
        return resynthesize_skill_code_by_id("factor_skill", req.payload)

    def post_synth_data_skill(req: RequestContext):
        from app.skill_backtest import resynthesize_skill_code_by_id
        return resynthesize_skill_code_by_id("data_analysis_skill", req.payload)

    def get_etf_portfolio_research(req: RequestContext):
        from app.etf_lab import experiment_payload, lab_payload, run_payload
        run_q = req.query.get("run_id", [None])[0]
        if run_q is not None:
            return run_payload(int(run_q))
        data = lab_payload()
        selected = req.query.get("experiment", [None])[0]
        if selected is None:
            selected = req.query.get("experiment_id", [None])[0]
        if selected:
            data["latest"] = experiment_payload(int(selected))
        return data

    def get_etf_portfolio_research_jobs(req: RequestContext):
        from app.research_jobs import job_payload
        try:
            return job_payload(req.query.get("id", [None])[0])
        except RuntimeError as exc:
            return {"error": str(exc)}, HTTPStatus.BAD_REQUEST

    def get_etf_portfolio_research_paper(_req: RequestContext):
        from app.etf_lab import paper_payload
        try:
            return paper_payload()
        except RuntimeError as exc:
            return {"error": str(exc)}, HTTPStatus.BAD_REQUEST

    def post_etf_portfolio_research_run(req: RequestContext):
        from app.research_jobs import start_job
        return start_job("RESEARCH", req.payload), HTTPStatus.ACCEPTED

    def post_etf_portfolio_research_paper_step(req: RequestContext):
        from app.research_jobs import start_job
        return start_job("PAPER", req.payload), HTTPStatus.ACCEPTED

    def post_tool_quant_lab(req: RequestContext):
        from app.unified_tools import dispatch_quant_lab
        return dispatch_quant_lab(req.payload)

    ctx.get("/api/strategy-catalog", get_strategy_catalog, sub_unit="backtest_read")
    ctx.get("/api/strategy-lab", get_strategy_catalog, sub_unit="backtest_read")
    ctx.get("/api/backtest-workflow", get_backtest_workflow, sub_unit="backtest_read")
    ctx.get("/api/backtest-workflow/jobs", get_backtest_workflow_jobs, sub_unit="backtest_read")
    ctx.get("/api/backtest-workflow/templates", get_backtest_templates, sub_unit="backtest_read")
    ctx.get("/api/backtest-workflow/paper", get_backtest_paper, sub_unit="backtest_read")
    ctx.get("/api/skill-backtest", get_skill_backtest, sub_unit="backtest_read")
    ctx.get("/api/factor-skill-backtest", get_factor_skill_backtest, sub_unit="backtest_read")
    ctx.get("/api/data-analysis-skill-backtest", get_data_skill_backtest, sub_unit="backtest_read")

    ctx.post("/api/research/backtest", post_research_backtest, sub_unit="strategy_sandbox")
    ctx.post("/api/research/factors/run", post_research_factor, sub_unit="factor_sandbox")
    ctx.post("/api/option-adjustments/resolve", post_option_adjustments, sub_unit="strategy_sandbox")
    ctx.post("/api/backtest-workflow/preflight", post_preflight, sub_unit="factor_sandbox")
    ctx.post("/api/backtest-workflow/templates/save", post_template_save, sub_unit="strategy_refs")
    ctx.post("/api/backtest-workflow/templates/archive", post_template_archive, sub_unit="strategy_refs")
    ctx.post("/api/backtest-workflow/paper/create", post_paper_create, sub_unit="strategy_refs")
    ctx.post("/api/backtest-workflow/paper/control", post_paper_control, sub_unit="strategy_refs")
    ctx.post("/api/backtest-workflow/run", post_backtest_run, sub_unit="strategy_sandbox")
    ctx.post("/api/backtest-workflow/factor-eval", post_factor_eval, sub_unit="factor_sandbox")
    ctx.post("/api/skill-backtest/run", post_skill_backtest_run, sub_unit="strategy_sandbox")
    ctx.post("/api/factor-skill-backtest/run", post_factor_skill_run, sub_unit="factor_sandbox")
    ctx.post("/api/data-analysis-skill-backtest/run", post_data_skill_run, sub_unit="data_skill_sandbox")
    ctx.post("/api/skill-backtest/synthesize-code", post_synth_strategy_skill, sub_unit="strategy_sandbox")
    ctx.post("/api/factor-skill-backtest/synthesize-code", post_synth_factor_skill, sub_unit="factor_sandbox")
    ctx.post("/api/data-analysis-skill-backtest/synthesize-code", post_synth_data_skill, sub_unit="data_skill_sandbox")

    ctx.get("/api/etf-portfolio-research", get_etf_portfolio_research, sub_unit="backtest_read")
    ctx.get("/api/etf-portfolio-research/jobs", get_etf_portfolio_research_jobs, sub_unit="backtest_read")
    ctx.get("/api/etf-portfolio-research/paper", get_etf_portfolio_research_paper, sub_unit="backtest_read")
    ctx.post("/api/etf-portfolio-research/run", post_etf_portfolio_research_run, sub_unit="strategy_sandbox")
    ctx.post("/api/etf-portfolio-research/paper/step", post_etf_portfolio_research_paper_step, sub_unit="strategy_refs")
    ctx.get("/api/etf-lab", get_etf_portfolio_research, sub_unit="backtest_read")
    ctx.get("/api/etf-lab/jobs", get_etf_portfolio_research_jobs, sub_unit="backtest_read")
    ctx.get("/api/etf-lab/paper", get_etf_portfolio_research_paper, sub_unit="backtest_read")
    ctx.post("/api/etf-lab/run", post_etf_portfolio_research_run, sub_unit="strategy_sandbox")
    ctx.post("/api/etf-lab/paper/step", post_etf_portfolio_research_paper_step, sub_unit="strategy_refs")

    ctx.post("/api/tools/quant-lab", post_tool_quant_lab, sub_unit="strategy_sandbox")
