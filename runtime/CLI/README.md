# RoofTop Lab Coding Agent 插件总目录手册（Master Directory）

欢迎查阅 **RoofTop Lab** 跨平台 Coding Agent 投研插件（原生支持 **Windows** 与 **macOS**，全面适配 **DeepSeek Harness (DSH)**、**Google Antigravity**、**OpenAI Codex App**、**腾讯 WorkBuddy** 与 **Hermes Agent** 五大客户端）的官方总目录手册。

本目录文档面向**宿主 Coding Agent** 与**量化/事件投研开发者**，系统梳理插件的统一工具入口、五大顶层视图与顶部状态栏、六大固定功能模块与配套 `infra` 基础设施域 Skill、三域（`infra` / `user` / `official`）Skill 隔离与可视化体系，以及本地 CLI 调用规范。

> **核心架构与隐私同步边界**：
> - **宿主原生大模型驱动**：所有自然语言对话推理与策略/因子代码生成**完全复用宿主 Agent App 自身配置的大模型（LLM）**。
> - **随账号跨设备 / 跨 5 款 Agent App 自动云端同步（3 类）**：(1) 正在盯盘的策略配置与调仓日志；(2) 从官方市场收藏的策略与因子（`origin == market_collected`）；(3) 用户自建的事件预测图谱与预测曲线微调。
> - **100% 仅存本机，绝不上传（4 类）**：用户自创策略（用户域策略）、用户自创因子（用户域因子）、手动录入的账户持仓明细、本地加密存储的邮箱 SMTP 授权码（Windows DPAPI / macOS Keychain）。
> - **只读投研边界**：专注于因子/策略研究、无未来函数回测、因果事件推演、财经证据核验及交易时段纪律盯盘提醒，**绝不执行任何自动代客实盘下单**。

---

## 一、 插件顶层导航视图与统一 Agent / MCP 工具目录

### 1.1 顶部导航栏五大主视图与状态区

- **五大顶层标签页**：
  - `overview`（**总览**）：全球市场行情条、中美主权国债收益率与利差、点击任意标的进入全周期 K 线与右侧 100% 纵轴价格对齐的动态筹码分布看板（随鼠标悬停历史 K 线实时更新当刻筹码）、运行中盯盘策略（上限 10 个）与持仓风控纪律线。
  - `market`（**因子&策略市场**）：集中浏览官方因子（如 `60日均线突破因子`）、官方基准（`1..8-original`）与每日最新演进（`1..8-newest`）策略及数据分析方法，点击 **`⭐ 收藏并使用`** 一键复制到本机 `user` 域。
  - `strategy`（**回测**）：严格聚焦 **`策略回测`** 与 **`因子回测`** 两大核心板块（内置可拖拽缩放的运行框架图画布、标准风控护栏：默认总仓位上限 `100%`、账户回撤红线 `15%`、账户单日损失红线 `5%`，并在 `策略回测` 参数操作栏与 `回测结果` 顶栏提供 **`⚡ 使用这个策略进行盯盘`** 一键转盯盘入口；针对 `data_analysis_skill` 的统计与因果检验统一通过 `infra` 域异构 Skill `rooftop-data-skill-tester` 提供）。
  - `graphs`（**事件预测**）：顶部事件图选择器 + 右侧常驻节点详情检视栏（支持切换 `核心推演 / 聚类总览 / 全图`）、多角色情景博弈推演与历史截止日（`cutoff`）案例评测。
  - `reports`（**财经资料库**）：二维语义知识图谱（`Graph`）与列表（`List`）双视图，支持研报、财报公告、宏观快讯与创作者投研证据检索及全文核验。
