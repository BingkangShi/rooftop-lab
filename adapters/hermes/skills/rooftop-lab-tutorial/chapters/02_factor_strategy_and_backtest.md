# 第 2 章：因子&策略市场 → 回测 → 一键盯盘标准三步曲（`rooftop_quant_lab`）

回测与实时盯盘严格作用于本机 `user` 域（`skills/user/<slug>-user/`）条目，确保官方每日更新绝不覆盖你的本地参数。

---

## 2.1 标准三步操作顺序

### 第一步：在顶栏 `因子&策略市场` 点击 `⭐ 收藏并使用`
1. 切换到顶栏 **`因子&策略市场`**（或由 Agent 调用 `rooftop_quant_lab(action="catalog_list")`）。
2. 选择目标官方因子（如 **`60日均线突破因子`**）或官方策略（`1..8-original` 基准版 / `1..8-newest` 每日最新版）。
3. 点击卡片 **`⭐ 收藏并使用`**（或调用 `rooftop_quant_lab(action="catalog_collect", item_id="...")`），完整复制到本机 `skills/user/<slug>-user/`（从市场收藏的条目会随账号跨设备同步，见第 6 章）。

### 第二步：切换到顶栏 `回测` 配置参数并运行验证
1. 切换到顶栏 **`回测`**，选择 **`策略回测`** 或 **`因子回测`**（`data_analysis_skill` 核验由 `infra` 域异构 Skill `rooftop-data-skill-tester` 提供）。
2. 选中本地因子/策略，在可拖拽缩放的运行框架图画布核对模块拓扑。
3. 配置回测区间、标的池、**K 线周期与成交时机**及风控阈值：
   - **K 线周期 (`bar_granularity`)**：支持 `1d`（默认日线）及 `5m` / `15m` / `30m` / `60m` 分钟线原生回测（日线按 `rebalance_days` 调仓，默认 `5` 个交易日；分钟线按 `rebalance_bars` 调仓，默认 `1` 根 K 线）。
   - **信号与成交时机 (`execution_timing`)**：日频策略默认 `pre_close`（**尾盘 14:45 发出信号 → 14:50 成交，收盘前 15 分钟窗口**），也可选 `next_open`（次日 09:30 开盘成交）；分钟线策略自动使用 `next_bar_open`（下一根 K 线开盘成交）。
   - **风控护栏与账本**：策略回测默认风控护栏为**总仓位上限 `100%`**、**账户回撤红线 `15%`**、**单日损失红线 `5%`**；默认 `cash_ledger` 原价成交 + 真实分红账本口径，因子&策略市场展示指标与本地沙箱回测保持 `0.00%` 偏差对齐。
4. 点击 **`运行因子回测`** 或 **`运行策略回测`**（或调用 `rooftop_quant_lab(action="backtest_run", ...)`），核验 IC/ICIR、五分位单调性、净值曲线、最大回撤、夏普比率与样本外盲测表现。

### 第三步：一键转入实时盯盘
- **面板按钮一键启动**：在 **`回测 → 策略回测`**（参数栏或 **`回测结果`** 顶栏横幅，以及 `因子&策略市场` 已收藏卡片）点击 **`⚡ 使用这个策略进行盯盘`**，填写初始本金、硬止损线、通知邮箱及可选初始持仓即可：
  - **DSH / Hermes Agent**：直接在工作台顶栏进入 **`回测`** 点击按钮；
  - **OpenAI Codex App**：调用 `rooftop_open_panel(view="strategy")` 后在右侧 In-App Browser 侧边栏直接点击；
  - **Google Antigravity / 腾讯 WorkBuddy**：在右侧 MCP 面板点击顶部 **`🖥️ 内嵌完整交互画布`**（或 **`📈 打开完整视图 ↗`**）进入完整回测页点击按钮。
- **对话直调**：告知初始本金、标的与通知邮箱，由 Agent 调用 `rooftop_quant_lab(action="watch_start", ...)`（未绑定通知时可传 `quick_bind_email` 快速绑定邮箱）。

> **五端回测结果一致性**：DSH、Antigravity、Codex、WorkBuddy 与 Hermes Agent 共用本机同一套回测引擎与 `skills/user/`，相同策略与参数产出 100% 一致的净值、回撤与成交记录。

---

## 2.2 三类量化 Skill 与输出指标

| Skill 类别 | 核心入口脚本 | 验证入口 | 核心输出指标 |
| :--- | :--- | :--- | :--- |
| **因子 Skill (`factor_skill`)** | `generated_factor.py` | `回测 → 因子回测` | Rank IC / ICIR、`T+1..T+40` 半衰期衰减、`Q1 → Q5` 单调净值、多空超额与换手率（财报指标受 `notice_date <= t_0` 门控）。 |
| **策略 Skill (`strategy_skill`)** | `generated_strategy.py` | `回测 → 策略回测` | `cash_ledger` 分红账本净值、年化收益、夏普比率、最大回撤、样本内外对比与逐笔调仓轨迹。 |
| **数据分析 Skill (`data_analysis_skill`)** | `generated_analysis.py` | Infra Skill `rooftop-data-skill-tester` | 跨标的 `-log10(p)` 显著性谱、事后 `T+H` 真值 2×2 混淆矩阵 (`F1/ROC-AUC`)、零前视因果 (`max_prefix_diff == 0.0`) 与脏数据（`NaN` / `±5σ`）压测保持率。 |

---

## 2.3 跨平台 CLI 示例

**Windows PowerShell**（在 `%USERPROFILE%\.rooftop-lab\runtime` 执行，Python 位于 `%USERPROFILE%\.rooftop-lab\venv\Scripts\python.exe`）：
```powershell
$py = "$env:USERPROFILE\.rooftop-lab\venv\Scripts\python.exe"
& $py -m app.cli --json quant catalog_list
& $py -m app.cli --json quant catalog_collect --item-id rooftop-official-strategy-skill-1-original
& $py -m app.cli --json backtest check data_lake/user_configs/run.json
& $py -m app.cli --json backtest run data_lake/user_configs/run.json --wait
```

**macOS Terminal (zsh)**（`cd ~/.rooftop-lab/runtime` 后执行）：
```zsh
~/.rooftop-lab/venv/bin/python3 -m app.cli --json quant catalog_list
~/.rooftop-lab/venv/bin/python3 -m app.cli --json quant catalog_collect --item-id rooftop-official-strategy-skill-1-original
~/.rooftop-lab/venv/bin/python3 -m app.cli --json backtest check data_lake/user_configs/run.json
~/.rooftop-lab/venv/bin/python3 -m app.cli --json backtest run data_lake/user_configs/run.json --wait
```

---

## 2.4 回测合规红线

1. **先预检后运行**：若 `backtest check` 报告日历缺口，仅汇报缺口范围并征求用户确认是否补齐，绝不静默下载。
2. **场外基金限制**：场外公募基金（`FUND.*`）仅支持日频净值，禁止开启分钟周期或引用盘口量额/换手率因子。
3. **收益与风险成对披露**：汇报收益率时必须同步列出最大回撤、夏普比率、交易成本假设与样本外表现。
