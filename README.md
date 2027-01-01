# RoofTop Lab (`rooftop-lab` v0.6.10)

> **中国大陆免翻墙单端一键安装（无需 VPN、无需 `git clone`，把 `<SELF_ID>` 替换为当前客户端：`dsh` / `antigravity` / `codex` / `workbuddy` / `hermes`）**：
> ```bash
> npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=<SELF_ID>
> ```
> **给 Agent 自动安装的精简指引**：直接把 [`INSTALL_FOR_AGENT.md`](INSTALL_FOR_AGENT.md) 发给你的 Agent 即可自动完成安装与自检。  
> **免翻墙双击离线安装包**：[`rooftop-lab-0.6.10-china-installer.zip`](https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-0.6.10-china-installer.zip) → 解压后双击 `一键安装-RoofTopLab.bat` (Windows) 或 `一键安装-RoofTopLab.command` (macOS/Linux)。

**RoofTop Lab** is a unified, cross-platform quantitative investment research, causal event forecasting, and financial evidence workbench distributed as **one single package (`rooftop-lab`)** with **1:1 DSH UI/UX & feature parity** across **all 5 major Agent Apps** (`DeepSeek Harness (DSH)`, `Google Antigravity`, `OpenAI Codex`, `Tencent WorkBuddy`, `Hermes Agent`) on Windows & macOS, plus any universal stdio MCP client.

**RoofTop Lab** 是一套跨平台量化因子挖掘回测（25× 提速无前视 A 股 T+1 沙箱）、因果事件图谱推演与财经证据资料库统一套件，以**单一软件包 (`rooftop-lab`)** 在 Windows / macOS 双端实现 **DeepSeek Harness (DSH)**、**Google Antigravity**、**OpenAI Codex**、**腾讯 WorkBuddy**、**Hermes Agent** 五大客户端 **1:1 外观与功能对齐**，并兼容通用 stdio MCP 生态（魔搭 MCP 广场、阿里云百炼、Claude Code、Cursor、Cherry Studio 等）。

- **Agent Auto-Install Guide**: [`INSTALL_FOR_AGENT.md`](INSTALL_FOR_AGENT.md)
- **Zero-VPN China 1-Line Installer (Single App)**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=<SELF_ID>`
- **Zero-VPN China 1-Line Lossless Updater**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update`
- **Health Check (Read-Only)**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest doctor`
- **npm Package / Stdio MCP**: `rooftop-lab` (`npx -y rooftop-lab@latest`)
- **Official MCP Registry ID**: `io.github.BingkangShi/rooftop-lab`
- **ModelScope MCP Server**: [https://modelscope.cn/mcp/servers/RoofTopOfficial/rooftop-lab](https://modelscope.cn/mcp/servers/RoofTopOfficial/rooftop-lab)
- **Public Distribution Repository**: [https://github.com/BingkangShi/rooftop-lab](https://github.com/BingkangShi/rooftop-lab)
- **Direct Release Tarball**: `https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-latest.tgz`

---

## How to Open the 5-View UI Across All 5 Agent Apps / 五大客户端如何打开可视化工作台

| Agent App | `<SELF_ID>` | 如何打开 RoofTop Lab 五视图界面 | 查看已装插件 / 7 项技能 |
| :--- | :--- | :--- | :--- |
| **DeepSeek Harness (DSH)** | `dsh` | 在侧边栏插件列表启用并直接打开 **RoofTop Lab** 原生插件页 | DSH 插件管理列表 |
| **Google Antigravity** | `antigravity` | 点击左侧栏 / 右侧辅栏 `+` 中的 **RoofTop Lab**，或对话调用 `rooftop_open_panel` 展开右侧 MCP App 面板 | Antigravity Plugins Manager |
| **OpenAI Codex App** | `codex` | 1. **先打开/选中任意本地工作区**（勿在未选工作区时点「立即试用」）；<br>2. 在对话直接说 **「打开 RoofTop Lab 总览」**（触发 `rooftop_open_panel`），Codex 通过内置 `@browser` 在**右侧 In-App Browser 侧边栏**展开完整 1:1 DSH 五视图工作台（含顶栏 `⚙️ 插件设置`） | Codex 左侧 **Plugins / MCP** 设置 |
| **腾讯 WorkBuddy** | `workbuddy` | 免重启 500ms 自动热重载；在对话直接说 **「打开 RoofTop Lab 总览」**（触发 `rooftop_open_panel`），右侧工作区自动展开 1:1 DSH **MCP Apps 交互面板**并在对话内固定可重开卡片 | 左侧 **「专家 → 技能 → 已安装」** 查 7 个技能；隐藏插件页：Win `Start-Process "workbuddy://plugins"` / macOS `open "workbuddy://plugins"`（勿手动写入 `mcp.json`） |
| **Hermes Agent** | `hermes` | 点击底部状态栏右下角 **`RoofTop Lab :18765`** 芯片，直接展开 1:1 DSH 独立右侧五视图工作区面板 | Win `%LOCALAPPDATA%\hermes`；macOS `~/.hermes` |

> **统一浏览器大屏兜底**：任意客户端拉起本地服务后，浏览器访问 `http://127.0.0.1:18765/?view=overview`（登录与会员管理：`http://127.0.0.1:18765/?mode=plugin-settings&view=userinfo`）。