- **顶栏右侧功能与状态区**：
  - `🔍 查找`（`search`）：全局快速视图与功能跳转；
  - `RoofTop MCP服务器：<连接状态>`：实时展示本地插件与 RoofTop 云端行情与投研数据服务的连接状态；
  - 可点击 `用户名` 标签（直达 `插件设置 → 用户信息`，仅展示 `用户名`、`注册时间`、`会员管理`）与可点击 `会员等级` 标签（直达 `用户信息 → 会员管理`）；
  - `⚙️ 插件设置`（`plugin-settings`）：统一管理用户信息与会员、Skills 目录管理、研究池与手工持仓、盯盘双向通知渠道及行情同步设置。

### 1.2 四大统一 Agent / MCP 原生工具对照表

| 统一工具名称 | CLI 子命令组 | 核心动作（`operation` / `action`） | 覆盖投研场景 |
| :--- | :--- | :--- | :--- |
| **`rooftop_quant_lab`** | `rooftop-lab --json quant <action>` | `overview`, `quotes`, `kline`, `catalog_list`, `catalog_collect`, `user_skills_list`, `skill_inspect`, `skill_save`, `backtest_methods`, `backtest_preflight`, `backtest_run`, `backtest_status`, `watch_list`, `watch_start`, `watch_stop`, `watch_snapshot`, `rebalance_alerts`, `portfolio_list`, `portfolio_upsert`, `portfolio_delete` | 市场总览、实时报价与多周期 K 线、因子&策略市场浏览与收藏、三域 Skill 检视/编写与异构 DAG 可视化、三大回测验证执行、交易时段盯盘与持仓管理 |
| **`rooftop_event_forecast`** | `rooftop-lab --json event-forecast <action>` | `graphs_list`, `graph_detail`, `graph_build`, `simulation_list`, `simulation_show`, `simulation_preview`, `simulation_run`, `cases_list`, `case_show`, `case_summary`, `case_evaluate` | 因果事件图谱查询与构建、多角色多轮情景博弈预览与运行、固定信息截止日（`cutoff`）历史案例回放与后验校准评分 |
| **`rooftop_finance_library`** | `rooftop-lab --json finance-library <action>`<br>`rooftop-lab filing\|research\|series\|consensus\|quota ...` | `search`, `list_documents`, `read_document`, `creator_evidence`, `research_context`, `sync_library`, `filing_list`, `filing_summary`, `filing_metrics`, `filing_section`, `filing_search`, `research_search`, `research_read`, `series_search`, `series_get`, `consensus_timeline`, `quota_status` | 券商研报、跨市场财报（CN/HK/US/TW/KR/JP）、机构高频景气序列、机构共识时间线、配额状态查询与创作者图文证据核验 |
| **`rooftop_open_panel`** | 宿主 UI 扩展面板唤起动作 | `view`: `overview` \| `market`（规范化至 `strategyrefs`）\| `strategy` \| `graphs` \| `reports` \| `search` \| `plugin-settings` | 按五大宿主客户端原生方式（DSH 侧边栏、Antigravity 右侧 MCP App、Codex 右侧 In-App Browser、WorkBuddy 右侧产物/MCP 面板、Hermes 状态栏芯片）打开或切换五视图工作台 |

### 1.3 跨平台统一 CLI 启动入口

Agent 与终端用户可通过以下等价入口调用全部功能（支持离线直调自动回退）：

- **CLI 安装态标准入口**：Windows 位于 `%USERPROFILE%\.rooftop-lab\runtime`，Python 位于 `%USERPROFILE%\.rooftop-lab\venv\Scripts\python.exe`；macOS 位于 `~/.rooftop-lab/runtime`，Python 位于 `~/.rooftop-lab/venv/bin/python3`。
- **源码仓库本地入口**：`python -m app.cli --json <group> <action> [options]`（Windows PowerShell `.\CLI\rooftop-lab.ps1` / CMD `CLI\rooftop-lab.cmd`；macOS `./CLI/rooftop-lab`）。

👉 **全量命令行参数、子命令示例与退出码约定详见**：[CLI 全命令速查手册 (CLI-anything.md)](./CLI-anything.md)

---

## 二、 插件固定功能文档与对应 `infra` 域 Skill 目录

