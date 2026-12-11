---
name: rooftop-lab-tutorial
title: "RoofTop Lab 章节化交互教程"
description: "RoofTop Lab 按章节组织的 L0/L1/L2 异构交互教程：当用户询问 RoofTop Lab 入门、架构、因子与策略回测、事件预测、财经资料库、实盘交易时段盯盘通知、插件设置、异构 Skill 开发或 CLI 用法时，按章节查阅或调用 tutorial CLI 精准作答。"
domain: infra
---

# RoofTop Lab 章节化交互教程（L0 路由入口）

本 Skill 是 **RoofTop Lab**（运行于 Windows 与 macOS 的 DSH Coding Agent 投研插件）的官方按章节教学知识库，同时也是标准的 **L0 → L1 → L2 三层异构 Skill** 范本（清单定义见 [manifest.json](manifest.json)，底层检索算子见 [operators/tutorial_helper.py](operators/tutorial_helper.py)）。

## 1. Agent 响应教学与使用提问的标准流程

每当用户在 DSH 对话中询问 **“怎么开始用 RoofTop Lab”、“如何回测因子或策略”、“事件预测怎么跑”、“财经资料库如何核验研报”、“怎么配盯盘邮件/微信/飞书通知”、“如何写异构 Skill 或用 CLI”** 时，Agent 必须按以下步骤执行：

1. **精准定位章节（L0 → L1 路由）**：根据用户问题匹配下方 6 个 L1 教学章节，仅按需读取对应章节 Markdown，避免一次性把全部章节塞入上下文。
2. **优先调用 CLI 或 L2 算子检索**：
   - 跨平台统一 CLI（Windows PowerShell / macOS zsh 通用）：
     ```bash
     python -m app.cli --json tutorial list
     python -m app.cli --json tutorial show 01
     python -m app.cli --json tutorial search --query "收藏并使用"
     ```
   - 零依赖 L2 算子直调（离线或独立脚本模式）：
     ```bash
     python skills/infra/rooftop-lab-tutorial/operators/tutorial_helper.py --json list
     python skills/infra/rooftop-lab-tutorial/operators/tutorial_helper.py --json show 02_factor_strategy_and_backtest
     python skills/infra/rooftop-lab-tutorial/operators/tutorial_helper.py --json search --query "30分钟"
     ```
3. **跨平台与可执行回答规范**：
   - 同时标注对应的 **Agent 原生工具**（`rooftop_quant_lab` / `rooftop_event_forecast` / `rooftop_finance_library`）、**DSH 扩展面板**（`总览` / `回测` / `事件预测` / `财经资料库`）或 **DSH 插件设置** 入口。
   - 若涉及命令行操作，根据用户当前操作系统提供对应的 **Windows PowerShell** 或 **macOS zsh** 命令。
   - 若用户要求**查看或分析 `rooftop-lab-tutorial` 自身的 Skill 结构**，须遵循 `rooftop-skill-visualizer` 规范，在回复中嵌入本异构 Skill 的 L0/L1/L2 可视化 SVG 结构图。

## 2. L1 异构教学章节目录（`chapters/`）

| 章节号 | 章节 ID | 章节文件 | 适用提问场景与核心内容 |
| :---: | :--- | :--- | :--- |
| **第 1 章** | `01_quickstart_and_architecture` | [chapters/01_quickstart_and_architecture.md](chapters/01_quickstart_and_architecture.md) | **架构总览与跨平台快速连接**：DSH 插件三大原生工具 + 四视图扩展界面 + 数据后端（`:8770` / EasyTier P2P）在 Windows 与 macOS 上的启动与连接诊断。 |
| **第 2 章** | `02_factor_strategy_and_backtest` | [chapters/02_factor_strategy_and_backtest.md](chapters/02_factor_strategy_and_backtest.md) | **工具一：因子、策略挖掘与回测**：在插件设置“因子&策略市场”点击 `收藏并使用` 复制到用户域、自研因子/策略/数据处理 Skill，以及 `rooftop_quant_lab` 与 `回测` 面板联动验证。 |
| **第 3 章** | `03_event_forecast` | [chapters/03_event_forecast.md](chapters/03_event_forecast.md) | **工具二：事件预测**：因果事件图谱构建、多角色情景博弈推演、价格影响曲线及严格遵守历史信息截止日（`cutoff`）的回溯评测。 |
| **第 4 章** | `04_finance_library` | [chapters/04_finance_library.md](chapters/04_finance_library.md) | **工具三：财经资料库**：券商研报、财报公告、宏观日历与创作者视频/图文证据库的向量语义检索、时序过滤与原文时间戳核验。 |
| **第 5 章** | `05_live_watch_and_alerts` | [chapters/05_live_watch_and_alerts.md](chapters/05_live_watch_and_alerts.md) | **实盘交易时段盯盘与调仓通知**：绑定邮箱/SMTP/微信/飞书、仅标的交易时段发信、30 分钟未确认重发、收盘过期、回复 `确认调仓` / `不接受调仓内容` 处理与 `总览` 面板实时 K 线纪律线。 |
| **第 6 章** | `06_plugin_settings_skills_and_cli` | [chapters/06_plugin_settings_skills_and_cli.md](chapters/06_plugin_settings_skills_and_cli.md) | **插件设置、异构 Skill 规范与 CLI 速查**：统一 DSH 插件设置详解、L0/L1/L2 异构 Skill 开发与自动可视化契约，以及 Win PowerShell 与 macOS zsh 下的 `rooftop-lab` CLI 对照表。 |

## 3. L2 确定性检索算子（`operators/`）

- [operators/tutorial_helper.py](operators/tutorial_helper.py)：独立零依赖 Python 算子，读取 [manifest.json](manifest.json) 与 `chapters/*.md`，提供章节列表（`list`）、单章全文读取（`show`）及多章节关键词打分检索（`search`）。
