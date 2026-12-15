# RoofTop Lab for OpenAI Codex App

Native **Windows** & **macOS** plugin equipping OpenAI Codex App with:

1. **4 MCP Tools (`mcp_servers.rooftop_lab`)**:
   - `rooftop_quant_lab`: Quotes, K-lines, Factor & Strategy Market collection, Skill inspection/saving with automatic heterogeneous Skill SVG DAG rendering, backtesting (`100% / 15% / 5%` default risk limits), trading-hours watch alerts, and plugin update check/apply.
   - `rooftop_event_forecast`: Causal event graphs, two-stage (`preview` → `run`) multi-role scenario simulations, and strict historical cutoff case evaluation.
   - `rooftop_finance_library`: Research reports, corporate filings, macro dispatches, semantic/exact search, and creator evidence verification.
   - `rooftop_open_panel`: Opens or switches the 5-view RoofTop Lab visual dashboard via `view` (`overview`, `market` → `strategyrefs`, `strategy`, `graphs`, `reports`, `search`, `plugin-settings`).
2. **All 7 Canonical Skills**:
   - `rooftop-lab-tutorial`, `rooftop-skill-visualizer`, `rooftop-kline-board`, `rooftop-data-skill-tester`, `da-stock-target-analysis`, `da-etf-target-analysis`, `da-bond-target-analysis`.

## How to Open the RoofTop Lab UI in Codex (Right-Hand In-App Browser Side Panel)

RoofTop Lab opens in Codex's **right-hand In-App Browser side panel (`@browser` / `iab`)**, never as an inline chat mini-card:

1. **Open/select a local workspace folder first** (clicking "立即试用 / Try Now" without an open workspace triggers Codex's *"无法加载工作空间设置"* error).
2. **Ask Codex in chat to open RoofTop Lab** (e.g., *"请调用 `rooftop_open_panel` 打开 RoofTop Lab 总览"*). Codex ensures `:18765` is running (auto-bypassing system proxy) and opens `http://127.0.0.1:18765/?view=<view>&agent_app=OpenAI+Codex` in the **right-hand In-App Browser side panel**.
3. **Browser fallback**: `http://127.0.0.1:18765/?view=overview` (account login: `?mode=plugin-settings&view=userinfo`).

## Quick Install & Zero-VPN Update
```bash
npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=codex
npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update
```