RoofTop Lab 的每一项核心固定功能均配备**功能与参数参考手册（`CLI/FIXED_*.md`）**以及供宿主 Agent 按需加载的**只读基础设施域 Skill（`skills/infra/*/SKILL.md`）**：

| 固定功能模块 | 功能参考手册（`CLI/`） | 配套 `infra` 域 Skill（`skills/infra/`） | 核心能力与 CLI 入口摘要 |
| :--- | :--- | :--- | :--- |
| **1. K线看板与动态筹码分布**<br>*(K-Line Board)* | [FIXED_KLINE_BOARD.md](./FIXED_KLINE_BOARD.md) | [`rooftop-kline-board`](../skills/infra/rooftop-kline-board/SKILL.md) | 分时/五日/`1m`–`120m` 分钟级至日K/周K/月K/季K/年K全周期纵轴对齐 120 分箱筹码分布、鼠标悬停任意历史 K 线时刻因果筹码追踪（无未来函数）CLI `kline-board symbols\|show\|chip\|url` |
| **2. 因子与策略回测（附数据 Skill 测试器）**<br>*(Backtest & Data Skill Tester)* | [FIXED_BACKTEST_SANDBOX.md](./FIXED_BACKTEST_SANDBOX.md) | [`rooftop-backtest-infra`](../skills/infra/rooftop-backtest-infra/SKILL.md)<br>[`rooftop-data-skill-tester-infra`](../skills/infra/rooftop-data-skill-tester-infra/SKILL.md) | 回测面板聚焦策略与因子回测（Rank IC / 半衰期 / Q1–Q5 单调性、策略 `cash_ledger` 与默认风控 `100% / 15% / 5%`）；数据分析 Skill 统计显著性/因果零前视/脏数据压测通过异构 Infra Skill `rooftop-data-skill-tester` (`data_skill_tester_cli.py`) 提供 |
| **3. 因果事件预测与多角色情景博弈**<br>*(Event Forecast)* | [FIXED_EVENT_FORECAST.md](./FIXED_EVENT_FORECAST.md) | [`rooftop-event-forecast-infra`](../skills/infra/rooftop-event-forecast-infra/SKILL.md) | 宏观/产业链有向因果图谱（DAG）检索与构建、多角色多轮博弈推演（`preview` 免费预检 → `run` 确认执行）、时间-价格预测曲线、严格截止日案例评测 CLI `event-forecast *` / `events *` / `cases *` |
| **4. 财经资料库与结构化证据检索**<br>*(Finance Library)* | [FIXED_FINANCE_LIBRARY.md](./FIXED_FINANCE_LIBRARY.md) | [`rooftop-research-infra`](../skills/infra/rooftop-research-infra/SKILL.md) | 研报、财报公告（`notice_date` 门控）、宏观快讯与创作者图文证据的精确/向量语义混合检索、主题点云与原文时间戳核验 CLI `finance-library *` / `research context` |
| **5. 交易时段实时盯盘、持仓风控与双向确认通知**<br>*(Watch & Notify)* | [FIXED_WATCH_AND_NOTIFY.md](./FIXED_WATCH_AND_NOTIFY.md) | [`rooftop-market-watch-infra`](../skills/infra/rooftop-market-watch-infra/SKILL.md)<br>[`rooftop-email-notify-infra`](../skills/infra/rooftop-email-notify-infra/SKILL.md) | 秒级行情与中美国债收益率利差监控、最多 10 个运行中盯盘策略、A 股 T+1 卖出锁定、仅交易时段发信 + 交易时段内 30 分钟未确认重发 + 收盘过期 + 回复 `收到`/`yes`/`Yes`/`YES` 确认或 `不接受`/`No`/`NO`/`no`（兼容 `不接受调仓内容`）跳过闭环 CLI `watch *` / `mail *` |
| **6. 研究池行情同步、用户信息与插件平台自检**<br>*(Data & Platform)* | [FIXED_DATA_AND_PLATFORM.md](./FIXED_DATA_AND_PLATFORM.md) | [`rooftop-data-update-infra`](../skills/infra/rooftop-data-update-infra/SKILL.md)<br>[`rooftop-platform-infra`](../skills/infra/rooftop-platform-infra/SKILL.md) | 跨宿主 Agent 平台能力清单（`platform capabilities`）、研究池/自选池日线与分钟线日历缺口检查（`data coverage`）、行情增量更新与补缺（`data update\|repair`）、用户信息与会员状态核验 |
| **7. 全球财报与机构投研统一 CLI v1.0**<br>*(Filings & Institutional Research)* | [FIXED_FILINGS_AND_RESEARCH_CLI.md](./FIXED_FILINGS_AND_RESEARCH_CLI.md) | [`rooftop-research-infra`](../skills/infra/rooftop-research-infra/SKILL.md) | 五大正交命令组 `filing` / `research` / `series` / `consensus` / `quota`，支持 CN/HK/US/TW/KR/JP 规范化单标的财报、机构研报节选、高频景气序列、共识演化时间线、防未来函数时间契约与 HTTP 429 退出码 `42` 强制停止规则 |

