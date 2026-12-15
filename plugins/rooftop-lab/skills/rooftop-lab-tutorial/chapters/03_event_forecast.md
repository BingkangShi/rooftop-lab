# 第 3 章：因果事件预测与多角色情景博弈（`rooftop_event_forecast`）

面对货币政策转向、地缘供应链扰动、技术突破或监管催化等结构性事件，通过顶栏 **`事件预测`** 与工具 `rooftop_event_forecast` 执行有向因果推演与历史截止日回溯评测。

---

## 3.1 `事件预测` 面板标准操作步骤

1. **选择或构建事件图谱**：切换到顶栏 **`事件预测`**，在顶部选择器切换宏观/行业/标的因果图谱（或由 Agent 调用 `rooftop_event_forecast(action="graph_build", topic="...")` 新建图谱；用户自建图谱及预测曲线微调会随账号跨设备同步）。
2. **检视因果节点与粒度**：
   - 点击有向图画布任意信源或传导节点，在**右侧常驻详情检视栏**查看原文证据摘录、传导概率权重与证伪失效条件（Invalidation Gate）。
   - 按需切换 **`核心推演`**、**`聚类总览`** 或 **`全图`** 检视模式。
3. **多角色情景博弈推演（先 `simulation_preview` 后 `simulation_run`）**：
   - 必须先执行免费预览（`simulation_preview`）确认证据范围与推演轮数，经用户确认后再执行 `simulation_run`，输出乐观/基准/悲观情景权重、多空共识分歧与多时间窗口价格影响曲线。
4. **严格信息截止日历史案例评测（`case_evaluate`）**：
   - 选择内置历史案例（如 `ai_2026`、`iran_2026`），严格锁定 `published_at <= cutoff_date` 的公开信源生成事前预测，并对照截止日后真实行情评测校准度，杜绝事后信息泄漏。

---

## 3.2 五大客户端查看完整因果图谱的差异

- **DSH / Hermes Agent**：点击顶栏 **`事件预测`** 直接渲染全量可缩放有向因果图谱与右侧节点详情栏。
- **OpenAI Codex App**：调用 `rooftop_open_panel(view="graphs")` 后在右侧 In-App Browser 侧边栏直接交互查看。
- **Google Antigravity / 腾讯 WorkBuddy**：右侧 MCP 面板默认展示图谱目录与节点摘要，点击顶部 **`🖥️ 内嵌完整交互画布`**（或 **`打开完整事件图谱视图 ↗`**）即可查看完整可缩放画布。

---

## 3.3 两阶段确认与超时重查纪律

1. **先 `preview` 后 `run`**：多角色推演必须先调用 `simulation_preview`（或 CLI `events preview`）告知范围并获用户确认，再执行 `simulation_run`（或 `events run --yes`）。
2. **超时查原 ID**：等待超时请调用 `simulation_show`（或 `events show <job_id>`）追踪进度，禁止重复提交。

---

## 3.4 跨平台 CLI 示例

**Windows PowerShell**（在 `%USERPROFILE%\.rooftop-lab\runtime` 执行）：
```powershell
$py = "$env:USERPROFILE\.rooftop-lab\venv\Scripts\python.exe"
& $py -m app.cli --json event-forecast graphs_list
& $py -m app.cli --json event-forecast graph_detail --graph-id 1
& $py -m app.cli --json event-forecast simulation_preview --config data_lake/user_configs/event.json
& $py -m app.cli --json event-forecast simulation_run --config data_lake/user_configs/event.json
& $py -m app.cli --json event-forecast case_evaluate --case ai_2026
```

**macOS Terminal (zsh)**（`cd ~/.rooftop-lab/runtime` 后执行）：
```zsh
~/.rooftop-lab/venv/bin/python3 -m app.cli --json event-forecast graphs_list
~/.rooftop-lab/venv/bin/python3 -m app.cli --json event-forecast graph_detail --graph-id 1
~/.rooftop-lab/venv/bin/python3 -m app.cli --json event-forecast simulation_preview --config data_lake/user_configs/event.json
~/.rooftop-lab/venv/bin/python3 -m app.cli --json event-forecast simulation_run --config data_lake/user_configs/event.json
~/.rooftop-lab/venv/bin/python3 -m app.cli --json event-forecast case_evaluate --case ai_2026
```
