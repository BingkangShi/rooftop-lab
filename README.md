# RoofTop Lab (`rooftop-lab` v0.6.1)

> **中国大陆免翻墙一行命令一键安装（无需 VPN、无需 `git clone`、自动识别并配置全部 5 大 Agent 客户端）**：
> ```bash
> npx -y --registry=https://registry.npmmirror.com rooftop-lab install
> ```
> **或直接下载免翻墙双击安装包**：[`rooftop-lab-0.6.1-china-installer.zip`](https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-0.6.1-china-installer.zip) → 解压后双击 `一键安装-RoofTopLab.bat` (Windows) 或 `一键安装-RoofTopLab.command` (macOS/Linux)。

**RoofTop Lab** is a unified, cross-platform quantitative investment research, causal event forecasting, and financial evidence workbench distributed as **one single package (`rooftop-lab`)** across **all 5 major Agent Apps** (`DeepSeek Harness (DSH)`, `Google Antigravity`, `OpenAI Codex`, `Tencent WorkBuddy`, `Hermes Agent`) plus any universal stdio MCP client.

**RoofTop Lab** 是一套跨平台量化因子挖掘回测、因果事件图谱推演与财经证据资料库统一套件，以**单一零依赖软件包 (`rooftop-lab`)** 原生覆盖 **DeepSeek Harness (DSH)**、**Google Antigravity**、**OpenAI Codex**、**腾讯 WorkBuddy**、**Hermes Agent** 五大智能体客户端与通用 stdio MCP 生态（魔搭 MCP 广场、阿里云百炼、Claude Code、Cursor、Cherry Studio 等）。

