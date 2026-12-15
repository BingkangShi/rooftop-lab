# 插件固定功能手册 2：策略与因子回测沙箱（附 Infra Skill `rooftop-data-skill-tester`）

- **返回总目录**：[RoofTop Lab 插件总目录手册 (CLI/README.md)](./README.md)
- **配套 `infra` 域 Skill**：[`rooftop-backtest-infra`](../skills/infra/rooftop-backtest-infra/SKILL.md) · [`rooftop-data-skill-tester-infra`](../skills/infra/rooftop-data-skill-tester-infra/SKILL.md)
- **相关三域 Skill 手册**：[三域 Skill 架构、开发与可视化总手册 (CLI/SKILLS.md)](./SKILLS.md)
- **对应可视化面板**：顶栏 **`因子&策略市场`**（`rooftop_open_panel(view="market")`，自动规范化至 `strategyrefs`）与 **`回测`**（`rooftop_open_panel(view="strategy")`）

---

## 1. 标准三步工作流（收藏 → 回测 → 一键盯盘）

1. **第一步（收藏到本地 `user` 域）**：在顶栏 **`因子&策略市场`** 选择官方因子或策略（如 `60日均线突破因子`、`1..8-original` 或 `1..8-newest`），点击 **`⭐ 收藏并使用`**（或调用 `quant catalog_collect`）复制到本机 `skills/user/<slug>-user/`。回测与实盘盯盘严格作用于本机 `user` 域条目。
2. **第二步（配置参数并运行回测）**：切换至顶栏 **`回测`**（严格聚焦 **`策略回测`** 与 **`因子回测`** 两大页面），选择已收藏或自建的本地策略/因子，在可拖拽缩放的运行框架图画布核对结构，设置回测区间与风控参数并点击 **`运行策略回测`** 或 **`运行因子回测`**。针对 `data_analysis_skill` 的统计显著性与因果压测不占用固定页面，由 `infra` 域异构 Skill **`rooftop-data-skill-tester`** 按需调用执行。
3. **第三步（一键转入实时盯盘）**：回测完成后，直接在 **`回测 → 策略回测`**（参数操作栏或 `回测结果` 顶栏横幅，以及 `因子&策略市场` 已收藏卡片）点击 **`⚡ 使用这个策略进行盯盘`**，设定初始本金、硬止损线、通知邮箱与可选初始持仓；也可在对话中调用 `rooftop_quant_lab(action="watch_start", ...)` 直接开启盯盘。

---

## 2. 输入参数、风控默认值与 JSON 输出字段

### 2.1 因子回测（`sandbox="factor"` / `sandbox="factor_skill"`）
- **核心输入参数**：
  - `factor_id` / `skill_id`：内置单因子（如 `momentum_20d`、`price_reversion_z20`、`volatility_20d`、`volume_acceleration_5d`、`pb_roe_safety`、`orderflow_imbalance_10d`）或本地 `user` 域因子 Skill（如收藏后的 `60日均线突破因子`）；
  - `symbols`：参与横截面测试的标的池列表；
  - `start_date` / `end_date`：历史检验起止日期（`YYYY-MM-DD`）；
  - `validation`：`none`（全区间）、`holdout`（前段训练 / 后段盲测）或 `walk_forward`（固定参数滚动样本外检验）。
- **核心 JSON 输出维度**：
  1. **因子有效性**：`rank_ic`、`normal_ic`、`icir`、`t_stat`、`win_rate` 及累积 IC 序列；
  2. **生命周期与衰减**：20 日滚动 IC、`half_life`（`T+1` 至 `T+40` 衰减曲线）、样本外保持率与无未来函数核验状态；
  3. **五分位分层单调性**：`Q1`（Top 20%）至 `Q5`（Bottom 20%）分层净值序列与单调秩相关系数；
  4. **多空超额与回撤**：`Q1 - Q5` 多空对冲净值、多空夏普比率、最大回撤与水下恢复期；
  5. **自相关与换手率**：相邻交易日截面排名自相关系数、`Q1` 单日换手率与建议调仓周期。

### 2.2 策略回测（标准方法 & `sandbox="strategy_skill"`）
- **执行与记账参数**：
  - `execution_mode`：`cash_ledger`（**推荐默认**，虚拟现金与份额账本，原价成交 + 真实除权除息现金分红与红利税入账）、`price_only`（纯价格/净值收益率口径）、`qfq_approx`（前复权近似口径）；
  - `interval`：`1d`（默认）或分钟级 `1m`、`5m`、`15m`、`30m`、`60m`；
  - `initial_cash`（默认 `10000`）、`rebalance_days`（默认 `5`）、`top_n`（默认 `5`）、单边佣金与滑点（默认各万分之 `1.0`，双边 `fee_bps = 2.0`）。
- **8 项独立风控护栏与默认值**：
  - **总仓位上限**：默认 **`100%`**
  - **账户回撤红线**：默认 **`15%`**
  - **账户单日损失红线**：默认 **`5%`**
  - 单标的硬止损（默认 `10%`）、单标的止盈（默认 `45%`）、移动止损（默认 `15%`）、单标的仓位上限（默认 `35%`）、止损/回撤触发后冷静期（默认 `5` 交易日）。
