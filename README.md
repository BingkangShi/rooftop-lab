# RoofTop Lab (`rooftop-lab` v0.6.0)

**RoofTop Lab** is a unified, cross-platform quantitative investment research & causal forecasting suite distributed as **one single package** across **DeepSeek Harness (DSH)**, **Model Context Protocol (MCP)** clients, and **Agent Skills** ecosystems.

**RoofTop Lab** 是一套跨平台量化因子挖掘回测、因果事件图谱推演与财经证据资料库统一套件，以**单一软件包 (`rooftop-lab`)** 同时原生支持 **DeepSeek Harness (DSH)**、**通用 stdio MCP 客户端**（Claude Code、Cursor、魔搭 MCP 广场、阿里云百炼、Cherry Studio 等）以及 **Antigravity / Codex / Hermes Agent** 技能生态。

- **npm Package**: `rooftop-lab` (`npx -y rooftop-lab`)
- **Official MCP Registry ID**: `io.github.BingkangShi/rooftop-lab`
- **Public Distribution Repository**: [https://github.com/BingkangShi/rooftop-lab](https://github.com/BingkangShi/rooftop-lab)
- **Direct Release Tarball**: `https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-latest.tgz`

---

## 1-Click Installation / 一键安装指南

### A. DeepSeek Harness (DSH) — All 3 Native Sources (三种原生安装源)

Open **DeepSeek Harness → 插件 (Plugins) → 添加插件 (Add Plugin) → 安装第三方插件**, or use the `dsh` CLI:

#### Source 1 — npm / npmmirror Registry (推荐)
```bash
dsh plugin add rooftop-lab
```
*(In DSH GUI, simply enter `rooftop-lab`)*

#### Source 2 — GitHub Release `.tgz` Direct URL (无需 npm 直链安装)
```bash
dsh plugin add https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-latest.tgz
```

#### Source 3 — Public GitHub Repository (`github:BingkangShi/rooftop-lab`, Zero-Build Prebuilt Root `lib/`)
```bash
dsh plugin add github:BingkangShi/rooftop-lab
```
> Prebuilt `lib/index.js` and `lib/client.js` live directly at the repository root so `pnpm` installs immediately without running `prepare` scripts or prompting for `allowBuilds`.

---

### B. Claude Code / Cursor / Windsurf / Cherry Studio / ModelScope (Universal MCP)

#### Claude Code CLI
```bash
claude mcp add rooftop-lab -- npx -y rooftop-lab
```

#### Standard `mcpServers` JSON (`~/.cursor/mcp.json`, `claude_desktop_config.json`, Cherry Studio, 魔搭 / 百炼)
```json
{
  "mcpServers": {
    "rooftop-lab": {
      "command": "npx",
      "args": ["-y", "rooftop-lab"],
      "env": {
        "ROOFTOP_DATA_BACKEND_URL": "http://127.0.0.1:8770",
        "ROOFTOP_SIDECAR_PORT": "18765"
      }
    }
  }
}
```

#### Mainland China `npmmirror` Acceleration (国内镜像加速配置)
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

### C. Google Antigravity

Add `rooftop-lab` to `~/.gemini/antigravity/mcp_config.json` (or install from `adapters/antigravity`):
```json
{
  "mcpServers": {
    "rooftop-lab": {
      "command": "npx",
      "args": ["-y", "rooftop-lab"]
    }
  }
}
```
Install bundled Agent Skills:
```bash
npx skills add BingkangShi/rooftop-lab
```

---

### D. OpenAI Codex (CLI & Desktop App)

Add `rooftop-lab` to `~/.codex/config.toml` (native Codex plugin metadata is also bundled at `.codex-plugin/` and `adapters/codex`):
```toml
[mcp_servers.rooftop-lab]
command = "npx"
args = ["-y", "rooftop-lab"]
```

---

### E. Hermes Agent & OpenClaw

Use the bundled adapter in `adapters/hermes` or register the stdio MCP server in `~/.hermes/config.yaml`:
```yaml
mcp_servers:
  rooftop-lab:
    command: npx
    args:
      - "-y"
      - "rooftop-lab"
```

---

## Core Tools & Capabilities / 核心能力总览

| Capability | Identifier | Description |
| :--- | :--- | :--- |
| **Quant Factor & Strategy Lab** | `rooftop_quant_lab` | Factor & strategy mining, heterogeneous skill DAG inspection, historical sandbox backtesting, and performance attribution (`量化因子与策略挖掘回测`). |
| **Causal Event Forecasting** | `rooftop_event_forecast` | Macro & sector causal event graph construction and multi-agent scenario simulation (`因果事件图谱与多智能体推演`). |
| **Financial Evidence Library** | `rooftop_finance_library` | Hybrid semantic + exact keyword retrieval across financial statements, corporate filings, research reports, and creator evidence (`财经证据资料库混合检索`). |
| **DSH Data Backend LLM Provider** | `RoofTop Lab (数据后端)` | Exposes Data Backend LLM models directly inside DSH's `/model` selector without exposing upstream raw API keys. |
| **DSH 4-View Visual Workspace** | `/rooftop-lab/*` | Interactive DSH sidebar & workspace views (`总览`, `回测`, `事件预测`, `财经资料库`) + pure-SVG 1.1 heterogeneous skill visualizer. |

---

## License

MIT License — RoofTop Lab Team.
