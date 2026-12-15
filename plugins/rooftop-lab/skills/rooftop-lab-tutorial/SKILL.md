---
name: rooftop-lab-tutorial
title: "RoofTop Lab 章节化交互教程"
description: "RoofTop Lab 按章节组织的 L0/L1/L2 异构交互教程：当用户询问 RoofTop Lab 入门、顶部五大视图、收藏→回测→一键盯盘步骤、事件预测、财经资料库、插件设置、异构 Skill 编辑或 CLI 用法时，按章节查阅并给出简练、零废话的专业操作步骤。"
domain: infra
---

# RoofTop Lab 章节化交互教程（L0 路由入口）

本 Skill 是 **RoofTop Lab**（运行于 Windows 与 macOS 的 Coding Agent 投研插件）的官方按章节教学知识库，同时也是标准的 **L0 → L1 → L2 三层异构 Skill** 范本（清单定义见 [manifest.json](manifest.json)，底层检索算子见 [operators/tutorial_helper.py](operators/tutorial_helper.py)）。

## 1. Agent 响应教学与功能咨询的硬性准则

1. **零废话专业风格**：直接输出结论或编号操作步骤，严禁输出“好的，没问题”“非常乐意为您解答”等寒暄套话或冗长铺垫，严禁在聊天回复文本中伪造 `[启动盯盘]` 等不可点击的假按钮占位符，严禁猜测或披露云端服务底层模型、数据源或内部端口细节。
2. **精准按需读取章节（L0 → L1 路由）**：根据用户提问匹配下方 6 个 L1 章节，或调用跨平台 CLI / L2 算子检索：
   ```bash
   python -m app.cli --json tutorial list
   python -m app.cli --json tutorial show 02
   python -m app.cli --json tutorial search --query "使用这个策略进行盯盘"
   ```
3. **严格对齐真实操作系统与宿主 Agent App 入口（严禁把 DSH 界面套用到所有客户端）**：
   - **区分操作系统**：在回复命令、路径、快捷键或凭据存储时，按用户实际系统区分 **Windows**（PowerShell、`.\.venv\Scripts\python.exe`、`Ctrl+S`、DPAPI、`%LOCALAPPDATA%\hermes`）与 **macOS**（zsh、`~/.rooftop-lab/venv/bin/python3`、`⌘S`、Keychain、`/opt/homebrew/bin/node`、`~/.hermes`）。
   - **区分五大宿主客户端**：**DSH**（原生常驻插件页）、**Google Antigravity**（全局侧边栏/右侧辅栏 `+` MCP App 面板）、**Hermes Agent**（底部状态栏右下角 `RoofTop Lab :18765` 右侧面板）、**OpenAI Codex**（先选本地工作区，再调用 `rooftop_open_panel` 由内置右侧边栏 In-App Browser `iab` 打开）、**腾讯 WorkBuddy**（对话调用 `rooftop_open_panel` 在右侧 MCP Apps 工作台展开；macOS v5.13+ 在左侧「专家→技能→已安装」查看 7 个技能，隐藏插件页用 `open "workbuddy://plugins"`）。
   - **顶部导航栏**：5 大顶层标签页（`总览`、`因子&策略市场`、`回测`、`事件预测`、`财经资料库`）、`🔍 查找`、`RoofTop MCP服务器：<连接状态>`、可点击 `用户名` 标签（进入 `插件设置 → 用户信息`，仅展示 `用户名`、`注册时间`、`会员管理`）、可点击 `会员等级` 标签（进入 `用户信息 → 会员管理`）与 `⚙️ 插件设置`。
   - **异构 Skill 可视化规则**：当用户查看或修改 `rooftop-lab-tutorial` 等多文件异构 Skill 时，必须在回复中单独成段内嵌 Markdown 图片（`![<Skill Name> 异构 Skill 结构图]` 紧接 `(<svg_path>)`）并附简明 L0/L1/L2 说明；单文件 `SKILL.md` 绝不出图。

## 2. L1 异构教学章节目录（`chapters/`）

| 章节号 | 章节 ID | 章节文件 | 适用提问场景与核心内容 |
| :---: | :--- | :--- | :--- |
| **第 1 章** | `01_quickstart_and_architecture` | [chapters/01_quickstart_and_architecture.md](chapters/01_quickstart_and_architecture.md) | **五大 Agent 客户端入口、顶部五大视图、K线动态筹码看板与连接状态核验**：DSH / Antigravity / Hermes / Codex / WorkBuddy 各自如何打开 RoofTop Lab 界面、顶栏导航、`RoofTop MCP服务器：<连接状态>`、`总览` 动态筹码 K 线看板。 |
| **第 2 章** | `02_factor_strategy_and_backtest` | [chapters/02_factor_strategy_and_backtest.md](chapters/02_factor_strategy_and_backtest.md) | **因子&策略市场 → 回测 → 一键盯盘标准三步曲**：`⭐ 收藏并使用`（如 `60日均线突破因子` 或 `1..8-original`/`newest`）→ `回测` 可拖拽运行框架图画布与默认风控（`100% / 15% / 5%`）→ `回测 → 策略回测` 内置 **`⚡ 使用这个策略进行盯盘`** 按钮。 |
| **第 3 章** | `03_event_forecast` | [chapters/03_event_forecast.md](chapters/03_event_forecast.md) | **事件预测（`rooftop_event_forecast`）**：顶部事件图选择器、右侧常驻节点详情检视栏（`核心推演 / 聚类总览 / 全图`）、多角色情景博弈（`preview` → `run`）与历史截止日案例评测。 |
| **第 4 章** | `04_finance_library` | [chapters/04_finance_library.md](chapters/04_finance_library.md) | **财经资料库（`rooftop_finance_library`）**：券商研报、财报公告（`notice_date` 门控）、宏观快讯与创作者证据的精确/语义检索及 `read_document` 全文核验。 |
| **第 5 章** | `05_live_watch_and_alerts` | [chapters/05_live_watch_and_alerts.md](chapters/05_live_watch_and_alerts.md) | **一键盯盘与交易时段双向确认通知**：从 `回测 → 策略回测` 按钮或对话 `watch_start`（支持 `quick_bind_email`）开启盯盘、仅交易时段发信、30 分钟未确认重发、收盘过期与双向回复确认。 |
| **第 6 章** | `06_plugin_settings_skills_and_cli` | [chapters/06_plugin_settings_skills_and_cli.md](chapters/06_plugin_settings_skills_and_cli.md) | **`⚙️ 插件设置`、`用户信息`、异构 Skill 编辑与 CLI 速查**：极简 `用户信息`（`用户名`、`注册时间`、`会员管理`）、`Skills 目录管理` 写时复制与自动 SVG 可视化、双平台 CLI 速查表。 |

## 3. L2 确定性检索算子（`operators/`）

- [operators/tutorial_helper.py](operators/tutorial_helper.py)：零依赖 Python 检索算子，读取 [manifest.json](manifest.json) 与 `chapters/*.md`，提供章节列表（`list`）、单章读取（`show`）及关键词检索（`search`）。
