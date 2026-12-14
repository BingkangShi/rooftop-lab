# RoofTop Lab 三域 Skill 架构、开发与可视化总手册

- **返回总目录**：[RoofTop Lab 插件总目录手册 (CLI/README.md)](./README.md)
- **运行时三域存储说明**：[`skills/README.md`](../skills/README.md)
- **回测沙箱手册**：[FIXED_BACKTEST_SANDBOX.md](./FIXED_BACKTEST_SANDBOX.md)

本文档系统说明 **RoofTop Lab** Coding Agent 插件的**三域（`infra` / `user` / `official`）Skill 物理隔离架构**、**L0 → L1 → L2 异构 Skill 开发与纯 SVG 1.1 自动可视化契约**，以及插件内置基线 Skill 完整索引。

---

## 1. 三域 Skill 体系（`infra` 基础设施域 / `user` 用户域 / `official` 官方推荐服务域）

在运行时目录 `<install_root>/skills/` 下（macOS 签名应用包自动映射至 `~/Library/Application Support/RoofTopInvestment/skills/`），所有 Skill 严格划分为三个互不覆盖的物理域：

### 1.1 `infra` —— 基础设施域（`skills/infra/`）
- **职责**：承载插件内部平台自检、章节化交互教程、异构 Skill 纯 SVG 1.1 可视化渲染器、K 线与动态筹码看板以及固定功能 CLI 操作规程。
- **权限边界**：严格只读保护，默认隐藏在面向用户的策略/因子编辑列表之外，专供宿主 Coding Agent（**DSH**、**Antigravity**、**Codex**、**Hermes Agent**）与 `rooftop-lab` CLI 调度。
- **全量 `infra` 域运行目录索引**：
  - [`rooftop-lab-tutorial`](../skills/infra/rooftop-lab-tutorial/SKILL.md) —— 6 章节交互式异构教程（含 `manifest.json`、`chapters/*.md` 与 `operators/tutorial_helper.py`）
  - [`rooftop-skill-visualizer`](../skills/infra/rooftop-skill-visualizer/SKILL.md) —— 异构 Skill L0/L1/L2 纯 SVG 1.1 DAG 结构渲染器（含 `subskills/heterogeneous_dag_spec.md` 与 `operators/render_structure.py`）
  - [`rooftop-kline-board`](../skills/infra/rooftop-kline-board/SKILL.md) —— 全周期 K 线看板与纵轴对齐 120 分箱动态筹码分布查询技能
  - [`rooftop-data-skill-tester-infra`](../skills/infra/rooftop-data-skill-tester-infra/SKILL.md) —— 数据分析 Skill 四维统计显著性、F1/AUC 事件校准、零前视因果与脏数据鲁棒性异构测试技能（内置模板：[SKILL.md](skills/infra/rooftop-data-skill-tester/SKILL.md)）
  - [`rooftop-platform-infra`](../skills/infra/rooftop-platform-infra/SKILL.md) —— 跨 Agent 平台能力自检与公共 CLI 入口（内置模板：[SKILL.md](skills/infra/rooftop-platform/SKILL.md)）
  - [`rooftop-backtest-infra`](../skills/infra/rooftop-backtest-infra/SKILL.md) —— 策略与因子回测沙箱执行（内置模板：[SKILL.md](skills/infra/rooftop-backtest/SKILL.md)）
  - [`rooftop-event-forecast-infra`](../skills/infra/rooftop-event-forecast-infra/SKILL.md) —— 因果事件图谱、多角色博弈与历史截止日回放评测
  - [`rooftop-research-infra`](../skills/infra/rooftop-research-infra/SKILL.md) —— 财经资料库语义检索、原文核验与信源延迟诊断（内置模板：[SKILL.md](skills/infra/rooftop-research/SKILL.md)）
  - [`rooftop-market-watch-infra`](../skills/infra/rooftop-market-watch-infra/SKILL.md) —— 交易时段 2 秒级盯盘、国债利差与持仓纪律线巡检（内置模板：[SKILL.md](skills/infra/rooftop-market-watch/SKILL.md)）
  - [`rooftop-email-notify-infra`](../skills/infra/rooftop-email-notify-infra/SKILL.md) —— 多渠道盯盘通知投递、30 分钟未确认重发与双向确认（内置模板：[SKILL.md](skills/infra/rooftop-email-notify/SKILL.md)）
  - [`rooftop-data-update-infra`](../skills/infra/rooftop-data-update-infra/SKILL.md) —— 研究池行情覆盖率检查与增量补缺（内置模板：[SKILL.md](skills/infra/rooftop-data-update/SKILL.md)）

