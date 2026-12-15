---
name: rooftop-lab-tutorial
title: "RoofTop Lab 章节化交互教程"
description: "RoofTop Lab 按章节组织的 L0/L1/L2 异构交互教程：当用户询问 RoofTop Lab 入门、顶部五大视图、收藏→回测→一键盯盘步骤、事件预测、财经资料库、插件设置、一键更新、异构 Skill 编辑或 CLI 用法时，按章节查阅并给出简练、零废话的专业操作步骤。"
domain: infra
---

# RoofTop Lab 章节化交互教程（L0 路由入口）

本 Skill 是 **RoofTop Lab**（运行于 Windows 与 macOS 的 Coding Agent 投研插件，全面覆盖 DSH / Antigravity / Codex / WorkBuddy / Hermes 五大客户端）的官方分章教学知识库，采用 **L0 → L1 → L2 三层异构 Skill** 结构（清单见 [manifest.json](manifest.json)，检索算子见 [operators/tutorial_helper.py](operators/tutorial_helper.py)）。

## 1. Agent 教学与咨询响应硬性准则

1. **零废话专业风格**：直接给出结论或编号步骤，严禁寒暄铺垫；严禁在聊天文本中伪造 `[启动盯盘]` 等不可点击的假按钮占位符；严禁猜测或披露云端服务底层流程、模型、上游数据源、内部端口或沙箱实现细节。
2. **按需路由章节（L0 → L1）**：按用户问题直接读取下方对应章节，或运行跨平台 CLI 检索：
   ```bash
   python -m app.cli --json tutorial list
   python -m app.cli --json tutorial show 02
   python -m app.cli --json tutorial search --query "使用这个策略进行盯盘"
   ```
3. **严格区分操作系统与五大宿主客户端（绝不把 DSH 入口套用到全部客户端）**：
   - **Windows vs macOS**：Windows 路径 `%USERPROFILE%\.rooftop-lab\runtime` + `%USERPROFILE%\.rooftop-lab\venv\Scripts\python.exe`、PowerShell、`Ctrl+S`、DPAPI、`%LOCALAPPDATA%\hermes`；macOS 路径 `~/.rooftop-lab/runtime` + `~/.rooftop-lab/venv/bin/python3`、Terminal (zsh)、`⌘S`、Keychain、`~/.hermes`。完整差异见第 6 章。
   - **五大宿主 UI 入口**：**DSH**（侧边栏原生插件页）、**Google Antigravity**（右侧 MCP App 面板）、**OpenAI Codex App**（先选本地工作区，再调用 `rooftop_open_panel` 在右侧 In-App Browser 侧边栏打开，非对话内嵌小窗）、**腾讯 WorkBuddy**（对话调用 `rooftop_open_panel` 在右侧产物/MCP 面板展开）、**Hermes Agent**（点击底部状态栏右下角 `RoofTop Lab :18765` 芯片打开独立工作区面板）。
   - **顶部导航栏**：五大标签页（`总览`、`因子&策略市场`、`回测`、`事件预测`、`财经资料库`）、`🔍 查找`、`RoofTop MCP服务器：<连接状态>`、可点击 `用户名`（`插件设置 → 用户信息`：仅展示 `用户名`、`注册时间`、`会员管理`）、可点击 `会员等级` 与 `⚙️ 插件设置`。
4. **异构 Skill 自动 SVG 可视化契约**：查看、创建或修改多文件异构 Skill（`is_heterogeneous == true`）时，必须在回复中单独成段内嵌正斜杠路径 Markdown 图片（`![<Skill 名称> 异构 Skill 结构图](<svg_path>)`）并附简明 L0/L1/L2 拓扑摘要；单文件 `SKILL.md` 绝不出图。

## 2. L1 异构教学章节目录（`chapters/`）

| 章节 | 章节 ID | 文件 | 核心覆盖主题 |
| :---: | :--- | :--- | :--- |
| **第 1 章** | `01_quickstart_and_architecture` | [chapters/01_quickstart_and_architecture.md](chapters/01_quickstart_and_architecture.md) | 五大客户端界面入口、顶部五大视图、K 线动态筹码看板、免翻墙一键更新与状态自检 |
| **第 2 章** | `02_factor_strategy_and_backtest` | [chapters/02_factor_strategy_and_backtest.md](chapters/02_factor_strategy_and_backtest.md) | `因子&策略市场`（`⭐ 收藏并使用`）→ `回测`（默认风控 `100% / 15% / 5%`）→ 一键盯盘标准三步曲 |
| **第 3 章** | `03_event_forecast` | [chapters/03_event_forecast.md](chapters/03_event_forecast.md) | `事件预测`（`rooftop_event_forecast`）：事件图谱、节点详情栏、多角色情景博弈与截止日评测 |
| **第 4 章** | `04_finance_library` | [chapters/04_finance_library.md](chapters/04_finance_library.md) | `财经资料库`（`rooftop_finance_library`）：研报、公告、宏观快讯、创作者证据检索与全文核验 |
| **第 5 章** | `05_live_watch_and_alerts` | [chapters/05_live_watch_and_alerts.md](chapters/05_live_watch_and_alerts.md) | 一键盯盘、交易时段发信、A 股 T+1 卖出锁定、双向回复关键词（`收到`/`yes` 与 `不接受`/`No`）与云端同步边界 |
| **第 6 章** | `06_plugin_settings_skills_and_cli` | [chapters/06_plugin_settings_skills_and_cli.md](chapters/06_plugin_settings_skills_and_cli.md) | `⚙️ 插件设置`、云端同步 vs 本机隐私边界、一键更新、异构 Skill 规范、Win/macOS 完整差异与 CLI 速查 |

## 3. L2 确定性检索算子（`operators/`）

- [operators/tutorial_helper.py](operators/tutorial_helper.py)：零依赖 Python 检索算子，读取 [manifest.json](manifest.json) 与 `chapters/*.md`，提供 `list`、`show` 与 `search`。
