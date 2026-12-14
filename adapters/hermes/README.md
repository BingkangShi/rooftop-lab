# RoofTop Lab Adapter for Hermes Agent

Provides full functional and UI parity integration with Hermes Agent (CLI, Gateway, and Hermes Desktop App):

1. **Hermes Desktop UI Plugin (`desktop-plugins/rooftop-lab/plugin.js`)**:
   - Contributes a draggable right-hand `RoofTop Lab` workspace pane (`width: 560px`) with enlarged `15.5px` primary topbar tabs matching DSH 1:1 across all 5 main views:
     - `总览` (`overview`)
     - `因子&策略市场` (`strategyrefs`)
     - `回测` (`strategy`)
     - `事件预测` (`graphs`)
     - `财经资料库` (`reports`)
   - Topbar quick controls on the right: `查找` (`openQuickFind`), `RoofTop MCP服务器` live connection status, `用户名`, `会员等级`, and `⚙️ 插件设置` (`userinfo` / `membership`), plus a statusbar indicator chip (`statusBar.right`).
   - Automatically propagates `agent_app=Hermes%20Agent` on every sidecar iframe URL and `X-Rooftop-Agent-App: Hermes%20Agent` headers on `/api/auth/status` and `/api/account/profile` requests for accurate `:8770` Data Backend identity telemetry.
2. **Hermes Native Skills (`skills/finance/` — all 7 canonical skills)**:
   - `da-bond-target-analysis`
   - `da-etf-target-analysis`
   - `da-stock-target-analysis`
   - `rooftop-data-skill-tester`
   - `rooftop-kline-board`
   - `rooftop-lab-tutorial`
   - `rooftop-skill-visualizer`
3. **Hermes Native MCP Server (`config.yaml` -> `mcp_servers.rooftop_lab`)**:
   - Registers all 4 MCP tools: `mcp_rooftop_lab_rooftop_quant_lab`, `mcp_rooftop_lab_rooftop_event_forecast`, `mcp_rooftop_lab_rooftop_finance_library`, and `mcp_rooftop_lab_rooftop_open_panel` (with `--agent-app=Hermes Agent`).