---

## 1-Command Installation & Update / 一键安装与免翻墙更新 (Zero-VPN China Ready)

### 0. Single-App Installer & Lossless Updater (Recommended / 推荐)

```bash
# Mainland China (npmmirror + Tsinghua/Aliyun PyPI mirror fallback, Zero VPN):
npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=<SELF_ID>

# Global npm registry:
npx -y rooftop-lab@latest install --only=<SELF_ID>

# Lossless update (preserves user skills, config, and local data):
npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update

# Optional flags:
#   --only=dsh,antigravity,codex,workbuddy,hermes   Install/update specific apps only
#   --skip-python                                   Skip Python venv/pip setup
```

What this single command does automatically:
1. Stages a stable runtime into `~/.rooftop-lab/runtime` so MCP paths never break when npm cleans `_npx/` cache.
2. Finds Python 3.10+ (or existing `.venv`), creates `~/.rooftop-lab/venv` if needed, and installs dependencies via **Tsinghua PyPI → Aliyun PyPI → Official PyPI** fallback chain.
3. Deploys into the selected Agent App(s) with **zero `pnpm build` required**.

---

### A. DeepSeek Harness (DSH) — Native Bundle & All 3 Sources

- **1-Line CLI**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=dsh`
- **DSH CLI / GUI (npm)**: `dsh plugin add rooftop-lab`
- **Direct Release `.tgz`**: `dsh plugin add https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-latest.tgz`
- **Public GitHub Repo (Zero-Build Prebuilt `lib/`)**: `dsh plugin add github:BingkangShi/rooftop-lab`

---

### B. Google Antigravity

- **1-Line CLI**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=antigravity`
- Deploys `plugin.json`, `mcp_config.json`, `rules/AGENTS.md`, 1:1 DSH `mcp/panel.html`, and all **7 canonical skills** into `~/.gemini/config/plugins/rooftop-lab`.

---

### C. OpenAI Codex (CLI & Desktop App)

- **1-Line CLI**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=codex`
- Deploys local marketplace + versioned cache (`0.6.10`) + all **7 skills** + `AGENTS.md` and upserts `[mcp_servers.rooftop_lab]` in `~/.codex/config.toml`. Open any workspace and ask Codex to open RoofTop Lab (`rooftop_open_panel`) to launch the 1:1 DSH UI in Codex's right-hand In-App Browser.

---

### D. Tencent WorkBuddy (腾讯 WorkBuddy)

- **1-Line CLI**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=workbuddy`
- Deploys `.codebuddy-plugin`, `ai.workbuddy`, 1:1 DSH `mcp/panel.html`, `mcp.json`, and all **7 skills** into `~/.workbuddy/plugins/marketplaces/workbuddy-plugins-local/rooftop-lab` + cache `0.6.10`, updates plugin manifests and seeds `.local-plugins-seen.json` for **500ms live hot-reload**. Ask WorkBuddy to open RoofTop Lab (`rooftop_open_panel`) to launch the right-hand MCP App panel.

---

### E. Hermes Agent

