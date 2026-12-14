# RoofTop Lab (`rooftop-lab` v0.6.1) — Distribution & Universal Marketplaces Guide

`rooftop-lab` is architected as **one unified, secret-free package** that simultaneously delivers:

1. **Zero-VPN China 1-Command Installer (`npx -y --registry=https://registry.npmmirror.com rooftop-lab install`)** via `"bin": { "rooftop-lab": "./mcp/rooftop-lab-cli.mjs" }` — automatically detects & deploys across **all 5 Agent Apps** (`DeepSeek Harness (DSH)`, `Google Antigravity`, `OpenAI Codex`, `Tencent WorkBuddy`, `Hermes Agent`), stages a stable `~/.rooftop-lab/runtime`, and configures Python 3.10+ using the **Tsinghua -> Aliyun -> PyPI** mirror chain.
2. **A Native DeepSeek Harness (DSH) Plugin Bundle** (`cordis.patch.yml`, prebuilt `lib/index.js` & `lib/client.js`, **5-View Visual Workbench**: `总览`, `因子&策略市场`, `回测`, `事件预测`, `财经资料库`, and 7 canonical Skills).
3. **A Universal Stdio MCP + MCP App Server (`npx -y rooftop-lab`)** exposing **4 MCP Tools** (`rooftop_quant_lab`, `rooftop_event_forecast`, `rooftop_finance_library`, `rooftop_open_panel`) for Claude Code, Cursor, VS Code / GitHub Copilot, Google Antigravity, OpenAI Codex, Tencent WorkBuddy, Hermes Agent, Windsurf, Cline, Cherry Studio, LobeChat, Smithery, and ModelScope.
4. **A Self-Contained China Double-Click Installer ZIP (`dist/rooftop-lab-0.6.1-china-installer.zip`)** with `一键安装-RoofTopLab.bat` (Windows) and `一键安装-RoofTopLab.command` (macOS/Linux) for users without VPN or Git.

> **Public vs. Private Repo Boundary**
> - **Private Engineering Repo**: `BingkangShi/RoofTop-Investment-Harness` (never exposed directly to marketplaces).
> - **Public Distribution Repo**: `https://github.com/BingkangShi/rooftop-lab` (force-synced cleanly from `dist/github-public-repo/` with zero private commit history and zero secrets).

---

## 1. Global Universal Plugin & MCP Marketplaces (Ranked by User Reach)

