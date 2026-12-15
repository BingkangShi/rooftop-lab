# RoofTop Lab Plugin for Google Antigravity

**RoofTop Lab** bundles quantitative factor & strategy mining/backtesting, causal event graph forecasting, financial evidence library search, heterogeneous Skill DAG visualization, and an interactive 5-view MCP App side panel into one native Antigravity plugin on **Windows** and **macOS** (reusing Antigravity's own configured LLM).

## Quick Install & Update
```bash
# Install for Antigravity only (Zero-VPN China mirror)
npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=antigravity

# Update anytime (or say "检查并更新 RoofTop Lab 插件" in chat)
npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update
```

## How to Open the UI
- Click **RoofTop Lab** in the global sidebar or the right-hand side pane `+` menu, or call `rooftop_open_panel(view="overview")` in chat to open the right-hand MCP App panel (`overview` / `market` / `strategy` / `graphs` / `reports` / `search` / `plugin-settings`).
- Full-screen browser fallback: `http://127.0.0.1:18765/?view=overview` (auto-bypasses proxy and auto-shifts port if `:18765` is busy).

## Included Components

- **MCP Server (`rooftop-lab`)**: Cross-platform Node.js supervisor (`mcp/rooftop-lab-mcp.mjs`) managing the local RoofTop Lab Python runtime (`%USERPROFILE%\.rooftop-lab\venv\Scripts\python.exe` on Windows; `~/.rooftop-lab/venv/bin/python3` on macOS).
- **4 Native MCP Tools**: `rooftop_quant_lab`, `rooftop_event_forecast`, `rooftop_finance_library`, `rooftop_open_panel`.
- **All 7 Canonical Skills**:
  1. `rooftop-lab-tutorial` — Chapter-routed 6-chapter interactive tutorial.
  2. `rooftop-skill-visualizer` — Automatic L0/L1/L2 pure-SVG DAG visualizer for multi-file heterogeneous skills.
  3. `rooftop-kline-board` — Multi-period K-line board with 100% vertically price-aligned dynamic chip distribution.
  4. `rooftop-data-skill-tester` — Statistical significance, calibration (`F1`/`ROC-AUC`), zero-lookahead causality, and dirty-data robustness tester for `data_analysis_skill`.
  5. `da-stock-target-analysis` — 5-step A-share stock quality, balance-sheet/cash-flow, valuation, and risk-return ranking & deep-dive analysis.
  6. `da-etf-target-analysis` — 8-sector breadth, multi-horizon relative strength rotation, and 7-dimension ETF ranking.
  7. `da-bond-target-analysis` — CGB yield-curve/spread macro anchor and bond fund drawdown & holdings penetration check.
- **Always-On Rule (`rules/AGENTS.md`)**: Guides tool routing, heterogeneous Skill SVG rendering, and analysis-only boundaries.
