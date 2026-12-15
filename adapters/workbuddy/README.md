# RoofTop Lab App & Plugin for Tencent WorkBuddy

**RoofTop Lab** packages quantitative factor & strategy mining/backtesting, causal event graph forecasting, financial evidence library search, heterogeneous Skill DAG visualization, and an interactive 5-view MCP App visual panel (`ui://rooftop-lab/panel.html`) for **Tencent WorkBuddy** (Agent Plugins 1.0.0 + `ai.workbuddy` Connector + Right-Hand Detail Panel MCP App).

## Included Components

- **WorkBuddy Connected App & MCP Server (`rooftop-lab`)**:
  - Zero-dependency Node.js supervisor (`mcp/rooftop-lab-mcp.mjs`) that automatically starts or reuses the local RoofTop Lab Python sidecar (`127.0.0.1:18765`).
  - Installed under `~/.workbuddy/plugins/` (auto-trusted `provider=plugin`). **Do not manually add `rooftop-lab` to `~/.workbuddy/mcp.json`**, as a user-level entry overrides and blocks the auto-trusted plugin entry.
- **4 Native MCP Tools**:
  - `rooftop_quant_lab`
  - `rooftop_event_forecast`
  - `rooftop_finance_library`
  - `rooftop_open_panel` (opens `ui://rooftop-lab/panel.html` directly in WorkBuddy's right-hand workbench `MCP Apps` panel via `workbuddy.ui.launchSurface = "panel"` and pins a reopenable `RoofTop Lab` card in chat)
- **7 Bundled Heterogeneous & Infra Skills**:
  - `rooftop-lab-tutorial`, `rooftop-skill-visualizer`, `rooftop-kline-board`, `rooftop-data-skill-tester`, `da-stock-target-analysis`, `da-etf-target-analysis`, `da-bond-target-analysis`

## How to Open RoofTop Lab UI & Inspect Skills in WorkBuddy (Windows & macOS v5.13+)

WorkBuddy v5.13 hides the standalone "插件 / Plugins" menu from both the left sidebar and Settings:

1. **Open the RoofTop Lab UI panel**: In chat, ask WorkBuddy to call **`rooftop_open_panel`** (e.g., *"调用 rooftop_open_panel 打开 RoofTop Lab 总览 / 事件预测"*). WorkBuddy opens the interactive **MCP Apps** panel in the **right-hand workbench** and keeps a reopenable card in the conversation.
2. **Full-screen 5-view workbench**: Open `http://127.0.0.1:18765/?view=overview` in your browser (`http://127.0.0.1:18765/?mode=plugin-settings&view=userinfo` for login/settings).
3. **Inspect installed skills & hidden plugin page**: Go to left sidebar **「专家」→「技能」→「已安装」** to view all 7 RoofTop Lab skills. To open WorkBuddy's hidden Plugins page:
   - **Windows (PowerShell)**: `Start-Process "workbuddy://plugins"`
   - **macOS (Terminal)**: `open "workbuddy://plugins"`

## Zero-Restart Live Installation & Zero-VPN Update

- **Recommended Zero-VPN 1-line install**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=workbuddy`
- **Recommended Zero-VPN 1-line update**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update` (or click **插件设置 → 版本与更新 → 立即更新插件**, or tell WorkBuddy *"检查并更新 RoofTop Lab 插件"*).
- **Local repo installer**: Windows PowerShell `./install.ps1` | macOS / Linux Bash `./install.sh`

Installers and updaters seed `~/.workbuddy/plugins/.local-plugins-seen.json` safely and update `~/.workbuddy/plugins/marketplaces/workbuddy-plugins-local/.codebuddy-plugin/marketplace.json` / `installed_plugins.json`, triggering WorkBuddy's built-in 500ms live hot-reloader without restarting a running `WorkBuddy` session.
