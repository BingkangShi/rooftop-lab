# RoofTop Lab for Codex App

RoofTop Lab equips Codex with:

1. **Universal MCP Server (`mcp_servers.rooftop_lab`)**:
   - `rooftop_quant_lab`: Quotes, K-lines, Factor & Strategy Market collection, Skill inspection/saving with automatic heterogeneous Skill SVG DAG visualization, sandbox backtesting, and trading-hours watch alerts.
   - `rooftop_event_forecast`: Causal event graphs, multi-role scenario simulations, and strict historical cutoff case evaluation.
   - `rooftop_finance_library`: Research reports, corporate filings, semantic search, and creator video/article evidence.
   - `rooftop_open_panel`: Opens or queries the 5-view RoofTop Lab local visual dashboard (`http://127.0.0.1:18765`, supporting `overview`, `strategyrefs` / `market`, `strategy`, `graphs`, `reports`, `search`, and `plugin-settings`).
2. **Bundled Heterogeneous & Infra Skills (7 Skills)**:
   - `da-stock-target-analysis`, `da-etf-target-analysis`, `da-bond-target-analysis`, `rooftop-kline-board`, `rooftop-data-skill-tester`, `rooftop-skill-visualizer`, `rooftop-lab-tutorial`

## How to Open the RoofTop Lab UI in Codex (Right-Hand Side Panel)

RoofTop Lab opens in Codex's **right-hand side panel (In-App Browser / `@browser` `iab`)** rather than an inline chat bubble:

1. **Select/open a local workspace folder first** (clicking "立即试用 / Try Now" without an open workspace triggers Codex's *"无法加载工作空间设置"* notice).
2. **In chat, ask Codex to open RoofTop Lab** (e.g., *"请调用 rooftop_open_panel 打开 RoofTop Lab 总览"* or specify `因子&策略市场` / `回测` / `事件预测` / `财经资料库`). Codex calls `rooftop_open_panel` to ensure `:18765` is ready and immediately opens `http://127.0.0.1:18765/?view=<view>&agent_app=OpenAI+Codex` inside Codex's **right-hand In-App Browser side panel** (`visibility.set(true)`).
3. **Full-screen browser fallback**: You can also open `http://127.0.0.1:18765/?view=overview` directly (`http://127.0.0.1:18765/?mode=plugin-settings&view=userinfo` for account login).