| Rank | Marketplace | URL | Ecosystem Reach | Manifest / Verification Used | Submission / Auto-Sync Action |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **Official MCP Registry** | `https://registry.modelcontextprotocol.io` | **Highest Global Reach** — upstream feed auto-synced into **VS Code MCP View**, **GitHub Copilot MCP Registry**, **Claude**, and **Cursor** directories | Root `server.json` (`2025-12-11` schema, `v0.6.1`) + `"mcpName": "io.github.BingkangShi/rooftop-lab"` in `package.json` | 1. Publish `rooftop-lab@0.6.1` to npm.<br>2. Run `mcp-publisher login github` then `mcp-publisher publish` inside `dist/github-public-repo/`. |
| **2** | **Smithery** | `https://smithery.ai` | Universal 1-click CLI & hosted config registry for Claude, Cursor, Windsurf, Cline (`npx -y @smithery/cli install rooftop-lab`) | Root `smithery.yaml` (`startCommand.type: stdio`, `mcp/rooftop-lab-cli.mjs`) | Connect `https://github.com/BingkangShi/rooftop-lab` at `https://smithery.ai/new`. |
| **3** | **Glama MCP Directory** | `https://glama.ai/mcp/servers` | One of the largest indexed MCP search engines & security/quality scorers | Root `glama.json` (`"maintainers": ["BingkangShi"]`) | Submit `https://github.com/BingkangShi/rooftop-lab` at `https://glama.ai/mcp/servers` — `glama.json` verifies maintainer ownership automatically. |
| **4** | **PulseMCP** | `https://www.pulsemcp.com/servers` | Weekly MCP index & developer discovery hub | `server.json` + npm `"mcp-server"` keyword | Auto-ingested within 24–48h after publishing to Official MCP Registry, or submit URL directly on PulseMCP. |
| **5** | **MCP.so** | `https://mcp.so` | High-traffic global + Asia bilingual MCP directory | Public GitHub repo `README.md` + `server.json` | Submit `https://github.com/BingkangShi/rooftop-lab` via `mcp.so/submit`. |
| **6** | **MCPMarket** | `https://mcpmarket.com` | Curated MCP servers & Agent Skills leaderboard | Public GitHub repo + npm `rooftop-lab` | Submit `https://github.com/BingkangShi/rooftop-lab` at `mcpmarket.com`. |
| **7** | **Skills.sh / SkillsMP** | `https://skills.sh` / `https://skillsmp.com` | Open `SKILL.md` ecosystem for Claude Code, Cursor, Codex, Antigravity, and WorkBuddy (`npx skills add BingkangShi/rooftop-lab`) | 7 canonical skills in `adapters/*/skills/*/SKILL.md` & `runtime/skills/` | Indexed directly from public GitHub repo `BingkangShi/rooftop-lab`. |
| **8** | **ClawHub** | `https://clawhub.ai` | Skills & MCP hub for **OpenClaw**, **Hermes Agent**, and Claude Skills | `adapters/hermes/` + `runtime/skills/` + `npx -y rooftop-lab` | Publish or link `https://github.com/BingkangShi/rooftop-lab` on ClawHub (`clawhub publish`). |
| **9** | **Antigravity, Codex & WorkBuddy Plugin Directories** | Antigravity / Codex `.agents/plugins` / WorkBuddy Local Marketplace | Native IDE & desktop agent bundles with 7 skills + prewired 5-view `rooftop-lab` MCP App | `adapters/antigravity/`, `adapters/codex/`, `adapters/workbuddy/`, `.codex-plugin/` | Install via `npx -y --registry=https://registry.npmmirror.com rooftop-lab install` or directly from `BingkangShi/rooftop-lab`. |

---

## 2. China Domestic Universal MCP & Agent Marketplaces (国内高流量免翻墙市场)

| Rank | Marketplace (市场名称) | URL / Entry | Domestic Reach & Highlights | Manifest / Config Used | Submission Flow (上架步骤) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **魔搭社区 ModelScope MCP 广场** | `https://modelscope.cn/mcp` | **国内最大通用 MCP 枢纽**，支持百炼、通义、Cherry Studio、Cline、Cursor 一键拉取与在线体验 | `marketplaces/modelscope-mcp.json`（含中英文元数据、4 大 MCP 工具、5 大客户端支持及 `npmmirror` 镜像一键安装命令） | 登录 `modelscope.cn/mcp` → **发布 MCP Server** → 关联 GitHub 仓库 `https://github.com/BingkangShi/rooftop-lab` 或直接粘贴 `marketplaces/modelscope-mcp.json` 中的配置与描述。 |
| **2** | **腾讯云 / WorkBuddy 插件商店** | 腾讯 WorkBuddy 客户端插件中心 / 腾讯云智能体开发平台 | **国内高频办公与编程智能体桌面端**，原生支持 `.codebuddy-plugin`、`ai.workbuddy` 扩展与 500ms 本地插件热重载 | `adapters/workbuddy/`（`.codebuddy-plugin/plugin.json`、`ai.workbuddy/`、`mcp.json`、7 项 Skill）+ 一键命令 `npx -y --registry=https://registry.npmmirror.com rooftop-lab install --only=workbuddy` | 通过 `rooftop-lab install` 自动注册至 `workbuddy-plugins-local` 本地插件商店并热重载生效；公开商店上架时直接提交 `adapters/workbuddy/` 规范包。 |
| **3** | **阿里云百炼 MCP 市场** | `https://bailian.console.aliyun.com` | 企业与开发者智能体平台，与魔搭 MCP 生态同源互通，支持在百炼智能体编排中直接挂载 MCP 工具 | `marketplaces/modelscope-mcp.json` (`npx -y --registry=https://registry.npmmirror.com rooftop-lab`) | 在百炼控制台 → **MCP 管理 / 自定义 MCP 服务** 导入 `npmmirror` 配置，或从魔搭 MCP 广场同步引入。 |
| **4** | **Cherry Studio / LobeChat 内置 MCP 广场** | Cherry Studio 客户端 `设置 → MCP 服务器` / `lobehub.com/mcp` | 国内桌面与 Web 开发者装机量极高的多模型客户端，原生支持 `@modelcontextprotocol`、`server.json` 与魔搭同步 | `npx -y --registry=https://registry.npmmirror.com rooftop-lab` | 上架魔搭 MCP 广场与 Official MCP Registry 后自动覆盖；亦可在 LobeHub MCP 目录提交 `BingkangShi/rooftop-lab`。 |