---

## 三、 三域 Skill 体系（`infra` 基础设施域 / `user` 用户域 / `official` 官方推荐服务域）目录

RoofTop Lab 在安装根目录 `<install_root>/skills/` 下实行严格的**三域物理隔离与单向写时复制（Copy-on-Collect / Copy-on-Write）机制**：

- 📘 **三域架构规范、L0/L1/L2 异构 Skill 开发与纯 SVG 1.1 可视化总手册**：[CLI/SKILLS.md](./SKILLS.md)
- 📂 **运行时三域存储目录说明**：[`skills/README.md`](../skills/README.md)

### 3.1 三域职责与数据流隔离总览

| 域名（标准标识） | 运行时物理路径 | 读写与同步策略 | 包含内容与典型生命周期 |
| :--- | :--- | :--- | :--- |
| **`infra`**<br>（基础设施域） | `skills/infra/` | **内置只读**（对前端用户 Skills 列表隐藏，专供宿主 Coding Agent 与 `rooftop-lab` CLI 调度） | 交互式分章教程、异构 Skill 纯 SVG 结构可视化器、K 线筹码看板及固定功能底层 CLI 操作技能 |
| **`user`**<br>（用户域，兼容旧称 `private`） | `skills/user/<slug>-user/` | **本机可读写 · 隔离覆盖**（用户自创策略/因子 100% 仅存本机绝不上传；官方市场收藏条目 `origin == market_collected` 随账号跨设备同步，永不被官方更新覆盖） | 从顶栏「因子&策略市场」点击 `⭐ 收藏并使用`（`catalog_collect`）生成的副本、宿主 Agent 新建/修改（`skill_save`）的因子/策略/数据处理 Skill、本地文件夹导入的 Skill |
| **`official`**<br>（官方推荐服务域，兼容旧称 `service` 服务域） | `skills/official/<slug>-official/` | **单向接收更新 · 本地只读保护**（编辑任意 `.md`/`.txt` 节点保存时自动 Copy-on-Write 派生至 `user` 域） | 官方因子（如 `60日均线突破因子`）、8 套官方基准策略（`original`）+ 8 套每日最新演进策略（`newest`）、10 套数据分析诊断方法（`da-*`，含 `da-stock-target-analysis`、`da-etf-target-analysis`、`da-bond-target-analysis` 三大 L0/L1/L2 异构 Skill）、4 套官方投研工具类 Skill（`tool_skill`） |

### 3.2 `infra` 基础设施域全量 Skill 索引