- **Zero-VPN China 1-Line Installer**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab install`
- **Health Check (Read-Only)**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab doctor`
- **npm Package / Stdio MCP**: `rooftop-lab` (`npx -y rooftop-lab`)
- **Official MCP Registry ID**: `io.github.BingkangShi/rooftop-lab`
- **Public Distribution Repository**: [https://github.com/BingkangShi/rooftop-lab](https://github.com/BingkangShi/rooftop-lab)
- **Direct Release Tarball**: `https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-latest.tgz`

---

## 1-Command Installation / 一键安装指南 (Zero-VPN China Ready)

### 0. Universal 1-Line Installer (Recommended for All 5 Agent Apps / 推荐)

```bash
# Mainland China (npmmirror + Tsinghua/Aliyun PyPI mirror fallback, Zero VPN):
npx -y --registry=https://registry.npmmirror.com rooftop-lab install

# Global npm registry:
npx -y rooftop-lab install

# Optional flags:
#   --only=dsh,antigravity,codex,workbuddy,hermes   Install into specific apps only
#   --all                                           Configure all 5 apps even if not detected yet
#   --skip-python                                   Skip Python venv/pip setup
```

What this single command does automatically:
1. Stages a stable runtime into `~/.rooftop-lab/runtime` so MCP paths never break when npm cleans `_npx/` cache.
2. Finds Python 3.10+ (or DSH bundled Python / existing `.venv`), creates `~/.rooftop-lab/venv` if needed, and installs lightweight dependencies via **Tsinghua PyPI → Aliyun PyPI → Official PyPI** fallback chain.
3. Auto-detects & deploys into all installed clients among the **5 Agent Apps** below (zero `pnpm build` required!).

---

### A. DeepSeek Harness (DSH) — Native Bundle & All 3 Sources

- **1-Line CLI**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab install --only=dsh`
- **DSH CLI / GUI (npm)**: `dsh plugin add rooftop-lab`
- **Direct Release `.tgz`**: `dsh plugin add https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-latest.tgz`
- **Public GitHub Repo (Zero-Build Prebuilt `lib/`)**: `dsh plugin add github:BingkangShi/rooftop-lab`

---

### B. Google Antigravity

- **1-Line CLI**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab install --only=antigravity`
- Deploys `plugin.json`, `mcp_config.json`, `rules/AGENTS.md`, `mcp/`, and all **7 canonical skills** into `~/.gemini/config/plugins/rooftop-lab`.

---

### C. OpenAI Codex (CLI & Desktop App)

- **1-Line CLI**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab install --only=codex`
- Deploys local marketplace + versioned cache (`0.6.1`) + all **7 skills** and upserts `[mcp_servers.rooftop_lab]` in `~/.codex/config.toml`.

---

### D. Tencent WorkBuddy (腾讯 WorkBuddy)

- **1-Line CLI**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab install --only=workbuddy`
- Deploys `.codebuddy-plugin`, `ai.workbuddy`, `mcp/`, `mcp.json`, and all **7 skills** into `~/.workbuddy/plugins/marketplaces/workbuddy-plugins-local/rooftop-lab` + cache `0.6.1`, updates `marketplace.json`, `installed_plugins.json`, `known_marketplaces.json`, `settings.json`, and seeds `.local-plugins-seen.json` for **500ms live hot-reload**.

---

### E. Hermes Agent

- **1-Line CLI**: `npx -y --registry=https://registry.npmmirror.com rooftop-lab install --only=hermes`
- Auto-detects `%LOCALAPPDATA%\hermes` or `~/.hermes`, deploys `desktop-plugins/rooftop-lab/plugin.js`, installs all **7 skills** under `skills/finance/`, and upserts `mcp_servers.rooftop_lab` in `config.yaml`.

---

### F. Universal Stdio MCP Clients (Claude Code / Cursor / Cherry Studio / 魔搭 / 百炼)

```json
{
  "mcpServers": {
    "rooftop-lab": {
      "command": "npx",
      "args": ["-y", "--registry=https://registry.npmmirror.com", "rooftop-lab"],
      "env": {
        "ROOFTOP_DATA_BACKEND_URL": "http://127.0.0.1:8770",
        "ROOFTOP_SIDECAR_PORT": "18765"
      }
    }
  }
}
```

---

## How to Open RoofTop Lab UI in Each Agent App / 五大客户端界面入口指南

Different Agent Apps have different UI architectures — **not every app has a permanent standalone plugin page like DSH**. Use the native entry point for your client:

| Agent App | Native UI Entry / 打开 RoofTop Lab 界面方式 | Where to Check Plugin & Skills / 查看插件与技能位置 |
| :--- | :--- | :--- |
| **DeepSeek Harness (DSH)** | Open the built-in **RoofTop Lab** plugin tab directly (full 5-view topbar workbench). | DSH Plugin Manager |
| **Google Antigravity** | Open **RoofTop Lab** from the left global sidebar or right aux-pane `+` menu, or ask the agent to call `rooftop_open_panel`. | Antigravity Plugins Manager |
| **Hermes Agent** | Click **`RoofTop Lab :18765`** at the bottom-right status bar to toggle the right-hand 5-view workspace pane. | `~/.hermes/desktop-plugins/rooftop-lab` & `skills/finance/` |
| **OpenAI Codex** | Open a workspace folder first, then ask Codex in chat to call **`rooftop_open_panel`** — Codex automatically opens the full 5-view workbench (`http://127.0.0.1:18765/?view=<view>&agent_app=OpenAI+Codex`) in its built-in **right-hand In-App Browser side panel (`@browser` / `iab`)** instead of an inline chat card. | Codex **Plugins / MCP** settings |
| **Tencent WorkBuddy** (macOS v5.13+) | Ask WorkBuddy in chat to call **`rooftop_open_panel`** — WorkBuddy automatically opens the interactive **MCP Apps** panel in the **right-hand workbench** and pins a reopenable card in chat; or open `http://127.0.0.1:18765/?view=overview` in your browser. | Left sidebar **「专家」→「技能」→「已安装」** (7 skills). For the hidden Plugins page on v5.13+, run `open "workbuddy://plugins"`. *(Do not manually add `rooftop-lab` to `~/.workbuddy/mcp.json`, which overrides auto-trusted plugin registration.)* |

---

## Core Architecture: 5-View Visual Workbench, 4 MCP Tools & 7 Skills

### 5-View Visual Workbench (五视图投研工作台)
1. **总览 (`overview`)** — Core market indices, K-line + vertical chip distribution board, portfolio & live watch alert cards.
2. **因子&策略市场 (`market` / `strategyrefs`)** — Curated factor, strategy, and data-analysis catalog with 1-click collection into local `user` domain.
3. **回测 (`strategy`)** — Sandbox factor/strategy/data-analysis backtesting, risk controls, performance attribution, and trading-hours live watch deployment.
4. **事件预测 (`graphs`)** — Macro & sector causal event graph builder, multi-role game simulation, and strict historical cutoff-date case backtesting.
5. **财经资料库 (`reports`)** — Hybrid semantic + exact keyword search across research reports, corporate filings, macro dispatches, and creator evidence.

### 4 Unified MCP Tools (4 大核心 MCP 工具)

| Tool Identifier | Capability | Description |
| :--- | :--- | :--- |
| `rooftop_quant_lab` | **Quant Factor & Strategy Lab** | Real-time/historical quotes & K-lines, Factor & Strategy Market browsing/collection, heterogeneous Skill inspection/authoring, sandbox backtesting, and trading-hours live watch alerts. |
| `rooftop_event_forecast` | **Causal Event Forecasting** | Macro & sector causal event graph construction, multi-role scenario game simulation, and strict historical cutoff-date case evaluation. |
| `rooftop_finance_library` | **Financial Evidence Library** | Hybrid semantic + exact keyword retrieval across broker reports, corporate filings, macro dispatches, and creator evidence with traceable citations. |
| `rooftop_open_panel` | **5-View Visual Workbench UI** | Opens or switches the interactive RoofTop Lab 5-View panel (`overview`, `market`, `strategy`, `graphs`, `reports`, `search`, `plugin-settings`). |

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