---

## 3. Distribution Artifacts Built by `scripts/pack_dsh_release.py` (v0.6.1)

Running `python scripts/pack_dsh_release.py` produces all synchronized, secret-free distribution artifacts under `dist/`:

| Source | Artifact Produced | Primary Install / Launch Command | Supported Ecosystems | Why It Matters |
| :--- | :--- | :--- | :--- | :--- |
| **Source 1: npm / npmmirror Registry** | `dist/dsh-package/` | `npx -y --registry=https://registry.npmmirror.com rooftop-lab install`<br>`dsh plugin add rooftop-lab` | All 5 Agent Apps + Universal MCP | Zero-VPN 1-line installer for mainland China via `npmmirror.com`; also feeds npmjs, Official MCP Registry (`mcpName`), and `dshmarket.com`. |
| **Source 2: Direct `.tgz` Tarball** | `dist/rooftop-lab-0.6.1.tgz`<br>`dist/rooftop-lab-latest.tgz` | `dsh plugin add https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-latest.tgz` | DSH + `npx` Direct Tarball | Works immediately via GitHub Releases even without npm registry access. |
| **Source 3: Public GitHub Repo Tree** | `dist/github-public-repo/` | `dsh plugin add github:BingkangShi/rooftop-lab` | DSH / Codex / Antigravity / WorkBuddy / Hermes / Smithery / Glama | Root-level `package.json` + **prebuilt `lib/index.js` & `lib/client.js`** + all 4 cross-agent `adapters/` + double-click launchers; zero build needed. |
| **Source 4: China Zero-VPN Double-Click ZIP** | `dist/rooftop-lab-0.6.1-china-installer.zip` | 解压后直接双击 `一键安装-RoofTopLab.bat` (Windows) 或 `一键安装-RoofTopLab.command` (macOS/Linux) | All 5 Agent Apps (No VPN, No Git) | Self-contained offline-friendly package for mainland China users to unzip and double-click install with automatic Tsinghua/Aliyun PyPI mirrors. |

---

## 4. End-to-End Release & Publishing Commands

### Dry-Run Pack & Verify Locally
```powershell
# Windows PowerShell 5.1
$env:TEMP = "K:\temp"
python .\scripts\pack_dsh_release.py --skip-build
node .\dist\dsh-package\mcp\rooftop-lab-cli.mjs doctor
```

### Publish All Sources (npm + Public GitHub Repo + GitHub Release `.tgz` & `.zip`)
```powershell
# Prerequisites: `npm login` and `gh auth login`
.\scripts\publish_dsh_plugin.ps1 -PublishAll
```
```bash
# macOS / Linux
PUBLISH_ALL=1 ./scripts/publish_dsh_plugin.sh
```

### Register on Official MCP Registry (`registry.modelcontextprotocol.io`)
```bash
cd dist/github-public-repo
mcp-publisher login github
mcp-publisher publish
```
