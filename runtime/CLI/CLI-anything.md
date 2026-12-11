# RoofTop Lab CLI 与 Agent 调用指南 (CLI-anything)

本文档说明 RoofTop Lab（支持 Windows 与 macOS 的 Coding Agent 投研 Sidecar 与 CLI）在“应用端只读分析 + 数据后端统一采集存储”架构下的有效命令行入口、常用子命令以及与外部 Coding Agent（如 DSH）的集成方式。

---

## 1. 架构分工与职责边界

- **应用端 CLI（`./rooftop.ps1` / `python -m app.cli`）**：
  - 专注于**只读状态查询、市场总览、本地数据健康与覆盖率检查、主观策略配置与回测评估、研究上下文检索、多角色事件推演、Agent 任务协作与本地服务启动**。
  - 早期版本中直接在应用端触发外部数据写入或全量补采的命令（如 `refresh-market`、`sync-history`、`repair-data-gaps` 以及直连外部数据源的 `data update` / `data repair` 写入流程）已随双端解耦迁出应用端。
- **数据后端 CLI（`../RoofTop-Data-Backend/rooftop-data.ps1` / `python -m rooftop_data`）**：
  - 负责境内外行情增量/历史同步、研究池管理、B 站视频转图文、UP 主图文重排、一手财报/研报采集以及全文向量索引构建。

---

## 2. 核心命令速查

在项目根目录下，可通过 `.\CLI\rooftop-lab.ps1`（Windows）、`./CLI/rooftop-lab`（macOS / Linux）或 `python -m app.cli` 调用本机 RoofTop Lab Sidecar 服务（默认读取 `ROOFTOP_LAB_URL` 或自动探测 `http://127.0.0.1:18765` / `8765`）。

### 2.1 核心工作流能力与对应命令

| 能力领域 | 常用命令 / 入口 | 说明 |
| --- | --- | --- |
| **服务启动 (`serve`)** | `.\start-client.ps1`（或 `.\run.ps1 -Port 8765`） | 启动本地应用端 HTTP 服务与前端工作台（默认 `127.0.0.1:8765`） |
| **平台与同步状态 (`status`)** | `.\rooftop.ps1 data status`<br>`.\rooftop.ps1 --json models status`<br>`.\rooftop.ps1 --json platform capabilities` | 查看本地服务运行状态、标的数量、模型路由配置状态与平台机器可读能力目录 |
| **市场与持仓总览 (`overview`)** | 访问 `/api/overview/market`、`/api/overview/strategies` 或使用 `.\rooftop.ps1 --json research context --query "核心指数"` | 读取总览指数、国债收益率、真实持仓汇总与运行中模拟盘策略卡片 |
| **数据健康与覆盖检查 (`check-data-health`)** | `.\rooftop.ps1 data coverage`<br>`.\rooftop.ps1 --json data coverage`<br>`.\rooftop.ps1 backtest check <config.json>` | 只读检查本地交易日历缺口、分钟线完整度与回测目标区间的数据就绪状态 |
| **策略评估与回测 (`evaluate-strategies`)** | `.\rooftop.ps1 backtest methods`<br>`.\rooftop.ps1 backtest init ...`<br>`.\rooftop.ps1 backtest run <config.json> --wait`<br>`.\rooftop.ps1 backtest list` / `show <id>` | 初始化策略与独立风控配置、执行样本内/样本外回测评估、查看 ETF 三风格实验（`backtest study`） |
| **周期推进与事件模拟 (`run-cycle`)** | `.\rooftop.ps1 events preview <event.json>`<br>`.\rooftop.ps1 events run <event.json> --yes`<br>`.\rooftop.ps1 cases summary ai_2026` | 预览并运行多角色事件图推演周期，或查看历史案例回放与后验评估 |
| **Agent 任务与技能 (`agent-task`)** | `.\rooftop.ps1 skills list`<br>`.\rooftop.ps1 skills read <skill_name>`<br>`.\rooftop.ps1 skills sync` | 列出或读取供 Agent 调用的标准化操作技能（Skill），同步已保存策略的私人 Skill |

---

## 3. 各子命令详细用法

### 3.1 数据健康与覆盖率检查（只读）

