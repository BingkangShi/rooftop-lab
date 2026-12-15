# RoofTop Lab 本地插件 CLI 与云端数据服务状态手册

- **返回总目录**：[RoofTop Lab 插件总目录手册 (CLI/README.md)](./README.md)
- **全量命令参数速查**：[CLI 全命令速查手册 (CLI-anything.md)](./CLI-anything.md)

---

## 1. 职责边界、账号云端同步与本机隐私保护

1. **宿主 Coding Agent 原生大模型驱动**：
   - RoofTop Lab 全面适配 **DSH / Google Antigravity / OpenAI Codex App / 腾讯 WorkBuddy / Hermes Agent**（Windows 与 macOS），所有对话问答、投研推理与因子/策略编写均直接复用宿主自身配置的大模型。
2. **RoofTop 云端行情与投研数据服务**：
   - 插件通过内置安全通道按需访问 **RoofTop 云端行情与投研数据服务**（标准化行情与财务数据库、官方推荐因子与策略目录、回测验证服务、因果事件图谱、财经资料库及双向盯盘通知服务）。
3. **随账号跨设备 / 跨 5 款 Agent App 自动云端同步（3 类）**：
   - 正在盯盘的策略配置与调仓日志；
   - 从官方市场收藏的策略与因子（`origin == market_collected`）；
   - 用户自建的事件预测图谱与预测曲线微调。
4. **100% 仅存本机，绝不上传（4 类）**：
   - 用户自创策略（用户域策略）、用户自创因子（用户域因子）、手动录入的账户持仓明细、本地加密存储的邮箱 SMTP 授权码（Windows DPAPI / macOS Keychain）。
   - 严禁执行任何自动代客实盘交易委托。

---

## 2. 连接状态核验（MCP 状态栏与 CLI 自检）

- **可视化面板顶部状态栏**：
  - 打开 RoofTop Lab 面板，顶部导航栏常驻显示 **`RoofTop MCP服务器：连接正常`**（或连接诊断提示），右侧显示可点击的 **`用户名`** 标签（进入 `插件设置 → 用户信息`，仅展示 `用户名`、`注册时间`、`会员管理`）、**`会员等级`** 标签（直达 `用户信息 → 会员管理`）与 **`⚙️ 插件设置`**。
- **跨平台本地 CLI 状态核验**：
  ```powershell
  # 检查本地插件服务、云端数据服务连通状态与研究池行情摘要
  python -m app.cli --json data status

  # 检查跨宿主平台工具与可用 Skill 能力清单
  python -m app.cli --json platform capabilities

  # 检查研究池日线与分钟线覆盖率缺口（只读零下载）
  python -m app.cli --json data coverage
  ```

---

## 3. 核心业务本地 CLI 调用速查

宿主 Coding Agent 统一通过四大 MCP 工具（`rooftop_quant_lab`、`rooftop_event_forecast`、`rooftop_finance_library`、`rooftop_open_panel`）或以下本地 CLI 子命令完成全部投研操作：

### 3.1 总览行情与 K 线动态筹码看板（`quant` / `kline-board`）
```powershell
# 市场总览与多标的实时快照
python -m app.cli --json quant overview
python -m app.cli --json quant quotes --symbols "000001.SH,399001.SZ,510300,HKI.HSTECH,USI.IXIC"

# 多周期 K 线序列与纵轴 100% 价格对齐的动态筹码分布查询
python -m app.cli --json kline-board symbols
python -m app.cli --json kline-board show --symbol 510300 --period 1d
python -m app.cli --json kline-board chip --symbol 510300 --period 60m
```

### 3.2 因子&策略市场与本地收藏（`quant catalog_*`）
```powershell
# 浏览因子&策略市场目录（含 60日均线突破因子、1..8-original 与 1..8-newest）
python -m app.cli --json quant catalog_list
python -m app.cli --json quant catalog_list --query "60日均线"

# 收藏官方策略或因子到本机 user 域（回测与盯盘严格操作本机 user 域副本）
python -m app.cli --json quant catalog_collect --item-id rooftop-official-strategy-skill-1-original
```

### 3.3 因子、策略与数据处理 Skill 回测（`quant backtest_*` / `backtest`）
```powershell
# 查看可用回测方法与本地已就绪 Skill
python -m app.cli --json quant backtest_methods

# 运行策略回测（默认风控护栏：总仓位上限 100%、账户回撤红线 15%、账户单日损失红线 5%）
python -m app.cli --json quant backtest_run --sandbox strategy_skill --params "{\"strategy_id\":\"rooftop_official_strategy_skill_1_original\",\"symbols\":[\"510300\",\"518880\",\"511260\"],\"start_date\":\"2025-01-02\",\"end_date\":\"2026-06-30\"}"

# 标准配置文件式预检、运行与结果读取
python -m app.cli --json backtest check data_lake/user_configs/ma_run.json
python -m app.cli --json backtest run data_lake/user_configs/ma_run.json --wait
python -m app.cli --json backtest show bt-<任务ID>
```

### 3.4 因果事件预测与历史截止日评测（`event-forecast`）
```powershell
# 查询事件因果图谱列表与单图节点详情
python -m app.cli --json event-forecast graphs_list
python -m app.cli --json event-forecast graph_detail --graph-id 1

# 多角色情景博弈推演（先 preview 预检，经用户确认后执行 run）与历史截止日案例评测
python -m app.cli --json event-forecast simulation_preview --config data_lake/user_configs/event_sim.json
python -m app.cli --json event-forecast simulation_run --config data_lake/user_configs/event_sim.json
python -m app.cli --json event-forecast case_evaluate --case ai_2026
```

### 3.5 财经资料库检索与原文核验（`finance-library`）
```powershell
# 精确匹配与向量语义检索研报、财报公告、宏观快讯与创作者投研证据
python -m app.cli --json finance-library search --query "半导体资本开支" --mode exact --limit 20
python -m app.cli --json finance-library search --query "美债期限溢价对高股息红利资产的影响" --mode semantic --limit 15

# 读取单篇原文全文核验具体数据与披露日期
python -m app.cli --json finance-library read_document --id 1024
python -m app.cli --json finance-library sync_library
```

### 3.6 交易时段实时盯盘与通知管理（`quant watch_*` / `watch` / `mail`）
```powershell
# 查看通知通道就绪状态、运行中盯盘策略列表与启动盯盘
python -m app.cli --json mail status
python -m app.cli --json quant watch_list
python -m app.cli --json quant watch_start --params "{\"strategy_id\":\"ma_trend_20_60\",\"initial_cash\":50000,\"symbols\":[\"510300\",\"518880\"]}"
python -m app.cli --json watch snapshot --symbols 510300,600036 --threshold 1.5
```