### 1.2 `user` —— 用户域（`skills/user/<slug>-user/`，兼容旧称 `private`）
- **职责**：存放用户个人拥有的全部可执行因子、策略、数据处理方法与自定义投研工具 Skill。
- **四大产生来源**：
  1. 在顶栏「因子&策略市场」点击 **`⭐ 收藏并使用`**（或调用 `rooftop_quant_lab(operation="catalog_collect")`）一键复制过来的官方策略/因子独立副本；
  2. 宿主 Coding Agent 根据用户想法通过 `rooftop_quant_lab(operation="skill_save")` 新建或迭代保存的单节点/异构 Skill；
  3. 在插件 Skills 编辑器中修改任意官方推荐 Skill 的 `.md` / `.txt` 节点并保存时，通过 **写时复制（Copy-on-Write）** 自动生成的本地副本；
  4. 通过「导入文件夹」从本机目录导入的 Skill 包。
- **100% 本地隐私与零覆盖承诺**：`skills/user/*-user/` 仅存储在本机磁盘，**永不回传同步至数据后端，也绝不会被数据后端后续推送更新覆盖**。

### 1.3 `official` —— 官方推荐服务域（`skills/official/<slug>-official/`，兼容旧称 `service` 服务域）
- **职责**：单向接收 RoofTop 云端行情与投研数据服务推送更新及插件内置基线包，本地只读保护。
- **单日滚动修剪机制**：对于官方推荐策略，除 8 套固定 `original` 基准版外，数据后端每日推送的 `newest` 演进版仅保留最新单日快照，自动清理过期的旧日期目录，确保目录清爽无冗余。

---

## 2. 内置官方推荐基线 Skill 目录索引（`CLI/skills/` -> `skills/official/`）

### 2.1 官方推荐策略技能（`strategy_skill` · 对应「因子&策略市场」与「策略回测」）

内置 8 套异构官方推荐策略基准版（`original`；连接数据后端后自动同步最新单日 `newest` 版；需先 `收藏并使用` 复制到 `user` 域后送入策略回测沙箱）：

| Skill 标识 | 策略名称 | 核心架构与适用领域 | 内置模板位置 |
| :--- | :--- | :--- | :--- |
| `rooftop-official-strategy-skill-1-original` | `RoofTop官方推荐策略skill-1-original` | 宏观跨资产 · 经验规则自演进与情景记忆调权 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-1-original/SKILL.md) |
| `rooftop-official-strategy-skill-2-original` | `RoofTop官方推荐策略skill-2-original` | 宏观跨资产 · 多角色协同分析与多空辩论风控 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-2-original/SKILL.md) |
| `rooftop-official-strategy-skill-3-original` | `RoofTop官方推荐策略skill-3-original` | 宏观跨资产 · 分层决策树与确定性规则执行 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-3-original/SKILL.md) |
| `rooftop-official-strategy-skill-4-original` | `RoofTop官方推荐策略skill-4-original` | 宏观跨资产 · 历史错题反事实比对与尾部风控 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-4-original/SKILL.md) |
| `rooftop-official-strategy-skill-5-original` | `RoofTop官方推荐策略skill-5-original` | 财报基本面 · 三表排雷自演进与情景记忆调权 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-5-original/SKILL.md) |
| `rooftop-official-strategy-skill-6-original` | `RoofTop官方推荐策略skill-6-original` | 财报基本面 · 多角色财报审计与多空辩论风控 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-6-original/SKILL.md) |
| `rooftop-official-strategy-skill-7-original` | `RoofTop官方推荐策略skill-7-original` | 财报基本面 · 分层财报排雷树与确定性规则执行 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-7-original/SKILL.md) |
| `rooftop-official-strategy-skill-8-original` | `RoofTop官方推荐策略skill-8-original` | 财报基本面 · 财务陷阱反事实拦截与红利防守风控 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-8-original/SKILL.md) |

