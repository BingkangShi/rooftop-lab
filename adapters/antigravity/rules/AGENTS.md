# RoofTop Lab Agent Rules

When working on quantitative investment research, market quotes/K-lines, factor or strategy mining and backtesting, causal event forecasting, financial evidence verification, or inspecting/editing RoofTop Lab Skills:

1. Prefer calling the `rooftop-lab` MCP tools rather than improvising ad-hoc web scrapers:
   - `rooftop_quant_lab`: Market overview, real-time/historical quotes and K-lines, Factor & Strategy Market browsing and collection (`catalog_list`, `catalog_collect`), user/infra Skill inspection and authoring (`skill_inspect`, `skill_save`), factor/strategy/data-analysis sandbox backtesting (`backtest_methods`, `backtest_preflight`, `backtest_run`, `backtest_status`), trading-hours live watch alerts, and portfolio valuation.
   - `rooftop_event_forecast`: Causal event graph construction and lookup (`graphs_list`, `graph_detail`, `graph_build`), multi-role scenario game simulation (`simulation_preview`, `simulation_run`, `simulation_show`), and strict historical cutoff-date case backtesting (`cases_list`, `case_show`, `case_summary`, `case_evaluate`).
   - `rooftop_finance_library`: Broker research reports, corporate filings/announcements, macro dispatches, semantic scatter search, and creator video/article evidence retrieval (`search`, `list_documents`, `read_document`, `creator_evidence`, `research_context`, `sync_library`).
   - `rooftop_open_panel`: Open or switch the interactive RoofTop Lab 4-View Visual Extension UI (`overview` 总览, `strategy` 回测, `graphs` 事件预测, `reports` 财经资料库, `search` 查找, or `plugin-settings` 插件设置).

2. Heterogeneous Skill Visual Structure Contract (`rooftop-skill-visualizer`):
   - Whenever you view, inspect, create, or modify any Skill, inspect its structure via `rooftop_quant_lab` (`action: "skill_inspect"` or `"skill_save"`).
   - If `is_heterogeneous === true` (the skill contains more than a single `SKILL.md`, such as `manifest.json`, `chapters/*`, `subskills/*`, `references/*`, or `operators/*.py`), you MUST embed the generated pure SVG DAG diagram on its own paragraph in your Markdown reply using forward-slash paths (`![<name> 异构 Skill 结构图](<svg_path>)`), followed by a concise L0 -> L1 -> L2 layered topology summary.
   - If `is_heterogeneous === false` (a single-file `SKILL.md` skill), do NOT emit any SVG diagram or placeholder image link.

3. Analysis-only boundary: RoofTop Lab is strictly for investment research, factor/strategy backtesting, causal forecasting, and trading-hours discipline alerts; automatic live brokerage order execution is intentionally disabled.