- **1-Line CLI**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=hermes`
- Auto-detects `%LOCALAPPDATA%\hermes` or `~/.hermes`, deploys the 1:1 DSH `desktop-plugins/rooftop-lab/plugin.js`, installs all **7 skills** under `skills/finance/`, and upserts `mcp_servers.rooftop_lab` in `config.yaml`. Click **`RoofTop Lab :18765`** in Hermes's bottom-right statusbar to open the workspace pane.

---

### F. Universal Stdio MCP Clients (Claude Code / Cursor / Cherry Studio / 魔搭 / 百炼)

```json
{
  "mcpServers": {
    "rooftop-lab": {
      "command": "npx",
      "args": ["-y", "--registry=https://registry.npmmirror.com", "rooftop-lab@latest"],
      "env": {
        "ROOFTOP_DATA_BACKEND_URL": "http://127.0.0.1:8770",
        "ROOFTOP_SIDECAR_PORT": "18765"
      }
    }
  }
}
```

---

## Core Architecture: 5-View Visual Workbench, 4 Core MCP Tools & 7 Skills

### 5-View Visual Workbench (1:1 DSH 五视图投研工作台)
1. **总览 (`overview`)** — Core market indices, K-line + 100% price-aligned vertical dynamic chip distribution board, portfolio & live watch alert cards.
2. **因子&策略市场 (`market` / `strategyrefs`)** — Card-grid factor & strategy catalog with 1-click collection into local `user` domain.
3. **回测 (`strategy` → `models`)** — Hardened 25× faster A-share T+1 sandbox backtesting (`100%` max position / `15%` drawdown / `5%` daily loss defaults), draggable DAG canvas, equity attribution, and trading-hours live watch deployment.
4. **事件预测 (`graphs`)** — Macro & sector causal event graph builder, multi-role game simulation, smooth time-price curves, local cache inspection/editing, and strict historical cutoff-date case backtesting.
5. **财经资料库 (`reports`)** — Hybrid semantic + exact keyword search across research reports, corporate filings, macro dispatches, institutional data series, and creator evidence.

### 4 Core MCP Tools (4 大核心 MCP 工具)

| Tool Identifier | Capability | Description |
| :--- | :--- | :--- |
| `rooftop_quant_lab` | **Quant Factor & Strategy Lab** | Real-time/historical quotes & K-lines, Factor & Strategy Market browsing/collection, heterogeneous Skill inspection/authoring, hardened sandbox backtesting, trading-hours live watch alerts, and plugin auto-update checks. |
| `rooftop_event_forecast` | **Causal Event Forecasting** | 16 actions covering causal event graph lookup/building, multi-role scenario game simulation (`preview` / `run`), local forecast cache inspection/editing, and strict historical cutoff-date case evaluation. |
| `rooftop_finance_library` | **Financial Evidence & Filings Library** | Hybrid semantic + exact keyword retrieval plus v1.0 filings, research reports, institutional time-series, consensus timeline, and quota telemetry with traceable citations. |
| `rooftop_open_panel` | **5-View Visual Workbench UI** | Opens or switches the interactive 1:1 DSH RoofTop Lab 5-View panel (`overview`, `market`, `strategy`, `graphs`, `reports`, `search`, `plugin-settings`) in the host Agent App. |

### 7 Canonical Agent Skills (7 项核心专业投研 Skill)
1. `da-stock-target-analysis` — 五步 A 股个股基本面排雷、三年估值分位与量价收益风险比深度诊断
2. `da-etf-target-analysis` — 8 大核心行业赛道与 51 只代表性 ETF 景气度宽度、多周期轮动与七维优选
3. `da-bond-target-analysis` — 中债收益率曲线、期限/中美利差宏观锚与债基底层券种杠杆穿透核查
4. `rooftop-kline-board` — 分钟至年线多粒度 K 线与 100% 纵轴对齐动态筹码分布看板
5. `rooftop-data-skill-tester` — 数据分析 Skill 统计显著性、因果零前视 (`max_prefix_diff == 0.0`) 与脏数据鲁棒性测试
6. `rooftop-skill-visualizer` — 多文件异构 Skill L0/L1/L2 纯 SVG 有向无环图 (DAG) 结构可视化
7. `rooftop-lab-tutorial` — RoofTop Lab 按章节组织的 L0/L1/L2 交互操作指南

---

## License

MIT License — RoofTop Lab Team.
