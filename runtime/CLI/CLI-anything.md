# RoofTop Lab CLI 全命令速查手册 (CLI-anything)

- **返回总目录**：[RoofTop Lab 插件总目录手册 (CLI/README.md)](./README.md)
- **三域 Skill 总手册**：[CLI/SKILLS.md](./SKILLS.md)
- **本地插件 CLI 与云端数据服务状态手册**：[CLI/DATA_BACKEND_SERVICES.md](./DATA_BACKEND_SERVICES.md)

本文档完整列出 **RoofTop Lab** Coding Agent 插件（跨平台支持 **Windows** 与 **macOS**，适配 **DSH**、**Antigravity**、**Codex**、**Hermes Agent**）的命令行启动器、全局参数、三大统一工具子命令与全部专项子命令用法。

---

## 1. 跨平台启动器与全局参数

### 1.1 等价启动方式
在插件仓库或安装根目录下，以下启动方式完全等价（推荐宿主 Agent 始终在子命令前附加 `--json` 获取完整机器可读 JSON）：

- **Python 模块直调（跨平台推荐）**：
  - Windows PowerShell：`.\.venv\Scripts\python.exe -m app.cli --json <group> ...`（激活虚拟环境后直接 `python -m app.cli --json ...`）
  - macOS / Linux：`./.venv/bin/python -m app.cli --json <group> ...`
- **内置跨平台包装脚本**：
  - Windows PowerShell：`.\CLI\rooftop-lab.ps1 --json <group> ...`
  - Windows CMD：`CLI\rooftop-lab.cmd --json <group> ...`
  - macOS / Linux：`./CLI/rooftop-lab --json <group> ...`（或全局 `rooftop-lab --json <group> ...`）

### 1.2 全局选项与地址自动探测
全局选项**必须放在子命令组（`<group>`）之前**：
- `--json`：输出完整、未经摘要裁剪的 UTF-8 JSON 结果。
- `--url <http://127.0.0.1:18765>`：显式指定本机 Sidecar HTTP 服务地址（出于安全边界，仅接受 `127.0.0.1`、`localhost`、`::1` 本机回环地址，自动禁用 HTTP 代理与重定向）。
  - 未传 `--url` 时，按 `ROOFTOP_LAB_URL` → `ROOFTOP_LAB_PORT` → `http://127.0.0.1:18765` → `http://127.0.0.1:8765` 顺序自动探测；
  - 若本地 Sidecar 未启动，`tutorial`、`skill-graph`、`skills`、`platform`、`watch`、`mail` 及本地缓存查询类 `quant` / `event-forecast` / `finance-library` 命令均支持**零延迟 Python 离线回退直调**。

### 1.3 标准退出码（Exit Codes）
| 退出码 | 含义与 Agent 处理准则 |
| :---: | :--- |
| `0` | 查询成功、同步执行完成或异步任务已正常受理 |
| `1` | 业务执行失败、部分失败或回测数据预检未就绪（`ready: false`，只汇报缺口，不擅自下载） |
| `2` | 命令行参数校验未通过、缺少 `--yes` 确认或显式指定的 `--url` 无法连接 |
| `3` | `--wait` 等待超时（**后台任务仍在继续运行**；必须用返回的任务 ID 查询进度，严禁重复提交任务） |
| `130` | 用户手动中断等待（`Ctrl+C`） |

---

## 2. 三大统一插件工具 CLI 子命令（与 MCP 工具 1:1 对齐）

### 2.1 `quant` —— 因子、策略挖掘、Skill 管理、回测与盯盘组合（对应 `rooftop_quant_lab`）

支持全部 21 个动作，可通过具名选项或 `--params '<JSON>'` / `--config <file.json>` 传参：

