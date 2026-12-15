# 第 3 章：因果事件预测与多角色情景博弈（`rooftop_event_forecast`）

面对货币政策转向、地缘供应链扰动、技术突破或重大监管催化等结构性事件，可通过顶栏 **`事件预测`** 面板与统一工具 `rooftop_event_forecast` 进行有向因果推演与历史截止日回溯评测。

---

## 3.1 `事件预测` 面板标准操作步骤

1. **顶部选择事件图谱**：切换到顶栏 **`事件预测`**，在顶部事件图选择器下拉框中选定目标宏观、行业或标的因果事件图谱（或由 Agent 调用 `rooftop_event_forecast(action="graph_build", topic="...")` 构建新图谱）。
2. **检视因果节点与切换视图模式**：
   - 在左侧有向图画布点击任意事实信源节点或传导节点，在**右侧常驻详情检视栏**查看原文证据摘录、传导概率权重与证伪失效条件（Invalidation Gate）。
   - 支持按需切换 **`核心推演`**、**`聚类总览`** 或 **`全图`** 检视粒度。
3. **执行多角色情景博弈推演（`simulation_preview` → `simulation_run`）**：
   - 先执行免费预览（`simulation_preview`）核对涉及证据范围与轮数设置，确认后再运行多角色博弈（`simulation_run`），输出乐观/基准/悲观情景权重、多空共识分歧与多时间窗口价格影响曲线。
4. **严格信息截止日历史案例评测（`case_evaluate`）**：
   - 选择内置历史截止日案例（如 `ai_2026`、`iran_2026`），严格锁定 `published_at <= cutoff_date` 的公开资料生成事前预测，并对照截止日后真实行情评估校准准确度，严禁混入事后信息。

---

## 3.2 不同 Agent 客户端查看完整因果图谱的差异

- **DSH / Hermes Agent**：点击顶栏 **`事件预测`** 直接渲染全量交互式有向因果图谱与右侧节点详情栏（完整加载前自动显示全界面压暗转圈遮罩）。
- **OpenAI Codex**：调用 `rooftop_open_panel(view="graphs")` 后在右侧边栏 In-App Browser 中直接交互查看全部图谱。
- **Google Antigravity / 腾讯 WorkBuddy**：右侧 MCP App 面板默认先展示图谱目录与节点摘要，点击面板顶部 **`🖥️ 内嵌完整交互画布`**（或卡片上的 **`打开完整事件图谱视图 ↗`**）即可在同面板或浏览器查看完整可缩放有向图画布。

---

## 3.3 两阶段确认与超时重查纪律

1. **先 `preview` 后 `run`**：多角色推演必须先调用 `simulation_preview`（或 CLI `events preview`）告知用户范围并取得确认后，再执行 `simulation_run`（或 `events run --yes`）。
2. **超时查原 ID**：长任务等待超时请调用 `simulation_show`（或 `events show <job_id>`）查询进度，禁止重复提交。

---

## 3.4 跨平台 CLI 命令对照（Windows vs macOS）

**Windows PowerShell（在运行时目录执行）：**
```powershell
.\.venv\Scripts\python.exe -m app.cli --json event-forecast graphs_list
.\.venv\Scripts\python.exe -m app.cli --json event-forecast graph_detail --graph-id 1
.\.venv\Scripts\python.exe -m app.cli --json event-forecast simulation_preview --config data_lake/user_configs/event.json
.\.venv\Scripts\python.exe -m app.cli --json event-forecast simulation_run --config data_lake/user_configs/event.json
.\.venv\Scripts\python.exe -m app.cli --json event-forecast case_evaluate --case ai_2026
```

**macOS zsh（`cd ~/.rooftop-lab/runtime` 后执行）：**
```zsh
~/.rooftop-lab/venv/bin/python3 -m app.cli --json event-forecast graphs_list
~/.rooftop-lab/venv/bin/python3 -m app.cli --json event-forecast graph_detail --graph-id 1
~/.rooftop-lab/venv/bin/python3 -m app.cli --json event-forecast simulation_preview --config data_lake/user_configs/event.json
~/.rooftop-lab/venv/bin/python3 -m app.cli --json event-forecast simulation_run --config data_lake/user_configs/event.json
~/.rooftop-lab/venv/bin/python3 -m app.cli --json event-forecast case_evaluate --case ai_2026
```

> 本章节检索与展示由 L2 算子 `operators/tutorial_helper.py` 提供支持。
