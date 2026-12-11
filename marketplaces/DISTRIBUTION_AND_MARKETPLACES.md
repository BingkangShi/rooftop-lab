# RoofTop Lab (`rooftop-lab`) — 3-Source Distribution & Universal Marketplaces Guide

`rooftop-lab` is architected as **one unified, secret-free package** that simultaneously installs as:

1. **A Native DeepSeek Harness (DSH) Plugin Bundle** (`cordis.patch.yml`, `lib/index.js`, `lib/client.js`, Data Backend LLM provider, 4-view workspace UI, and Infra-domain skills).
2. **A Universal Stdio MCP Server (`npx -y rooftop-lab`)** via `"bin": { "rooftop-lab": "./mcp/rooftop-lab-mcp.mjs" }` for Claude Code, Cursor, VS Code / GitHub Copilot, Antigravity, OpenAI Codex, Hermes Agent, Windsurf, Cline, Cherry Studio, LobeChat, Smithery, and ModelScope.
3. **A Cross-Agent Native Plugin & Skill Bundle** via `adapters/` (`antigravity`, `codex`, `hermes`) and bundled `runtime/skills/`.

> **Public vs. Private Repo Boundary**
> - **Private Engineering Repo**: `BingkangShi/RoofTop-Investment-Harness` (never exposed directly to marketplaces).
> - **Public Distribution Repo**: `https://github.com/BingkangShi/rooftop-lab` (force-synced cleanly from `dist/github-public-repo/` with zero private commit history and zero secrets).

---

## 1. Global Universal Plugin & MCP Marketplaces (Ranked by User Reach)

| Rank | Marketplace | URL | Ecosystem Reach | Manifest / Verification Used | Submission / Auto-Sync Action |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **Official MCP Registry** | `https://registry.modelcontextprotocol.io` | **Highest Global Reach** — upstream feed auto-synced into **VS Code MCP View**, **GitHub Copilot MCP Registry**, **Claude**, and **Cursor** directories | Root `server.json` (`2025-12-11` schema) + `"mcpName": "io.github.BingkangShi/rooftop-lab"` in `package.json` | 1. Publish `rooftop-lab` to npm.<br>2. Run `mcp-publisher login github` then `mcp-publisher publish` inside `dist/github-public-repo/`. |
| **2** | **Smithery** | `https://smithery.ai` | Universal 1-click CLI & hosted config registry for Claude, Cursor, Windsurf, Cline (`npx -y @smithery/cli install rooftop-lab`) | Root `smithery.yaml` (`startCommand.type: stdio`, `configSchema`, `commandFunction`) | Connect `https://github.com/BingkangShi/rooftop-lab` at `https://smithery.ai/new`. |
| **3** | **Glama MCP Directory** | `https://glama.ai/mcp/servers` | One of the largest indexed MCP search engines & security/quality scorers | Root `glama.json` (`"maintainers": ["BingkangShi"]`) | Submit `https://github.com/BingkangShi/rooftop-lab` at `https://glama.ai/mcp/servers` — `glama.json` verifies maintainer ownership automatically. |
| **4** | **PulseMCP** | `https://www.pulsemcp.com/servers` | Weekly MCP index & developer discovery hub | `server.json` + npm `"mcp-server"` keyword | Auto-ingested within 24–48h after publishing to Official MCP Registry, or submit URL directly on PulseMCP. |
| **5** | **MCP.so** | `https://mcp.so` | High-traffic global + Asia bilingual MCP directory | Public GitHub repo `README.md` + `server.json` | Submit `https://github.com/BingkangShi/rooftop-lab` via `mcp.so/submit`. |
| **6** | **MCPMarket** | `https://mcpmarket.com` | Curated MCP servers & Agent Skills leaderboard | Public GitHub repo + npm `rooftop-lab` | Submit `https://github.com/BingkangShi/rooftop-lab` at `mcpmarket.com`. |
| **7** | **Skills.sh / SkillsMP** | `https://skills.sh` / `https://skillsmp.com` | Open `SKILL.md` ecosystem for Claude Code, Cursor, Codex, and Antigravity (`npx skills add BingkangShi/rooftop-lab`) | `runtime/skills/*/SKILL.md` + `adapters/*` in `BingkangShi/rooftop-lab` | Indexed directly from public GitHub repo `BingkangShi/rooftop-lab`. |
| **8** | **ClawHub** | `https://clawhub.ai` | Skills & MCP hub for **OpenClaw**, **Hermes Agent**, and Claude Skills | `adapters/hermes` + `runtime/skills/` + `npx -y rooftop-lab` | Publish or link `https://github.com/BingkangShi/rooftop-lab` on ClawHub (`clawhub publish`). |
| **9** | **Antigravity & Codex Plugin Directories** | Antigravity Marketplace / Codex `.agents/plugins` | Native IDE & CLI agent bundles with skills + prewired `rooftop-lab` MCP server | `adapters/antigravity/`, `adapters/codex/`, `.codex-plugin/`, `.agents/plugins/marketplace.json` | Install directly from `https://github.com/BingkangShi/rooftop-lab` or submit plugin repo to catalog. |