```powershell
# 行情总览、实时报价与多周期 K 线
python -m app.cli --json quant overview
python -m app.cli --json quant quotes --symbols "000001.SH,399001.SZ,510300,HKI.HSTECH,USI.IXIC"
python -m app.cli --json quant kline --symbol 510300 --period 1d
python -m app.cli --json quant kline --symbol 510300 --period 30m

# 因子&策略市场目录浏览与一键收藏到本机 user 域 (skills/user/<slug>-user/)
python -m app.cli --json quant catalog_list --query "红利"
python -m app.cli --json quant catalog_collect --item-id rooftop-official-strategy-skill-1-original

# 用户域与任意路径 Skill 列表、检视（异构 Skill 自动附带纯 SVG 1.1 visualization）与保存
python -m app.cli --json quant user_skills_list
python -m app.cli --json quant skill_inspect --target rooftop-lab-tutorial
python -m app.cli --json quant skill_save --name my-lowvol-factor --title "20日低波反转因子" --category factor_skill --content "# 低波反转因子规则"

# 回测方法查询、预检、三大沙箱执行（strategy_skill | factor_skill | data_analysis_skill | factor）与状态轮询
python -m app.cli --json quant backtest_methods
python -m app.cli --json quant backtest_preflight --config data_lake/user_configs/ma_run.json
python -m app.cli --json quant backtest_run --config data_lake/user_configs/ma_run.json --wait
python -m app.cli --json quant backtest_run --sandbox data_analysis_skill --params "{\"skill_id\":\"da-60d-resistance-double-top\",\"symbols\":[\"510300\"]}"
python -m app.cli --json quant backtest_status --id bt-<32位任务标识>

# 自动盯盘策略管理、实时快照、调仓纪律扫描与本机手工持仓台账
python -m app.cli --json quant watch_list
python -m app.cli --json quant watch_snapshot --symbols "510300,518880,600036"
python -m app.cli --json quant watch_start --params "{\"strategy_id\":\"ma_trend_20_60\",\"initial_cash\":50000,\"symbols\":[\"510300\"]}"
python -m app.cli --json quant watch_stop --id <盯盘策略ID>
python -m app.cli --json quant rebalance_alerts --params "{\"force\":true,\"send_now\":false}"
python -m app.cli --json quant portfolio_list
python -m app.cli --json quant portfolio_upsert --params "{\"symbol\":\"510300\",\"quantity\":1000,\"cost_price\":3.90}"
python -m app.cli --json quant portfolio_delete --params "{\"symbol\":\"510300\"}"
```

### 2.2 `event-forecast` —— 因果事件图谱、多角色推演与截止日案例（对应 `rooftop_event_forecast`）

```powershell
# 事件因果图谱列表、单图详情与新命题图谱构建
python -m app.cli --json event-forecast graphs_list --lang zh
python -m app.cli --json event-forecast graph_detail --graph-id 1
python -m app.cli --json event-forecast graph_build --prompt "全球存储芯片资本开支收缩对半导体ETF的供需传导"

# 多角色情景博弈（先 simulation_preview 预检，经确认后 simulation_run）
python -m app.cli --json event-forecast simulation_list
python -m app.cli --json event-forecast simulation_preview --config data_lake/user_configs/event_sim.json
python -m app.cli --json event-forecast simulation_run --config data_lake/user_configs/event_sim.json
python -m app.cli --json event-forecast simulation_show --id <推演ID>

# 固定信息截止日（cutoff）历史案例评测
python -m app.cli --json event-forecast cases_list
python -m app.cli --json event-forecast case_summary --case ai_2026
python -m app.cli --json event-forecast case_show --case iran_2026
python -m app.cli --json event-forecast case_evaluate --case ai_2026
```

### 2.3 `finance-library` —— 财经资料库检索与证据核验（对应 `rooftop_finance_library`）

```powershell
# 精确匹配（exact）与向量语义检索（semantic）
python -m app.cli --json finance-library search --query "半导体库存周期" --mode exact --limit 20
python -m app.cli --json finance-library search --query "高股息红利资产与长端国债利差" --mode semantic --limit 15

# 文档目录、单篇原文阅读、视频图文证据提取、主题研究上下文与资料库增量同步
python -m app.cli --json finance-library list_documents --query "财报" --limit 30
python -m app.cli --json finance-library read_document --id 1024
python -m app.cli --json finance-library creator_evidence --query "净现比" --limit 10
python -m app.cli --json finance-library research_context --query "黄金央行购金与美债实际利率"
python -m app.cli --json finance-library sync_library
```

---

## 3. 专项固定功能 CLI 子命令速查

### 3.1 K线看板与动态筹码分布（`kline-board`）
详见 [FIXED_KLINE_BOARD.md](./FIXED_KLINE_BOARD.md) 与 [`rooftop-kline-board`](../skills/infra/rooftop-kline-board/SKILL.md)：
```powershell
python -m app.cli --json kline-board symbols
python -m app.cli --json kline-board show --symbol 510300 --period 1d
python -m app.cli --json kline-board chip --symbol 510300 --period 60m
python -m app.cli --json kline-board url --symbol 510300 --period 1d
```

### 3.2 章节化交互教程与异构 Skill 纯 SVG 可视化（`tutorial` / `skill-graph` / `skills` / `platform`）
详见 [SKILLS.md](./SKILLS.md)、[`rooftop-lab-tutorial`](../skills/infra/rooftop-lab-tutorial/SKILL.md) 与 [`rooftop-skill-visualizer`](../skills/infra/rooftop-skill-visualizer/SKILL.md)：
```powershell
# 6 大章节异构教程列表、单章阅读与全文问答检索
python -m app.cli --json tutorial list
python -m app.cli --json tutorial show 02
python -m app.cli --json tutorial search --query "收藏并使用"

# 异构 Skill L0/L1/L2 拓扑检测与纯 SVG 1.1 结构图渲染（单文件 SKILL.md 自动返回 is_heterogeneous=false 不出图）
python -m app.cli --json skill-graph inspect rooftop-lab-tutorial
python -m app.cli --json skill-graph render "skills/official/rooftop-official-strategy-skill-1-original-official"

# 列出与读取内置 Skill 目录，或导出已保存回测策略模板
python -m app.cli --json skills list
python -m app.cli --json skills read rooftop-backtest
python -m app.cli --json skills sync

# 输出机器可读的跨宿主平台能力目录
python -m app.cli --json platform capabilities
```

