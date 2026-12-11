# 第 3 章：工具二 —— 因果事件预测与多角色推演（`rooftop_event_forecast`）

当面对宏观政策转向、美联储议息、地缘供应链冲击、技术代际突破或重大财报催化等**非平稳结构性事件**时，纯历史量价因子往往滞后。RoofTop Lab 提供统一工具 `rooftop_event_forecast` 与 **事件预测** 扩展面板，将定性催化转化为可量化验证的因果图谱与价格影响分布。

---

## 3.1 四步核心推演链路

1. **因果事件图谱构建（Causal Event DAG）**
   - 从数据后端预置的 31+ 张核心产业与宏观事件图谱中选取基线，或基于最新财经资料动态扩展事件节点。
   - 明确标注 **触发源（Trigger）→ 一阶供需/成本传导 → 二阶利润与估值重估 → 关联标的映射（A 股 / 港美股 / ETF / 大宗商品 / 国债）**。

2. **多角色情景博弈推演（Multi-Role Scenario Simulation）**
   - 针对关键分歧节点，模拟产业链上下游、宏观买方机构、量化风控与政策制定者等多视角博弈。
   - 生成 **乐观（Bull）/ 基准（Base）/ 悲观（Bear）** 三档概率权重、共识分歧度与逻辑证伪扳机（Invalidation Gate）。

3. **价格影响曲线生成（Price Impact Curve）**
   - 在 `T+1`、`T+5`、`T+20`、`T+60` 多时间窗口输出受影响标的的预期超额收益区间与波动率置信带，同步渲染在 DSH **事件预测** 面板中。

4. **历史信息截止日回溯评测（Point-in-Time Cutoff Evaluation）**
   - 选定历史真实案例（如 `ai_2026` 或历史降息/关税冲击案例）并设定严格的信息截止日 `t_cutoff`。
   - 推演引擎**仅允许检索 `published_at <= t_cutoff` 的证据材料**生成事前预测，随后对照 `t > t_cutoff` 的真实市场走势计算方向准确率与校准误差，杜绝“事后诸葛亮”。

---

## 3.2 费用预览确认机制（`preview` → `run`）

多角色深度推演会消耗较多大模型推理预算，因此 `rooftop_event_forecast` 内置两阶段门禁：
1. **第一阶段（免费预检）**：先执行 `events graphs` / `events preview`，展示涉及节点数、证据条数与预估 Token 消耗。
2. **第二阶段（确认执行）**：仅在你在对话中明确同意（或 CLI 显式传入 `--yes`）后才启动计费推演；若长任务等待超时，统一通过任务 ID 查询进度（`events show <job_id>`），严禁重复提交扣费。

---

## 3.3 对话提问与跨平台 CLI 示例

### 在 DSH 对话中直接提问
- *“用 `rooftop_event_forecast` 查看当前可用的半导体与美债流动性事件图谱，先给我做一次推演预览（preview）。”*
- *“基于截止日 2026-09-15 对原油供给冲击做一次多角色情景推演，并在事件预测面板查看对能源 ETF 与宽基指数的价格影响曲线。”*

### 跨平台 CLI 命令对照

**Windows PowerShell：**
```powershell
.\.venv\Scripts\python.exe -m app.cli --json events graphs
.\.venv\Scripts\python.exe -m app.cli --json events preview data_lake/user_configs/event.json
.\.venv\Scripts\python.exe -m app.cli --json events run data_lake/user_configs/event.json --yes
.\.venv\Scripts\python.exe -m app.cli --json cases summary ai_2026
```

**macOS zsh：**
```zsh
rooftop-lab --json events graphs
rooftop-lab --json events preview data_lake/user_configs/event.json
rooftop-lab --json events run data_lake/user_configs/event.json --yes
rooftop-lab --json cases summary ai_2026
```

> 本章节检索与展示由 L2 算子 `operators/tutorial_helper.py` 提供支持。
