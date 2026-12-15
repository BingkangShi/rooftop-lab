# 第 1 章：五大客户端入口、顶部五大视图、K线筹码看板与一键更新

**RoofTop Lab** 是运行于 **Windows** 与 **macOS** 的跨平台量化与事件投研插件，直接复用宿主 Coding Agent 自身配置的大模型（LLM），通过 4 个原生 MCP 工具与顶部五大可视化视图闭环驱动投研。

---

## 1.1 五大 Agent App 如何打开 RoofTop Lab 界面

五大客户端宿主 UI 形态不同，请按当前使用的客户端入口打开面板：

| Agent App | 宿主 UI 入口 | 打开方式 | 查看已装插件 / 技能 |
| :--- | :--- | :--- | :--- |
| **DeepSeek Harness (DSH)** | 侧边栏原生插件页 | 在 DSH 侧边栏直接打开 **RoofTop Lab** 插件页 | DSH 插件管理列表 |
| **Google Antigravity** | 右侧 MCP App 面板 | 点击左侧全局栏 / 右侧辅栏 `+` 中的 **RoofTop Lab**，或在对话中调用 `rooftop_open_panel` | Antigravity Plugins Manager |
| **OpenAI Codex App** | 右侧 In-App Browser 侧边栏（非对话内嵌小窗） | 1. 先打开/选中任意本地工作区（避免点「立即试用」报“无法加载工作空间设置”）；<br>2. 在对话中要求调用 `rooftop_open_panel`（如打开总览/回测/事件预测），Codex 自动通过内置 `@browser` 在右侧边栏展开五视图面板 | Codex 左侧 **Plugins / 插件** 与 MCP 设置 |
| **腾讯 WorkBuddy** | 右侧产物 / MCP 面板 | 在对话中要求调用 `rooftop_open_panel`，右侧面板自动展开交互界面并在对话中生成可重开卡片 | 左侧 **「专家 → 技能 → 已安装」** 查看 7 个技能；查看隐藏插件页：Windows 执行 `Start-Process "workbuddy://plugins"`，macOS 执行 `open "workbuddy://plugins"` |
| **Hermes Agent** | 独立右侧工作区面板 | 点击底部状态栏右下角 **`RoofTop Lab :18765`** 芯片即可展开与 DSH 对齐的五视图面板 | Windows `%LOCALAPPDATA%\hermes`（或 `%USERPROFILE%\.hermes`）；macOS `~/.hermes` |

> **统一浏览器大屏兜底**：任意客户端拉起本地服务后，浏览器访问 `http://127.0.0.1:18765/?view=overview`（登录与会员页 `?mode=plugin-settings&view=userinfo`）；若 `:18765` 端口被占用，Windows/macOS 运行时会自动顺延至可用本地端口并自动绕过系统代理。

---

## 1.2 顶部导航栏、五大视图与四大原生工具

1. **五大顶层标签页**：
   - **`总览`**（`overview`）：全球实时行情、中美主权国债收益率与利差、运行中盯盘策略（上限 10 个）。
   - **`因子&策略市场`**（`market`）：官方因子（如 `60日均线突破因子`）与官方策略（`1..8-original` / `1..8-newest`），点击 **`⭐ 收藏并使用`** 复制至本机 `user` 域。
   - **`回测`**（`strategy`）：聚焦 **`策略回测`** 与 **`因子回测`**，内置可拖拽缩放框架图画布与 **`⚡ 使用这个策略进行盯盘`** 按钮（数据分析 Skill 测试由 `infra` 域 `rooftop-data-skill-tester` 提供）。
   - **`事件预测`**（`graphs`）：因果事件图谱、右侧常驻节点详情栏（`核心推演 / 聚类总览 / 全图`）、多角色情景博弈与历史截止日评测。
   - **`财经资料库`**（`reports`）：`Graph` 语义图谱与 `List` 列表双视图检索研报、财报公告、宏观快讯与创作者证据并读全文。
2. **顶栏右侧控件**：`🔍 查找`、`RoofTop MCP服务器：<连接状态>`、可点击 `用户名`（`插件设置 → 用户信息`：仅展示 `用户名`、`注册时间`、`会员管理`）、可点击 `会员等级`、`⚙️ 插件设置` 及新版本提示。
3. **四大原生工具**：`rooftop_quant_lab`、`rooftop_event_forecast`、`rooftop_finance_library`、`rooftop_open_panel`（参数 `view`：`overview` / `market` / `strategy` / `graphs` / `reports` / `search` / `plugin-settings`）。

---

## 1.3 `总览` 与全周期 K 线动态筹码看板

1. 在顶栏 **`总览`** 点击任意标的行情卡片，进入独立全页 **K 线看板**（支持 `分时`、`5日`、`1月`..`1年` 及多档分钟/日/周/月/季/年周期）。
2. 右侧 120 分箱动态筹码分布图与左侧 K 线价格纵轴 **100% 像素级对齐**；鼠标十字光标移至任意历史 K 线时，右侧实时重算该历史时刻的因果筹码结构（获利盘比例、平均成本、90%/70% 集中度，零前视泄漏）。

---

## 1.4 免翻墙一键更新（3 种方式任选）

1. **界面一键更新**：在任意客户端打开 RoofTop Lab → 顶栏 `发现新版本` 提示或 `⚙️ 插件设置 → 版本与更新` → 点击 **「立即更新插件」**（优先走国内 `npmmirror`，异常时自动回退至数据后端直连通道，无损保留个人配置与用户域策略）。
2. **对话一句话更新**：在任意 5 款 Agent App 中直接说 **「检查并更新 RoofTop Lab 插件」**（Agent 自动调用 `plugin_update_check` / `plugin_update_apply`）。
3. **终端一行命令更新（国内免翻墙）**：
   ```bash
   npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update
   ```
   仅更新本机已安装的 Agent App，无损保留 `skills/user/`、`config/`、`data_lake/` 并自动平滑重启本地服务。

---

## 1.5 双平台快速自检（完整 Win/macOS 差异见第 6 章）

- **Windows（PowerShell）**：运行时位于 `%USERPROFILE%\.rooftop-lab\runtime`，Python 虚拟环境位于 `%USERPROFILE%\.rooftop-lab\venv\Scripts\python.exe`。
  ```powershell
  npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest doctor
  cd "$env:USERPROFILE\.rooftop-lab\runtime"; & "$env:USERPROFILE\.rooftop-lab\venv\Scripts\python.exe" -m app.cli --json data status
  ```
- **macOS（Terminal / zsh）**：运行时位于 `~/.rooftop-lab/runtime`，Python 虚拟环境位于 `~/.rooftop-lab/venv/bin/python3`。
  ```zsh
  npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest doctor
  cd ~/.rooftop-lab/runtime && ~/.rooftop-lab/venv/bin/python3 -m app.cli --json data status
  ```
