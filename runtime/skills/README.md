# RoofTop Lab 三域 Skills 运行时存储目录 (`skills/`)

本目录是 **RoofTop Lab** 跨平台 Coding Agent 投研插件（原生支持 **Windows** 与 **macOS**，适配 **DSH**、**Antigravity**、**Codex**、**Hermes Agent**）的专属 Skills 物理存储根目录，严格划分为三个隔离域：

- 📘 **插件总目录手册**：[`CLI/README.md`](../CLI/README.md)
- 🧩 **三域 Skill 架构、异构开发与纯 SVG 1.1 可视化总手册**：[`CLI/SKILLS.md`](../CLI/SKILLS.md)

---

## 1. 三域物理目录与隔离策略

1. **`infra/` —— 基础设施域（Infrastructure Domain）**
   - 承载插件内置平台入口、章节化交互教程、异构 Skill 纯 SVG 1.1 DAG 可视化渲染器、K 线与动态筹码看板以及固定功能 CLI 调度规程。
   - **只读保护**：不在面向用户的策略/因子编辑列表中混排，专供宿主 Coding Agent 与 `rooftop-lab` CLI 调用：
     - [`rooftop-lab-tutorial`](./infra/rooftop-lab-tutorial/SKILL.md)（L0/L1/L2 异构 6 章节交互教程）
     - [`rooftop-skill-visualizer`](./infra/rooftop-skill-visualizer/SKILL.md)（异构 Skill L0/L1/L2 纯 SVG 1.1 DAG 可视化渲染器）
     - [`rooftop-kline-board`](./infra/rooftop-kline-board/SKILL.md)（全周期 K 线看板与纵轴对齐 120 分箱动态筹码分布）
     - [`rooftop-data-skill-tester-infra`](./infra/rooftop-data-skill-tester-infra/SKILL.md)（L0/L1/L2 异构数据分析 Skill 统计显著性、因果零前视与脏数据鲁棒性测试器）
     - [`rooftop-platform-infra`](./infra/rooftop-platform-infra/SKILL.md)（插件平台能力自检与公共路由）
     - [`rooftop-backtest-infra`](./infra/rooftop-backtest-infra/SKILL.md)（策略与因子回测沙箱执行）
     - [`rooftop-event-forecast-infra`](./infra/rooftop-event-forecast-infra/SKILL.md)（因果事件图谱、多角色博弈与截止日历史案例评测）
     - [`rooftop-research-infra`](./infra/rooftop-research-infra/SKILL.md)（财经资料库精确/语义检索与原文证据核验）
     - [`rooftop-market-watch-infra`](./infra/rooftop-market-watch-infra/SKILL.md)（交易时段 2 秒级盯盘、国债利差与持仓纪律巡检）
     - [`rooftop-email-notify-infra`](./infra/rooftop-email-notify-infra/SKILL.md)（多渠道盯盘提醒投递、30 分钟未确认重发与双向确认）
     - [`rooftop-data-update-infra`](./infra/rooftop-data-update-infra/SKILL.md)（研究池行情覆盖率检查与增量缺口修复）

2. **`user/<slug>-user/` —— 用户域（User Domain，兼容旧称 `private`）**
   - 存放用户在「插件设置 → 因子&策略市场」点击 **`收藏并使用`**（`catalog_collect`）复制生成的策略/因子副本、宿主 Coding Agent 新建或更新（`skill_save`）的异构/单节点 Skill、编辑官方推荐 `.md`/`.txt` 节点触发写时复制（Copy-on-Write）生成的本地副本，以及从本机文件夹导入的 Skill。
   - **100% 本地私有**：仅保存在本机磁盘，永不回传至数据后端，也绝不会被数据后端推送更新覆盖。

3. **`official/<slug>-official/` —— 官方推荐服务域（Official / Market Service Domain，兼容旧称 `service` 服务域）**
   - 单向接收数据后端推送更新与插件基线内置包（8 套 `original` 基准策略 + 8 套每日动态同步 `newest` 最新单日策略、10 套 `da-*` 数据分析诊断方法 Skill——含 `da-stock-target-analysis`、`da-etf-target-analysis`、`da-bond-target-analysis` 三大 L0/L1/L2 异构标的诊断 Skill、4 套官方 `tool_skill` 工具类 Skill），本地只读保护。