- **核心 JSON 输出字段**：
  - `metrics`（年化收益率、累计收益率、超额 Alpha、夏普比率、最大回撤、卡玛比率、胜率、换手率，含全区间与样本内/样本外分段指标）；
  - `equity_curve` / `benchmark_curve`（策略净值与基准对比序列）；
  - `trades` / `rebalance_ledger`（逐笔买卖调仓、分红入账与风控触发轨迹）。

### 2.3 数据分析 Skill 自动化测试（`infra` 域 `rooftop-data-skill-tester`）
- **定位说明**：回测 UI 面板聚焦于「策略回测」与「因子回测」；针对量价结构诊断、波动率变点检测、流动性预警及 `da-stock-target-analysis`、`da-etf-target-analysis`、`da-bond-target-analysis` 等 `da-*` 诊断型 Skill 的核验，统一封装为 `infra` 域异构 Skill **`rooftop-data-skill-tester`**（调用 `skills/infra/rooftop-data-skill-tester-infra/operators/data_skill_tester_cli.py`）。
- **核心输入参数**：`--list`、`--skill-id`、`--symbols`、`--start-date`、`--end-date`、滚动窗口 `--window`（默认 `20`）、真值跨度 `--horizon`（默认 `10`）、脏数据注入比例 `--dirty-noise-pct`（默认 `5.0%`）、显著性水平 `--alpha`（默认 `0.05`）、`--json`。
- **核心 JSON 输出字段**：跨标的 `-log10(p)` 统计显著性谱、2×2 事后真值混淆矩阵（`precision` / `recall` / `f1` / `roc_auc`）、Brier 概率校准评分、前缀截断无未来函数断言（`max_prefix_diff == 0.0`）与 5 级脏数据（`NaN` / `±5σ`）稳定性保持率。

---

## 3. MCP 工具与跨平台 CLI 调用示例

### 3.1 `rooftop_quant_lab` 统一 CLI（`quant`）
```powershell
# 1. 浏览「因子&策略市场」并收藏到本机 user 域
python -m app.cli --json quant catalog_list
python -m app.cli --json quant catalog_collect --item-id rooftop-official-strategy-skill-1-original

# 2. 查看可用回测方法与本地已就绪 Skill
python -m app.cli --json quant backtest_methods

# 3. 运行策略 Skill / 因子 Skill / 数据处理 Skill 回测
python -m app.cli --json quant backtest_run --sandbox strategy_skill --params "{\"strategy_id\":\"rooftop_official_strategy_skill_1_original\",\"symbols\":[\"510300\",\"518880\",\"511260\"],\"start_date\":\"2025-01-02\",\"end_date\":\"2026-06-30\"}"
python -m app.cli --json quant backtest_run --sandbox data_analysis_skill --params "{\"skill_id\":\"da-60d-resistance-double-top\",\"symbols\":[\"510300\",\"600036\"]}"
python -m app.cli --json quant backtest_run --sandbox data_analysis_skill --params "{\"skill_id\":\"da-stock-target-analysis\",\"symbols\":[\"600519\",\"600036\"]}"
python -m app.cli --json quant backtest_run --sandbox data_analysis_skill --params "{\"skill_id\":\"da-etf-target-analysis\",\"symbols\":[\"510300\",\"512800\"]}"
python -m app.cli --json quant backtest_run --sandbox data_analysis_skill --params "{\"skill_id\":\"da-bond-target-analysis\",\"symbols\":[\"511260\"]}"
```

### 3.2 JSON 配置文件回测流程（`backtest init -> check -> run -> show`）
```powershell
python -m app.cli --json backtest methods
python -m app.cli --json backtest init --method ma_trend_20_60 --symbols 510300,518880 --start 2025-01-02 --end 2026-06-30 --cash 10000 --interval 1d --validation holdout --output data_lake/user_configs/ma_run.json
python -m app.cli --json backtest check data_lake/user_configs/ma_run.json
python -m app.cli --json backtest run data_lake/user_configs/ma_run.json --wait
python -m app.cli --json backtest list
python -m app.cli --json backtest show bt-<32位任务标识>
python -m app.cli --json backtest study
```

---

## 4. 回测合规红线

1. **严禁未来函数（Zero Lookahead）**：财务报表指标严格受法定披露日 `notice_date <= t_0` 门控；日线信号按收盘后规则在当日收盘或下一交易日撮合。
2. **场外基金限制**：场外公募基金（`FUND.*`）仅支持日频单位/累计净值，禁用分钟级周期（`1m`–`60m`）及盘口成交额/换手率因子。
3. **幂等防重交与完整风险披露**：`--wait` 超时（退出码 `3`）时后台任务仍在继续，须通过原 `bt-<key>` 执行 `backtest show` 或 `quant backtest_status` 查询；汇报收益率时必须同步披露最大回撤、夏普比率、交易成本假设及样本外表现。