### 2.2 因子技能（`factor_skill` · 对应「因子回测」）
全新环境默认预置 `0` 个因子 Skill。用户通过宿主 Coding Agent（`skill_save`）自建或从「因子&策略市场」收藏的因子 Skill 保存在 `skills/user/<slug>-user/`（含 `generated_factor.py`），自动注册至「因子回测」五大横截面诊断沙箱。

### 2.3 数据分析方法技能（`data_analysis_skill` · 由 `infra` 域 `rooftop-data-skill-tester` 测试与 `target-analysis` 驱动）
内置 10 套统计、结构诊断与投资标的深度分析型异构 Skill（包含 7 套量价/波动/尾部风险统计方法与 3 套完整 L0/L1/L2 异构标的诊断 Skill）。回测 UI 页面严格聚焦「策略回测」与「因子回测」；所有 `data_analysis_skill` 均通过 `infra` 域异构 Skill **`rooftop-data-skill-tester`**（`operators/data_skill_tester_cli.py`）按需检验跨标的 `-log10(p)` 显著性谱、2×2 真值混淆矩阵、Brier 校准曲线、前缀截断无未来函数断言（`max_prefix_diff == 0.0`）及 5 级脏数据（`NaN` / `±5σ`）鲁棒性：

| Skill 标识 | 主题标签 | 诊断用途与 L2 算子入口 | 内置模板位置 |
| :--- | :--- | :--- | :--- |
| `da-60d-resistance-double-top` | `量价诊断` | 量价结构 · 60日密集成交压力区与双头量价背离诊断 | [SKILL.md](skills/data_analysis/da-60d-resistance-double-top/SKILL.md) |
| `da-ma60-pinbar-vs-breakdown` | `量价诊断` | 均线结构 · 单针探底插针 vs 反抽不过有效跌破鉴别 | [SKILL.md](skills/data_analysis/da-ma60-pinbar-vs-breakdown/SKILL.md) |
| `da-three-band-cost-overheat` | `量价诊断` | 成本通道 · 三段式成本通道偏离与过热反噬冲击诊断 | [SKILL.md](skills/data_analysis/da-three-band-cost-overheat/SKILL.md) |
| `da-chip-divergence-nonparam` | `量价诊断` | 筹码振幅收敛与量价背离非参数检验 | [SKILL.md](skills/data_analysis/da-chip-divergence-nonparam/SKILL.md) |
| `da-cusum-volatility-changepoint` | `波动率检测` | 时间序列方差变点与波动率制度突变检测 | [SKILL.md](skills/data_analysis/da-cusum-volatility-changepoint/SKILL.md) |
| `da-cross-asset-tail-contagion` | `跨资产风险` | 跨资产领滞相关性与尾部极端风险传染分析 | [SKILL.md](skills/data_analysis/da-cross-asset-tail-contagion/SKILL.md) |
| `da-liquidity-drain-tail-contagion` | `流动性预警` | 存量流动性抽水与高 Beta 拥挤踩踏预警 | [SKILL.md](skills/data_analysis/da-liquidity-drain-tail-contagion/SKILL.md) |
| `da-stock-target-analysis` | `估值选股` | **A股个股五步选股与深度诊断**（L0+3×L1+L2 `stock_target_ops.py` & `target-analysis stock`） | [SKILL.md](skills/data_analysis/da-stock-target-analysis/SKILL.md) |
| `da-etf-target-analysis` | `动量轮动` | **A股ETF赛道景气度与七维优选**（L0+3×L1+L2 `etf_target_ops.py` & `target-analysis etf`） | [SKILL.md](skills/data_analysis/da-etf-target-analysis/SKILL.md) |
| `da-bond-target-analysis` | `资产配置` | **债基与固收利率期限结构及底层穿透**（L0+3×L1+L2 `bond_target_ops.py` & `target-analysis bond`） | [SKILL.md](skills/data_analysis/da-bond-target-analysis/SKILL.md) |

