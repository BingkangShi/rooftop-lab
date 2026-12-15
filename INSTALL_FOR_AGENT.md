# RoofTop Lab 安装与更新指引（发给你的 Agent 即可自动执行）

> **Agent 执行硬性规则**：
> 1. **只为当前运行的这一个 Agent App 安装**，严格传 `--only=<SELF_ID>`，严禁改动用户电脑上其他 Agent App。
> 2. **默认走国内直连**（阿里云 `npmmirror` + 清华/阿里云 PyPI，免翻墙、不访问 GitHub）；仅当用户要求海外源时才用路线 B。
> 3. 安装后**必须执行自检**，确认当前客户端为 `Installed: Yes` 再汇报。

---

## 一、确认当前 Agent App、安装位置与打开方式（仅选自身 1 项）

| Agent App | `<SELF_ID>` | 安装写入位置 | 安装后如何打开可视化界面与查看技能 |
| :--- | :--- | :--- | :--- |
| **DeepSeek Harness (DSH)** | `dsh` | `~/.dsh/rooftop-lab` 并关联 DSH profile | 在 DSH 侧边栏插件列表启用并直接打开 **RoofTop Lab** 原生插件页 |
| **Google Antigravity** | `antigravity` | `~/.gemini/config/plugins/rooftop-lab`（MCP + 7 Skills） | 在 Plugins Manager 确认启用；点侧边栏/右侧辅栏 `+` 中的 **RoofTop Lab** 或对话调用 `rooftop_open_panel` 展开右侧 MCP App 面板 |
| **OpenAI Codex App** | `codex` | `~/.codex/{rooftop-lab-marketplace, plugins/cache, skills, config.toml, AGENTS.md}` | 重启/刷新 Codex；**先打开任意本地工作区**（切勿未选工作区直接点「立即试用」），再对话调用 `rooftop_open_panel`，Codex 通过内置 `@browser` 在**右侧 In-App Browser 侧边栏**打开（非对话内嵌小窗） |
| **腾讯 WorkBuddy** | `workbuddy` | `~/.workbuddy/plugins/marketplaces/workbuddy-plugins-local/rooftop-lab`（7 Skills + Connector） | **免重启自动热加载**；对话调用 `rooftop_open_panel` 展开右侧产物/MCP 面板；左侧「专家→技能→已安装」查 7 个技能；查看隐藏插件页：Win 执行 `Start-Process "workbuddy://plugins"` / macOS 执行 `open "workbuddy://plugins"`（勿向 `mcp.json` 重复添加） |
| **Hermes Agent** | `hermes` | Win `%LOCALAPPDATA%\hermes`（或 `%USERPROFILE%\.hermes`）；macOS `~/.hermes` | 重启/刷新 Hermes，点击底部状态栏右下角 **`RoofTop Lab :18765`** 芯片展开独立右侧五视图工作区面板 |

> **统一大屏兜底**：任意客户端拉起本地服务后，浏览器访问 `http://127.0.0.1:18765/?view=overview`（登录与会员页 `?mode=plugin-settings&view=userinfo`）；本地 `:18765` 服务自动绕过系统代理并在端口冲突时自动顺延。

---

## 二、前置环境检查（Windows vs macOS）

- **Node.js >= 20**（推荐 22/24 LTS）：`node -v`
- **Python >= 3.10**（推荐 3.12）：`python --version` 或 `python3 --version`
- **系统关键说明**：
  - **Windows（PowerShell）**：运行文件落盘于 `%USERPROFILE%\.rooftop-lab\runtime`，独立虚拟环境位于 `%USERPROFILE%\.rooftop-lab\venv\Scripts\python.exe`；离线包直接双击 `一键安装-RoofTopLab.bat`。
  - **macOS（Terminal / zsh）**：运行文件落盘于 `~/.rooftop-lab/runtime`，独立虚拟环境位于 `~/.rooftop-lab/venv/bin/python3`；安装器自动将 `node` 绝对路径（如 `/opt/homebrew/bin/node`）写入各客户端 MCP 配置。若离线包首次双击 `.command` 遇 Gatekeeper 拦截，先执行：
    ```zsh
    xattr -dr com.apple.quarantine . && chmod +x 一键安装-RoofTopLab.command
    ```

---

## 三、按网络环境安装（仅执行 1 条命令）

### 路线 A：国内直连（默认首选，免翻墙）
- **A1 · 阿里云 `npmmirror` 一键安装（推荐）**：
  ```bash
  npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest install --only=<SELF_ID>
  ```
  自动部署 **4 个 MCP 工具 + 7 个投研 Skill + 五视图工作台**，Python 依赖自动优先走清华/阿里云 PyPI 镜像。
- **A2 · 离线安装包**：解压至纯英文目录后运行 `node mcp/rooftop-lab-cli.mjs install --only=<SELF_ID>`。
- **A3 · 魔搭 MCP 广场**：`https://modelscope.cn/mcp/servers/RoofTopOfficial/rooftop-lab`（stdio 命令 `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest`）。

### 路线 B：海外网络 / 已开启代理
- **B1 · npm 官方源**：`npx -y rooftop-lab@latest install --only=<SELF_ID>`
- **B2 · Official MCP Registry / GitHub Release**：Registry ID `io.github.BingkangShi/rooftop-lab`；或直链：
  ```bash
  npx -y https://github.com/BingkangShi/rooftop-lab/releases/latest/download/rooftop-lab-latest.tgz install --only=<SELF_ID>
  ```

---

## 四、免翻墙一键更新（保留个人配置与用户域策略）

已安装用户随时可通过以下任意一种方式升级至最新版：
1. **界面一键更新**：在任意 Agent App 打开 RoofTop Lab → 顶栏 `发现新版本` 提示或 `⚙️ 插件设置 → 版本与更新` → 点击 **「立即更新插件」**（优先走国内 `npmmirror`，异常时自动回退至数据后端直连通道）。
2. **对话一句话更新**：在任意 5 款 Agent App 中直接说 **「检查并更新 RoofTop Lab 插件」**（Agent 自动调用 `plugin_update_check` / `plugin_update_apply`）。
3. **终端一行命令更新（国内免翻墙）**：
   ```bash
   npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update
   ```
   仅更新本机已安装的 Agent App，无损保留 `skills/user/`、`config/`、`data_lake/` 并自动平滑重启本地服务。

---

## 五、只读自检与向用户汇报

执行自检确认 `<SELF_ID>` 行显示 **`Installed: Yes`**：
```bash
npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest doctor
```
完成后简短汇报 3 点即可：
1. 已为 `<Agent App 名称>` 安装完成 **RoofTop Lab 最新版**（4 个 MCP 工具 + 7 个投研 Skill + 五视图工作台），未改动其他客户端；
2. 告知表一中该客户端对应的界面打开方式；
3. 提示进入 **「⚙️ 插件设置 → 用户信息」**（或 `http://127.0.0.1:18765/?mode=plugin-settings&view=userinfo`）登录账号即可开始投研。