---

## 2. China Domestic Universal MCP & Agent Marketplaces (国内高流量通用市场)

| Rank | Marketplace (市场名称) | URL / Entry | Domestic Reach & Highlights | Manifest / Config Used | Submission Flow (上架步骤) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **魔搭社区 ModelScope MCP 广场** | `https://modelscope.cn/mcp` | **国内最大通用 MCP 枢纽**，支持百炼、通义、Cherry Studio、Cline、Cursor 一键拉取与在线体验 | `marketplaces/modelscope-mcp.json`（含中英文元数据、`金融量化`/`数据分析`/`投研回测` 标签、`npx -y rooftop-lab` 及 `npmmirror` 镜像配置） | 登录 `modelscope.cn/mcp` → **发布 MCP Server** → 关联 GitHub 仓库 `https://github.com/BingkangShi/rooftop-lab` 或直接粘贴 `marketplaces/modelscope-mcp.json` 中的配置与描述。 |
| **2** | **阿里云百炼 MCP 市场** | `https://bailian.console.aliyun.com` | 企业与开发者智能体平台，与魔搭 MCP 生态同源互通，支持在百炼智能体编排中直接挂载 MCP 工具 | `marketplaces/modelscope-mcp.json` (`npx -y rooftop-lab` stdio 配置) | 在百炼控制台 → **MCP 管理 / 自定义 MCP 服务** 导入 `npx -y rooftop-lab` 配置，或从魔搭 MCP 广场同步引入。 |
| **3** | **Cherry Studio / LobeChat 内置 MCP 广场** | Cherry Studio 客户端 `设置 → MCP 服务器` / `lobehub.com/mcp` | 国内桌面与 Web 开发者装机量极高的多模型客户端，原生支持 `@modelcontextprotocol`、`server.json` 与魔搭同步 | `npx -y rooftop-lab`（国内网络可使用 `npx -y --registry=https://registry.npmmirror.com rooftop-lab`） | 上架魔搭 MCP 广场与 Official MCP Registry 后自动覆盖；亦可在 LobeHub MCP 目录提交 `BingkangShi/rooftop-lab`。 |

---

## 3. DSH Ecosystem Marketplaces & All 3 Native Install Sources

### DSH Ecosystem Directories
1. **DSH Market (`dshmarket.com`)** — Automatically indexes public npm packages carrying keywords `"dsh-plugin"` / `"deepseek-harness"` and `"dsh"` manifest metadata in `package.json`.
2. **DSH Plugin Registry (`dsh-plugin.org`)** — Community discovery portal indexing npm `rooftop-lab` and GitHub releases.
3. **Awesome DSH Plugin (`dsh-plugin-catalog`)** — Submit PR adding `dsh-plugin/catalog-entry.json` (generated with public repo & `.tgz` links in `dist/catalog-entry.json`).

### The 3 Self-Contained Distribution Sources Built by `scripts/pack_dsh_release.py`

Running `python scripts/pack_dsh_release.py` produces all three synchronized, secret-free distribution artifacts under `dist/`:

| Source | Artifact Produced | DSH Install Specifier | Universal MCP / Agent Usage | Why It Matters |
| :--- | :--- | :--- | :--- | :--- |
| **Source 1: npm Registry** | `dist/dsh-package/` | `rooftop-lab`<br>(`dsh plugin add rooftop-lab`) | `npx -y rooftop-lab` | Primary channel for npmjs, `npmmirror.com` (mainland China), Official MCP Registry (`mcpName`), and `dshmarket.com`. |
| **Source 2: Direct `.tgz` Tarball** | `dist/rooftop-lab-<ver>.tgz`<br>`dist/rooftop-lab-latest.tgz` | `https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-latest.tgz` | `npx -y https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-latest.tgz` | Works immediately via GitHub Releases even without npm registry access. |
| **Source 3: Public GitHub Repo Tree** | `dist/github-public-repo/` | `github:BingkangShi/rooftop-lab`<br>(`dsh plugin add github:BingkangShi/rooftop-lab`) | Clone / `npx skills add BingkangShi/rooftop-lab` / Smithery / Glama / Codex / Antigravity / Hermes | Root-level `package.json` + **prebuilt `lib/index.js` & `lib/client.js`** at repo root so `pnpm` installs straight from GitHub **without** running a `prepare` build script or prompting for `allowBuilds`. |

---

## 4. End-to-End Release & Publishing Commands

### Dry-Run Pack & Verify All 3 Sources Locally
```powershell
# Windows PowerShell 5.1
$env:TEMP = "K:\temp"
python .\scripts\pack_dsh_release.py --skip-build
# Or run full typecheck + unit tests + 3-source pack:
.\scripts\publish_dsh_plugin.ps1 -PackOnly
```

### Publish All 3 Sources (npm + Public GitHub Repo + GitHub Release `.tgz`)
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