### 3.3 研究池数据状态、覆盖率审计与增量同步（`data`）
详见 [FIXED_DATA_AND_PLATFORM.md](./FIXED_DATA_AND_PLATFORM.md)：
```powershell
python -m app.cli --json data status
python -m app.cli --json data coverage
python -m app.cli --json data update --scope watchlist --region domestic --yes --wait
python -m app.cli --json data repair --region domestic --symbols 510300,600036 --yes --wait
python -m app.cli --json data job <任务ID>
python -m app.cli --json data cancel <任务ID> --yes
python -m app.cli --json data settings --network on --workers 16 --yes
```

### 3.4 配置文件式策略回测与 ETF 三风格研究（`backtest`）
详见 [FIXED_BACKTEST_SANDBOX.md](./FIXED_BACKTEST_SANDBOX.md)：
```powershell
python -m app.cli --json backtest methods
python -m app.cli --json backtest init --method ma_trend_20_60 --symbols 510300 --start 2025-01-02 --end 2026-06-30 --cash 10000 --output data_lake/user_configs/ma.json
python -m app.cli --json backtest check data_lake/user_configs/ma.json
python -m app.cli --json backtest run data_lake/user_configs/ma.json --wait
python -m app.cli --json backtest list
python -m app.cli --json backtest show bt-<32位任务标识>
python -m app.cli --json backtest export --template <策略模板ID> --revision 1 --output data_lake/user_configs/exported.json
python -m app.cli --json backtest study
```

### 3.5 盘中实时盯盘与多渠道告警通知（`watch` / `mail`）
详见 [FIXED_WATCH_AND_NOTIFY.md](./FIXED_WATCH_AND_NOTIFY.md)：
```powershell
python -m app.cli --json watch snapshot --symbols 510300,600036 --category etf --rankings --threshold 1.5
python -m app.cli --json watch alerts --send --yes
python -m app.cli --json mail status
python -m app.cli --json mail digest --symbols 510300,518880 --yes
python -m app.cli --json mail send --subject "[RoofTop Lab] 提醒" --body "触及预设风控复核线。" --yes
python -m app.cli --json mail flush --yes
```

### 3.6 投资标的三大异构数据分析 Skill 算子直调（`target-analysis` / 别名 `targets`）
对应内置 L0/L1/L2 异构数据分析 Skill [`da-stock-target-analysis`](./skills/data_analysis/da-stock-target-analysis/SKILL.md)、[`da-etf-target-analysis`](./skills/data_analysis/da-etf-target-analysis/SKILL.md) 与 [`da-bond-target-analysis`](./skills/data_analysis/da-bond-target-analysis/SKILL.md)（支持缓存秒级读取与离线本地 SQLite 自动回退）：
```powershell
# 1. A股个股五步选股与深度诊断（da-stock-target-analysis）
python -m app.cli --json target-analysis stock overview
python -m app.cli --json target-analysis stock industries
python -m app.cli --json target-analysis stock rank --industry manufacturing_shipping --sort-by composite --top 15
python -m app.cli --json target-analysis stock diagnose --symbol 600519.SH

# 2. A股ETF赛道景气度、多周期轮动与七维优选（da-etf-target-analysis）
python -m app.cli --json target-analysis etf overview
python -m app.cli --json target-analysis etf tracks
python -m app.cli --json target-analysis etf rotation
python -m app.cli --json target-analysis etf rank --sort-by sharpe --top 15
python -m app.cli --json target-analysis etf diagnose --symbol 512800

# 3. 债基与固收利率期限结构及底层穿透（da-bond-target-analysis）
python -m app.cli --json target-analysis bond overview
python -m app.cli --json target-analysis bond rates
python -m app.cli --json target-analysis bond rank --pure-rate-only
python -m app.cli --json target-analysis bond penetrate --symbol FUND.013138
```

### 3.7 兼容细粒度研究、信源与事件推演命令（`research` / `sources` / `events` / `cases`）
```powershell
python -m app.cli --json research context --query "半导体与算力资本开支"
python -m app.cli --json sources list
python -m app.cli --json sources latency
python -m app.cli --json events graphs
python -m app.cli --json events preview data_lake/user_configs/event.json
python -m app.cli --json events run data_lake/user_configs/event.json --yes
python -m app.cli --json cases list
python -m app.cli --json cases summary ai_2026
```