### 2.4 官方推荐工具类技能（`tool_skill` · `工具类`）

| Skill 标识 | 名称 | 主题标签 | 投研辅助职责 | 内置模板位置 |
| :--- | :--- | :--- | :--- | :--- |
| `data-quality-check` | 数据质量检查 | `数据质检` | SQLite PIT 日线/净值时序完整性、披露日防未来函数与极值缺口核验 | [SKILL.md](skills/tools/data-quality-check/SKILL.md) |
| `clear-writing` | 清晰写作 | `投研写作` | 宿主 Coding Agent 投研结论先行、事实与推演分离及收益风险成对表达 | [SKILL.md](skills/tools/clear-writing/SKILL.md) |
| `financial-statement-reading` | 财报阅读 | `财报排雷` | 个股与持仓财报扣非汇兑还原、净现比验真、存货预付款排雷与估值透支检验 | [SKILL.md](skills/tools/financial-statement-reading/SKILL.md) |
| `research-summary` | 财经资料摘要 | `研报摘要` | 财经资料库研报与公告核心论点、量化证据链、多空分歧与证伪指标提炼 | [SKILL.md](skills/tools/research-summary/SKILL.md) |

---

## 3. L0 → L1 → L2 异构 Skill 开发与纯 SVG 1.1 可视化规范

### 3.1 单节点扁平 Skill vs 多节点异构 Skill

- **单节点扁平 Skill（`single_skill`，`is_heterogeneous == false`）**：
  - 目录内仅包含单个 `SKILL.md` 文件（无 `manifest.json`、无 `subskills/` 或 `chapters/` 子模块、无 `operators/` 或 `.py` 代码脚本）。
- **多节点异构 Skill（`heterogeneous_skill`，`is_heterogeneous == true`）**：
  - 采用分层有向无环图（DAG）组织知识与确定性算子：
    - **L0 入口与清单层**：`SKILL.md`（总控路由说明与 YAML frontmatter）+ `manifest.json`（声明 `skill_id`、`paradigm`、`skill_category`、`subskills` / `chapters`、`operators`）；
    - **L1 领域模块 / 章节层**：`subskills/L1_*.md`、`chapters/*.md` 或 `references/*.md`；
    - **L2 细粒度规则与确定性算子层**：`subskills/L2_*.md`、`operators/*.py` 及绑定沙箱的 `generated_strategy.py` / `generated_factor.py` / `generated_analysis.py`；
    - **L3 校验产物层**：`code_verification.json`（记录静态语法与无未来函数校验状态）。

### 3.2 宿主 Coding Agent 强制可视化输出契约（`rooftop-skill-visualizer`）

每当用户在宿主 Coding Agent 中**查看、检查、创建或修改**任意 Skill 时，必须通过 `rooftop_quant_lab(operation="skill_inspect" | "skill_save")` 或 CLI `python -m app.cli --json skill-graph inspect "<target>"` 检查其异构拓扑（详见 [`rooftop-skill-visualizer`](../skills/infra/rooftop-skill-visualizer/SKILL.md)）：

1. **当 `is_heterogeneous == true` 时**：
   - 可视化器会在 `<DATA_LAKE>/skill_graphs/<safe_slug>-<hash8>.svg` 生成 **100% 纯独立 SVG 1.1 文件**（零 `<foreignObject>` HTML，兼容所有桌面与 Web Markdown 渲染器及点击放大灯箱）；
   - Agent **必须**在回复正文中单独成段使用正斜杠路径嵌入该 SVG 图片（标准 Markdown 图片语法：`![<Skill名称> 异构 Skill 结构图]` 紧接 `(<svg_path>)`，不包裹在代码块内、不加 `file://` 前缀），并在图下附带简明的 `L0 -> L1 -> L2` 分层调用链路说明；
   - 若对异构 Skill 进行了新增/编辑文件操作，必须在全部文件落盘后重新执行一次检视以刷新带内容哈希的最新 SVG。
2. **当 `is_heterogeneous == false`（单文件 `SKILL.md`）时**：
   - **严禁**输出任何 SVG 结构图或占位图片，保持回复纯粹精炼。
