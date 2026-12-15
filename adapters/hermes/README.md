# RoofTop Lab Adapter for Hermes Agent

Provides full functional and UI parity with **Hermes Agent** (CLI, Gateway, and Hermes Desktop App) on **Windows** (`%LOCALAPPDATA%\hermes` or `%USERPROFILE%\.hermes`) and **macOS** (`~/.hermes`):

1. **Hermes Desktop UI Plugin (`desktop-plugins/rooftop-lab/plugin.js`)**:
   - Adds a clickable bottom-right statusbar chip **`RoofTop Lab :18765`** that opens/reveals a dedicated right-hand `RoofTop Lab` workspace pane (without creating duplicate panes) across all 5 views: `总览` (`overview`), `因子&策略市场` (`market` / `strategyrefs`), `回测` (`strategy`), `事件预测` (`graphs`), and `财经资料库` (`reports`), plus `🔍 查找`, `RoofTop MCP服务器` live status, clickable `用户名` / `会员等级`, and `⚙️ 插件设置`.
2. **All 7 Canonical Skills (`skills/finance/`)**:
   - `rooftop-lab-tutorial`, `rooftop-skill-visualizer`, `rooftop-kline-board`, `rooftop-data-skill-tester`, `da-stock-target-analysis`, `da-etf-target-analysis`, `da-bond-target-analysis`.
3. **Native MCP Server (`config.yaml` → `mcp_servers.rooftop_lab`)**:
   - Registers all 4 MCP tools: `rooftop_quant_lab`, `rooftop_event_forecast`, `rooftop_finance_library`, and `rooftop_open_panel` (parameter `view`, with `--agent-app=Hermes Agent`).

## Quick Install & Zero-VPN Update
```bash
npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=hermes
npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update
```
