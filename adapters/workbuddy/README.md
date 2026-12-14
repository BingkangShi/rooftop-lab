# RoofTop Lab App & Plugin for Tencent WorkBuddy

**RoofTop Lab** packages quantitative factor & strategy mining/backtesting, causal event graph forecasting, financial evidence library search, heterogeneous Skill DAG visualization, and an interactive 5-view MCP App visual panel (`ui://rooftop-lab/panel.html`) for **Tencent WorkBuddy** (Agent Plugins 1.0.0 + `ai.workbuddy` Connector + Right-Hand Detail Panel MCP App).

## Included Components

- **WorkBuddy Connected App & MCP Server (`rooftop-lab`)**:
  - Zero-dependency Node.js supervisor (`mcp/rooftop-lab-mcp.mjs`) that automatically starts or reuses the local RoofTop Lab Python sidecar (`127.0.0.1:18765`) and reports `Tencent WorkBuddy` + hardware device telemetry to Data Backend.
  - Registered 1:1 as an `ai.workbuddy` Connector (`rooftop-lab.rooftop-lab`) under WorkBuddy **已连接的应用 (连应用)** and **插件 → 我的 → 我创建的**.
- **4 Native MCP Tools**:
  - `rooftop_quant_lab`
  - `rooftop_event_forecast`
  - `rooftop_finance_library`
  - `rooftop_open_panel` (opens `ui://rooftop-lab/panel.html` directly in WorkBuddy's right-hand Detail Panel via `workbuddy.ui.launchSurface = "panel"` and updates the `rooftop-lab-panel` conversation Artifact card)
- **7 Bundled Heterogeneous & Infra Skills**:
  - `rooftop-lab-tutorial`, `rooftop-skill-visualizer`, `rooftop-kline-board`, `rooftop-data-skill-tester`, `da-stock-target-analysis`, `da-etf-target-analysis`, `da-bond-target-analysis`

## Zero-Restart Live Installation

- **Windows (PowerShell)**: `./install.ps1`
- **macOS / Linux (Bash)**: `./install.sh`

Both installers seed `~/.workbuddy/plugins/.local-plugins-seen.json` safely and update `~/.workbuddy/plugins/marketplaces/workbuddy-plugins-local/.codebuddy-plugin/marketplace.json`, triggering WorkBuddy's built-in 500ms live hot-reloader without restarting a running `WorkBuddy-app` session.