| Skill 名称 | 结构类型 | 核心职责 | 文档链接 |
| :--- | :--- | :--- | :--- |
| **`rooftop-lab-tutorial`** | 异构（L0+L1+L2） | 按 6 大章节组织的交互式插件教程与 `tutorial_helper.py` 检索算子（对应 `tutorial list\|show\|search`） | [`skills/infra/rooftop-lab-tutorial/SKILL.md`](../skills/infra/rooftop-lab-tutorial/SKILL.md) |
| **`rooftop-skill-visualizer`** | 异构（L0+L1+L2） | 自动检测多文件异构 Skill 并渲染无 `<foreignObject>` 的纯 SVG 1.1 分层 DAG 图（对应 `skill-graph inspect`） | [`skills/infra/rooftop-skill-visualizer/SKILL.md`](../skills/infra/rooftop-skill-visualizer/SKILL.md) |
| **`rooftop-kline-board`** | 异构（L0+L1+L2） | 多标的、全周期 K 线看板与纵轴对齐 120 分箱动态筹码分布查询与面板联动（对应 `kline-board`） | [`skills/infra/rooftop-kline-board/SKILL.md`](../skills/infra/rooftop-kline-board/SKILL.md) |
| **`rooftop-data-skill-tester-infra`** | 异构（L0+L1+L2） | 对任意 `data_analysis_skill` (`analyze_market_series`) 执行 `p-value` 显著性、`F1/AUC` 混淆矩阵校准、零前视因果 (`max_prefix_diff == 0.0`) 与 `NaN/±5σ` 脏数据压测（`operators/data_skill_tester_cli.py`） | [`skills/infra/rooftop-data-skill-tester-infra/SKILL.md`](../skills/infra/rooftop-data-skill-tester-infra/SKILL.md) |
| **`rooftop-platform-infra`** | 单节点 `SKILL.md` | 插件全局能力自检、跨 Agent CLI 调用路由与只读/确认安全门禁 | [`skills/infra/rooftop-platform-infra/SKILL.md`](../skills/infra/rooftop-platform-infra/SKILL.md) |
| **`rooftop-backtest-infra`** | 单节点 `SKILL.md` | 因子、策略与数据处理回测配置初始化、数据预检、运行与绩效解读 | [`skills/infra/rooftop-backtest-infra/SKILL.md`](../skills/infra/rooftop-backtest-infra/SKILL.md) |
| **`rooftop-event-forecast-infra`** | 单节点 `SKILL.md` | 因果事件图谱查询/构建、多角色情景博弈（`preview`→`run`）与历史截止日回放评测 | [`skills/infra/rooftop-event-forecast-infra/SKILL.md`](../skills/infra/rooftop-event-forecast-infra/SKILL.md) |
| **`rooftop-research-infra`** | 单节点 `SKILL.md` | 财经资料库全文/向量语义检索、财报公告与创作者证据原文核验、信源延迟检查 | [`skills/infra/rooftop-research-infra/SKILL.md`](../skills/infra/rooftop-research-infra/SKILL.md) |
| **`rooftop-market-watch-infra`** | 单节点 `SKILL.md` | 交易时段秒级行情快照、中美国债收益率利差与持仓成本/止损/止盈纪律线巡检 | [`skills/infra/rooftop-market-watch-infra/SKILL.md`](../skills/infra/rooftop-market-watch-infra/SKILL.md) |
| **`rooftop-email-notify-infra`** | 单节点 `SKILL.md` | 官方微信/官方邮箱/本地 SMTP/飞书告警状态检查、30 分钟未确认重发与双向回复确认 | [`skills/infra/rooftop-email-notify-infra/SKILL.md`](../skills/infra/rooftop-email-notify-infra/SKILL.md) |
| **`rooftop-data-update-infra`** | 单节点 `SKILL.md` | 本地行情缓存状态、交易日历缺口覆盖率检查及自选/研究池增量同步与补缺 | [`skills/infra/rooftop-data-update-infra/SKILL.md`](../skills/infra/rooftop-data-update-infra/SKILL.md) |

---

## 四、 本地 CLI 与云端数据服务状态自检

- 🌐 **本地插件 CLI 调用与 `RoofTop MCP服务器：连接正常` 连通性检查指南**：[CLI/DATA_BACKEND_SERVICES.md](./DATA_BACKEND_SERVICES.md)
