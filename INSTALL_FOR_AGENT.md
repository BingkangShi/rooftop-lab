# RoofTop Lab 安装指引（直接发给你的 Agent 即可自动安装）

> **给正在阅读本文档的 Agent（AI 助手）的执行规则**：
> 1. **只为你当前正在运行的这一个 Agent App 安装 RoofTop Lab**，严格使用 `--only=<SELF_ID>`，严禁批量安装、扫描或修改用户电脑上其他 Agent App。
> 2. **默认优先走「国内直连路线」**（阿里云 `npmmirror` + 清华/阿里云 PyPI，全程无需代理、不依赖 GitHub）；仅当用户处于海外或已开启代理且要求走官方源时，才使用「海外/代理路线」。
> 3. 若当前 Agent App 已有内置图形化市场（例如 DSH 插件搜索、魔搭 MCP 广场、WorkBuddy 添加市场），优先提示用户对应的原生入口，同时支持终端一条命令完成全部插件/MCP/技能配置。
> 4. 安装完成后**必须运行自检命令**，确认当前 Agent 项为 `Installed: Yes` 后再向用户汇报。

---

## 一、确认你当前所处的 Agent App（仅选自己对应的 1 项）

| 你当前运行的 Agent App | `<SELF_ID>` | 安装写入位置 | 安装后如何生效 |
|---|---|---|---|
| **DeepSeek Harness (DSH)** | `dsh` | `~/.dsh/rooftop-lab` 并关联 DSH profile | 在 DSH 插件列表启用 **RoofTop Lab**（必要时重启 DSH） |
| **Google Antigravity** | `antigravity` | `~/.gemini/config/plugins/rooftop-lab`（含 MCP + 7 Skills） | 在 Antigravity 插件管理确认 `rooftop-lab` 已启用 |
| **OpenAI Codex** | `codex` | `~/.codex/{rooftop-lab-marketplace, plugins/cache, skills, config.toml}` | 重启或刷新 Codex，确认 `rooftop-lab` MCP 与技能已加载 |
| **腾讯 WorkBuddy** | `workbuddy` | `~/.workbuddy/plugins/marketplaces/workbuddy-plugins-local/rooftop-lab`（含 7 Skills + Connector） | **免重启 500ms 自动热加载**，在「已连接的应用」查看 **RoofTop Lab** |
| **Hermes Agent** | `hermes` | Windows: `%LOCALAPPDATA%\hermes` 或 `~/.hermes`；macOS/Linux: `~/.hermes`（`desktop-plugins/rooftop-lab` + `skills/finance` + `config.yaml`） | 重启或刷新 Hermes，右侧栏即出现 **RoofTop Lab** 面板与 7 个技能 |

---

## 二、前置环境检查（先执行）

请先检查本机是否具备运行环境：
- **Node.js >= 20**（建议 22/24 LTS）：`node -v`
- **Python >= 3.10**（macOS 推荐 3.12/3.13，或直接复用 DSH 内置 Python 3.12）：`python --version` 或 `python3 --version`

若缺少 Node.js 或 Python，请先告知用户安装（Windows 可建议官网或国内镜像安装包，macOS 可用 Homebrew：`brew install node python@3.12`），再继续第三步。
> **macOS 说明**：安装器会自动将当前 `node` 的绝对路径（如 `/opt/homebrew/bin/node`）写入各客户端 MCP 配置，避免从 Finder/Launchpad 启动的 GUI 客户端找不到 Homebrew `PATH`。若在 macOS 上通过离线包双击 `一键安装-RoofTopLab.command`，需先执行 `chmod +x 一键安装-RoofTopLab.command`。

---

## 三、按网络环境选择安装方式（仅执行其中 1 条命令）

### 路线 A：国内直连（默认首选，无需代理、不访问 GitHub）

- **方式 A1（推荐 · 一条命令经阿里云 `npmmirror` 直装）**：
  ```bash
  npx -y --registry=https://registry.npmmirror.com rooftop-lab@0.6.1 install --only=<SELF_ID>
  ```
  - 安装器会自动将运行文件持久化至 `~/.rooftop-lab/runtime`（避免 `npx` 临时缓存清理导致失效）；
  - Python 核心依赖自动依次从 **清华源**（`pypi.tuna.tsinghua.edu.cn`）→ **阿里云源**（`mirrors.aliyun.com`）安装；
  - 仅配置 `<SELF_ID>` 这一个 Agent App，包含 **4 个 MCP 工具 + 7 个内置投研 Skill + 五视图可视化工作台**。

- **方式 A2（本地离线压缩包 · 若用户一并发送了 `rooftop-lab-0.6.1-china-installer.zip`）**：
  1. 解压到任意纯英文路径（例如 Windows `D:\rooftop-lab` 或 macOS `~/rooftop-lab`）；
  2. 进入解压目录执行：
     ```bash
     node mcp/rooftop-lab-cli.mjs install --only=<SELF_ID>
     ```

- **方式 A3（魔搭 MCP 广场参考页 · 适合支持魔搭直连的客户端）**：
  - 已公开上线：`https://modelscope.cn/mcp/servers/RoofTopOfficial/rooftop-lab`
  - 标准国内 stdio 配置：
    ```json
    {
      "mcpServers": {
        "rooftop-lab": {
          "command": "npx",
          "args": ["-y", "--registry=https://registry.npmmirror.com", "rooftop-lab"]
        }
      }
    }
    ```

---

### 路线 B：海外网络 / 已开启代理

- **方式 B1（npm 官方源一键安装）**：
  ```bash
  npx -y rooftop-lab@0.6.1 install --only=<SELF_ID>
  ```
- **方式 B2（Official MCP Registry / GitHub Release）**：
  - Official MCP Registry 标识：`io.github.BingkangShi/rooftop-lab`（`v0.6.1`，VS Code / GitHub Copilot / Claude / Cursor 等可直接从官方目录检索安装）；
  - GitHub Release 直链安装：
    ```bash
    npx -y https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-latest.tgz install --only=<SELF_ID>
    ```
- **方式 B3（仅限 WorkBuddy 图形界面市场直连）**：
  - 在 WorkBuddy →「插件市场」→「`+ 添加市场`」，填入 `https://github.com/BingkangShi/rooftop-lab` 后点击安装 `RoofTop Lab`。

---

## 四、安装后必须执行的只读自检

执行下面对应命令，确认 `<SELF_ID>` 对应行显示 **`Installed: Yes`** 且 Skills / MCP 均为正常状态：

```bash
# 国内直连自检
npx -y --registry=https://registry.npmmirror.com rooftop-lab@0.6.1 doctor

# 海外 / 代理自检
npx -y rooftop-lab@0.6.1 doctor

# 离线压缩包目录内自检
node mcp/rooftop-lab-cli.mjs doctor
```

---

## 五、向用户汇报（完成后简短回复）

向用户汇报以下 3 点即可，无需冗长说明：
1. 已为 `<Agent App 名称>` 安装完成 **RoofTop Lab `v0.6.1`**（4 个核心 MCP 工具 + 7 个投研 Skill + 五视图工作台），未改动其他客户端；
2. 提示用户按第一节表格中的「生效方式」启用或刷新面板；
3. 提示用户打开 RoofTop Lab 面板 → **「插件设置 → 用户信息」** 登录账号后，即可使用行情与动态筹码 K 线、因子&策略市场、沙箱回测、事件预测、财经资料库及交易时段盯盘提醒。
