# RoofTop Lab 安装与使用指引（发给你的 Agent 即可自动安装）

> **给正在阅读本文档的 Agent（AI 助手）的硬性执行规则**：
> 1. **只为你当前正在运行的这一个 Agent App 安装 RoofTop Lab**，严格传 `--only=<SELF_ID>`，严禁批量安装、扫描或改动用户电脑上其他 Agent App。
> 2. **默认优先走「国内直连路线」**（阿里云 `npmmirror` + 清华/阿里云 PyPI，免翻墙、不依赖 GitHub）；仅当用户处于海外或明确要求官方源时才使用路线 B。
> 3. 安装完成后**必须运行 `doctor` 自检**，确认当前客户端对应行显示 `Installed: Yes` 后再向用户简短汇报。

---

## 一、确认当前 Agent App、安装位置与打开方式（仅选自身 1 项）

| Agent App | `<SELF_ID>` | 安装写入位置 | 安装后如何打开五视图界面与查看技能 |
| :--- | :--- | :--- | :--- |
| **DeepSeek Harness (DSH)** | `dsh` | `~/.dsh/rooftop-lab` 并关联 DSH profile | 在 DSH 侧边栏插件列表启用并直接打开 **RoofTop Lab** 原生插件页 |
| **Google Antigravity** | `antigravity` | `~/.gemini/config/plugins/rooftop-lab`（MCP + Rules + 7 Skills） | 在 Plugins Manager 确认启用；点击左侧栏 / 右侧辅栏 `+` 中的 **RoofTop Lab**，或在对话中调用 `rooftop_open_panel` 展开 1:1 DSH 右侧 MCP App 面板 |
| **OpenAI Codex App** | `codex` | `~/.codex/{rooftop-lab-marketplace, plugins/cache, skills, config.toml, AGENTS.md}` | 重启/刷新 Codex → **先选中任意本地工作区**（勿在未选工作区时点「立即试用」）→ 对话要求打开 RoofTop Lab 触发 `rooftop_open_panel`，Codex 通过内置 `@browser` 在**右侧 In-App Browser 侧边栏**直接展开 1:1 DSH 五视图工作台（含顶栏 `⚙️ 插件设置`） |
| **腾讯 WorkBuddy** | `workbuddy` | `~/.workbuddy/plugins/marketplaces/workbuddy-plugins-local/rooftop-lab`（7 Skills + Connector + MCP App） | **免重启 500ms 自动热重载** → 对话要求打开 RoofTop Lab 触发 `rooftop_open_panel`，右侧工作区自动展开 1:1 DSH **MCP Apps 交互面板**并在对话内固定可重开卡片；左侧 **「专家 → 技能 → 已安装」** 查 7 个技能；查看隐藏插件页：Win 执行 `Start-Process "workbuddy://plugins"` / macOS 执行 `open "workbuddy://plugins"`（**切勿手动写入 `mcp.json`**） |
| **Hermes Agent** | `hermes` | Win `%LOCALAPPDATA%\hermes`（或 `%USERPROFILE%\.hermes`）；macOS `~/.hermes` | 重启/刷新 Hermes，点击底部状态栏右下角 **`RoofTop Lab :18765`** 芯片展开 1:1 DSH 独立右侧五视图工作区面板 |

> **在 Codex / WorkBuddy 这类无独立插件页的客户端中打开界面的最简方法**：
> - 直接在对话框对 Agent 说：**「打开 RoofTop Lab 总览」**（或指定 `因子&策略市场` / `回测` / `事件预测` / `财经资料库` / `插件设置`），Agent 会自动调用 `rooftop_open_panel` 在右侧边栏展开与 DSH 1:1 对齐的交互式五视图工作台。
> - **统一浏览器大屏兜底**：任意客户端拉起本地服务后，浏览器直接访问 `http://127.0.0.1:18765/?view=overview`（账号登录与会员管理：`http://127.0.0.1:18765/?mode=plugin-settings&view=userinfo`）；本地 `:18765` 自动绕过系统代理，端口冲突时自动顺延。

---

## 二、前置环境检查（Windows & macOS）

执行前先核对运行环境：
- **Node.js >= 20**（推荐 22/24 LTS）：`node -v`
- **Python >= 3.10**（推荐 3.12）：`python --version` 或 `python3 --version`

双平台差异说明：
- **Windows（PowerShell）**：运行文件落盘于 `%USERPROFILE%\.rooftop-lab\runtime`，独立虚拟环境位于 `%USERPROFILE%\.rooftop-lab\venv\Scripts\python.exe`；离线包直接双击 `一键安装-RoofTopLab.bat`。
- **macOS（Terminal / zsh）**：运行文件落盘于 `~/.rooftop-lab/runtime`，独立虚拟环境位于 `~/.rooftop-lab/venv/bin/python3`；安装器自动写入 `node` 绝对路径（如 `/opt/homebrew/bin/node`）。离线包首次双击 `.command` 如遇 Gatekeeper 提示，先执行：
  ```zsh
  xattr -dr com.apple.quarantine . && chmod +x 一键安装-RoofTopLab.command
  ```