```powershell
# 查看服务状态与本地标的数量汇总
.\rooftop.ps1 data status

# 查看本地日线与分钟线覆盖率摘要（默认展示前 10 个缺口标的）
.\rooftop.ps1 data coverage

# 输出完整 JSON 覆盖率报告（包含全部标的与缺失交易日）
.\rooftop.ps1 --json data coverage
```

> **数据采集与更新入口**：如需更新境内外行情或补充历史 K 线，请切换至同级数据后端目录 `../RoofTop-Data-Backend` 执行：
> ```powershell
> Set-Location -LiteralPath '..\RoofTop-Data-Backend'
> .\rooftop-data.ps1 data status
> .\rooftop-data.ps1 data update --region domestic --mode incremental --wait
> .\rooftop-data.ps1 data update --region overseas --mode incremental --wait
> ```

### 3.2 策略设计与回测评估 (`backtest`)

```powershell
# 1. 列出支持的策略方法与可用因子
.\rooftop.ps1 backtest methods

# 2. 生成策略回测配置模板（不会覆盖已存在的同名文件）
.\rooftop.ps1 backtest init --method ma_trend_20_60 --symbols 601398 --start 2025-10-09 --end 2026-09-30 --cash 9000 --output data_lake/user_configs/ma.json

# 3. 执行回测前数据与规则预检（Preflight Check）
.\rooftop.ps1 backtest check data_lake/user_configs/ma.json

# 4. 提交回测并等待结果（默认超时 600 秒）
.\rooftop.ps1 backtest run data_lake/user_configs/ma.json --wait

# 5. 查询历史回测任务列表与单次详情
.\rooftop.ps1 backtest list
.\rooftop.ps1 --json backtest show bt-<32位任务标识>

# 6. 导出已保存的策略版本或查看 ETF 三风格研究
.\rooftop.ps1 backtest export --template <策略ID> --revision 2 --output data_lake/user_configs/saved.json
.\rooftop.ps1 backtest study
```

### 3.3 研究资料、信源与事件推演 (`research` / `sources` / `events` / `cases`)

```powershell
# 检索本地研究资料与关联上下文
.\rooftop.ps1 --json research context --query "半导体与算力"

# 查看自选信源列表与历史请求延迟记录
.\rooftop.ps1 --json sources list
.\rooftop.ps1 --json sources latency

# 查看事件图列表、推演任务记录与历史案例摘要
.\rooftop.ps1 events graphs
.\rooftop.ps1 events list
.\rooftop.ps1 --json events show <任务ID>
.\rooftop.ps1 cases list
.\rooftop.ps1 --json cases summary ai_2026
.\rooftop.ps1 --json cases summary iran_2026
```

### 3.4 Agent 技能管理与跨 Agent 协作 (`skills` / `platform`)

```powershell
# 输出机器可读的平台能力清单
.\rooftop.ps1 --json platform capabilities

# 列出全部可用 Skill（包含项目内置、私人策略与上游参考）
.\rooftop.ps1 skills list

# 读取指定 Skill 的详细操作说明
.\rooftop.ps1 skills read rooftop-platform
.\rooftop.ps1 skills read rooftop-backtest

# 将 Web 界面已保存的策略模板同步生成私人策略 Skill
.\rooftop.ps1 skills sync
```

- 全部 Skill 索引见 [SKILLS.md](SKILLS.md)，模型网关与多模态协议说明见 [MODEL_APIS.md](MODEL_APIS.md)。
- 内置 DeepSeek Harness 的 `platform_cli` 工具与外部 Agent（如 Codex、Claude Code）共享同一套 CLI 参数结构。

---

## 4. 全局参数与退出码约定

- **全局参数**（需置于子命令前）：
  - `--url <http://127.0.0.1:8765>`：指定本机应用服务地址（仅允许 `127.0.0.1`、`localhost`、`::1` 回环地址，且自动绕过系统 HTTP 代理）。
  - `--json`：输出完整、未裁剪的 JSON 结构。
- **退出码（Exit Codes）**：
  - `0`：查询成功或异步任务已正常受理。
  - `1`：任务执行失败、部分失败或数据预检未通过（`ready: false`）。
  - `2`：命令行参数错误或本地服务连接失败。
  - `3`：`--wait` 等待超时（后台任务仍在继续，可通过 `show` 查询，无需重复提交）。
  - `130`：用户手动中断等待（`Ctrl+C`）。
