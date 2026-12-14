# 插件固定功能手册 3：因果事件预测与多角色情景博弈（Event Forecast）

- **返回总目录**：[RoofTop Lab 插件总目录手册 (CLI/README.md)](./README.md)
- **配套 `infra` 域 Skill**：[`rooftop-event-forecast-infra`](../skills/infra/rooftop-event-forecast-infra/SKILL.md)
- **关联资料检索手册**：[财经资料库与多模态语义证据检索 (FIXED_FINANCE_LIBRARY.md)](./FIXED_FINANCE_LIBRARY.md)
- **对应可视化面板**：`rooftop_open_panel(panel="graphs")`（**事件预测**视图）

---

## 1. 功能定位与四层推演机制

面对宏观货币政策转向、地缘供应链扰动、核心技术代际演进或重大监管政策发布等**非平稳结构性事件**，传统纯量价统计模型往往滞后。RoofTop Lab **事件预测（Event Forecast）** 模块将非结构化财经证据转化为可审计、可回溯的定量情景预测：

1. **有向因果事件传导图谱（Causal Event DAG）**：
   - 合并 RoofTop 云端行情与投研数据服务共享图谱与本机构建图谱，将复杂事件拆解为：**事实信源节点（灰色溯源证据）→ 一阶供需/成本传导节点 → 二阶盈利与估值重估节点 → 多维组合终局节点**。
   - 每条有向边明确标注传导方向、条件概率权重与**逻辑证伪扳机（Invalidation Gate）**；原生支持中文（`lang="zh"`）与英文（`lang="en"`）双语输出。
2. **11 角色多轮情景博弈推演（Multi-Role Scenario Simulation）**：
   - 冻结当前事件图谱引用的原文证据快照，组织 **11 个典型市场与政策博弈角色**（美方市场多方/空方、美联储、美国行政当局、两党立场；中国市场机构多方/空方、长期配置资金、个人投资者多方/空方）进行 `1`–`4` 轮序贯博弈（每轮仅可见此前已结束轮次的公开表态）。
   - 由汇总分析节点提炼各方共识、核心分歧点、多空情景概率权重与待跟踪数据缺口。
3. **多情景“时间-价格”预测曲线（Time-Price Impact Curves）**：
   - 针对事件关联的 A 股、ETF、港美股、大宗商品或国债标的，生成乐观（Bull）、基准（Base）、悲观（Bear）情景在多时间窗口下的预期路径与概率加权目标区间，直接渲染在 **事件预测** 视图底部。
4. **严格信息截止日历史案例评测（Point-in-Time Cutoff Case Backtesting）**：
   - 内置 `ai_2026`（信息截止日 `2026-06-20`）与 `iran_2026`（信息截止日 `2026-02-28`）等基准案例。
   - **铁律**：推演输入**严格锁定 `published_at <= cutoff` 的公开一手资料**，绝不允许任何截止日之后的事后报道进入角色记忆；截止日之后的真实市场行情仅在 `evaluate` 阶段用作客观评分标尺。

---

## 2. MCP 工具与跨平台 CLI 操作指南

### 2.1 使用统一工具 `rooftop_event_forecast`（CLI `event-forecast`）

```powershell
# 1. 列出全部可用事件因果图谱（支持 --lang zh|en）
python -m app.cli --json event-forecast graphs_list
python -m app.cli --json event-forecast graphs_list --lang en

# 2. 查看单张事件图谱的完整节点、因果边、证伪条件与时间-价格预测曲线
python -m app.cli --json event-forecast graph_detail --graph-id 1

# 3. 基于研究命题或结构化节点构建新事件因果图谱
python -m app.cli --json event-forecast graph_build --prompt "美联储缩表放缓与美债10Y期限溢价走阔对黄金ETF与红利资产的传导影响"

# 4. 多角色情景博弈：先免费预览（simulation_preview），经用户确认后再执行（simulation_run）
python -m app.cli --json event-forecast simulation_list
python -m app.cli --json event-forecast simulation_preview --config data_lake/user_configs/event_sim.json
python -m app.cli --json event-forecast simulation_run --config data_lake/user_configs/event_sim.json
python -m app.cli --json event-forecast simulation_show --id <推演任务ID>

# 5. 严格历史信息截止日（cutoff）案例查询与评测
python -m app.cli --json event-forecast cases_list
python -m app.cli --json event-forecast case_summary --case ai_2026
python -m app.cli --json event-forecast case_show --case iran_2026
python -m app.cli --json event-forecast case_evaluate --case ai_2026 --params "{\"stage\":\"evaluate\"}"
```

### 2.2 传统细粒度兼容子命令（`events` / `cases`）

```powershell
# 查看事件图列表与历史推演记录
python -m app.cli --json events graphs
python -m app.cli --json events list
python -m app.cli --json events show <推演任务ID>

# 两阶段门禁：免费 preview -> 确认后加 --yes 运行 run
python -m app.cli --json events preview data_lake/user_configs/event_sim.json
python -m app.cli --json events run data_lake/user_configs/event_sim.json --yes

# 历史截止日案例列表与摘要
python -m app.cli --json cases list
python -m app.cli --json cases summary ai_2026
python -m app.cli --json cases summary iran_2026
```

---

## 3. 两阶段确认门禁与防时间穿越规范

1. **先 `preview` 后 `run`**：多角色多轮推演需先调用 `simulation_preview`（或 `events preview`）检查引用材料数与轮次范围，明确告知用户并获得确认后，方可触发 `simulation_run`（或 `events run --yes`）。
2. **超时重查不重交**：若长推演等待超时，统一通过 `simulation_show --id <ID>` 或 `events show <ID>` 查询已完成的角色发言与状态，严禁重复发起相同任务。
3. **历史回放透明披露**：向用户展示 `ai_2026`、`iran_2026` 等历史案例结果时，必须明确注明其 `cutoff` 信息截止日期，声明其为“基于截止日前冻结公开资料的历史回溯测试”，严禁将事后行情混作事前输入。