---

## 三、按网络环境安装 RoofTop Lab `v0.6.2`（仅执行其中 1 条）

### 路线 A：国内直连（默认首选，无需代理、不访问 GitHub）

- **方式 A1（推荐 · 阿里云 `npmmirror` 一条命令直装）**：
  ```bash
  npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=<SELF_ID>
  ```
  - 运行文件持久化至 `~/.rooftop-lab/runtime`（不受 `npx` 缓存清理影响）；
  - Python 依赖自动优先走 **清华源 → 阿里云源**；
  - 仅配置 `<SELF_ID>` 这一个客户端，内置 **4 大核心 MCP 工具（含实时顶栏状态、16 项事件预测动作与财报/研报检索 CLI）+ 7 个专业投研 Skill + 1:1 DSH 五视图工作台**。

- **方式 A2（本地离线压缩包 · 若一并收到 `rooftop-lab-0.6.2-china-installer.zip`）**：
  1. 解压到任意纯英文路径（例如 Windows `D:\rooftop-lab` 或 macOS `~/rooftop-lab`）；
  2. 进入解压目录执行：
     ```bash
     node mcp/rooftop-lab-cli.mjs install --only=<SELF_ID>
     ```

- **方式 A3（魔搭 ModelScope MCP 广场 · 通用 stdio 客户端）**：
  - 主页：`https://modelscope.cn/mcp/servers/RoofTopOfficial/rooftop-lab`
  - 标准国内 stdio 配置：
    ```json
    {
      "mcpServers": {
        "rooftop-lab": {
          "command": "npx",
          "args": ["-y", "--registry=https://registry.npmmirror.com", "rooftop-lab@latest"]
        }
      }
    }
    ```

### 路线 B：海外网络 / 已开启代理

- **方式 B1（npm 官方源一键安装）**：
  ```bash
  npx -y rooftop-lab@latest install --only=<SELF_ID>
  ```
- **方式 B2（Official MCP Registry / GitHub Release）**：
  - Official MCP Registry 标识：`io.github.BingkangShi/rooftop-lab`（`v0.6.2`）；
  - GitHub Release 直链安装：
    ```bash
    npx -y https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-latest.tgz install --only=<SELF_ID>
    ```
- **方式 B3（WorkBuddy 图形界面市场直连）**：
  - 在 WorkBuddy →「插件市场」→「`+ 添加市场`」，填入 `https://github.com/BingkangShi/rooftop-lab` 后安装 `RoofTop Lab`。

---

## 四、免翻墙无损一键更新（保留个人配置与用户域策略）

已安装用户可随时用以下任一方式升级至最新版（无损保留 `skills/user/`、`config/`、`data_lake/`）：
1. **界面一键更新**：在任意客户端打开 RoofTop Lab → 点击顶栏 `发现新版本` 或 `⚙️ 插件设置 → 版本与更新 → 立即更新插件`（优先 `npmmirror`，异常自动回退数据后端直连通道）。
2. **对话一句话更新**：在任意 5 款 Agent App 直接说 **「检查并更新 RoofTop Lab 插件」**（自动调用 `plugin_update_check` / `plugin_update_apply`）。
3. **终端一行命令更新**：
   ```bash
   npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update
   ```

---

## 五、安装后必须执行的只读自检与汇报

运行自检，确认 `<SELF_ID>` 对应行显示 **`Installed: Yes`** 且 Skills / MCP 状态正常：

```bash
# 国内直连自检
npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest doctor

# 海外 / 代理自检
npx -y rooftop-lab@latest doctor

# 离线包目录内自检
node mcp/rooftop-lab-cli.mjs doctor
```

自检通过后向用户简短汇报以下 3 点即可：
1. 已为 `<Agent App 名称>` 安装完成 **RoofTop Lab `v0.6.2`**（4 大 MCP 工具 + 7 个投研 Skill + 1:1 DSH 五视图工作台），未改动其他客户端；
2. 告知第一节表格中该客户端对应的界面打开方式（Codex / WorkBuddy 直接在对话说「打开 RoofTop Lab 总览」触发 `rooftop_open_panel`）；
3. 提示进入 **「⚙️ 插件设置 → 用户信息」**（或 `http://127.0.0.1:18765/?mode=plugin-settings&view=userinfo`）登录账号后，即可使用行情与动态筹码 K 线、因子&策略市场、25× 提速沙箱回测、因果事件预测、财经资料库及交易时段盯盘提醒。
