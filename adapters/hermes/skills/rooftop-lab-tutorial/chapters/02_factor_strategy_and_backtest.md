# 第 2 章：因子&策略市场 → 回测 → 一键盯盘标准操作流程（`rooftop_quant_lab`）

回测与实时盯盘严格作用于本机 `user` 域（`skills/user/<slug>-user/`）条目，确保官方每日更新绝不覆盖你的本地参数。请严格按以下三步顺序操作：

---

## 2.1 标准三步操作顺序

### 第一步：在顶栏 `因子&策略市场` 点击 `⭐ 收藏并使用`
1. 切换到顶栏 **`因子&策略市场`**（或由 Agent 调用 `rooftop_quant_lab(action="catalog_list")` 检索目录）。
2. 选择目标官方因子（如 **`60日均线突破因子`**）或官方策略（如 `rooftop-official-strategy-skill-1..8-original` 基准版 / `1..8-newest` 每日最新版）。
3. 点击卡片上的 **`⭐ 收藏并使用`**（或由 Agent 调用 `rooftop_quant_lab(action="catalog_collect", item_id="...")`），将其完整复制到本机 `skills/user/<slug>-user/`。

### 第二步：切换到顶栏 `回测` 配置参数并运行回测
1. 切换到顶栏 **`回测`**，按类别选择 **`策略回测`** 或 **`因子回测`**（回测 UI 专注策略与因子两大核心回测；`data_analysis_skill` 测试由 `infra` 域异构 Skill `rooftop-data-skill-tester` 提供）。
2. 选中刚收藏或自建的本地因子/策略，在上方**可拖拽、可滚轮缩放的运行框架图画布**中核对模块拓扑。
3. 配置回测起止日期、标的池与风控阈值（策略回测默认风控护栏：**总仓位上限 `100%`**、**账户回撤红线 `15%`**、**账户单日损失红线 `5%`**；默认采用 `cash_ledger` 原价成交＋真实分红账本口径）。
4. 点击 **`运行因子回测`** 或 **`运行策略回测`**（或由 Agent 调用 `rooftop_quant_lab(action="backtest_run", ...)`），查看分层单调性、IC/ICIR、净值曲线、最大回撤、夏普比率与样本外盲测表现。

### 第三步：一键开启实时盯盘（UI 按钮或 Agent 工具直调）
- **在面板界面一键启动**：五个 Agent App 的聊天消息均不支持内嵌可点击按钮（Agent 绝不会在聊天文本里输出伪造的 `[启动盯盘]` 占位符），请在可视化界面的 **`回测 → 策略回测`** 页面（参数操作栏或 **`回测结果`** 顶栏横幅，以及 `因子&策略市场` 已收藏策略卡片上）点击 **`⚡ 使用这个策略进行盯盘`**，设置初始本金、硬止损线、通知邮箱及可选初始持仓即可启动：
  - **DSH / Hermes Agent**：直接在工作台顶栏切换到 **`回测`** 点击按钮；
  - **OpenAI Codex**：调用 `rooftop_open_panel(view="strategy")` 后在右侧边栏 In-App Browser 中直接点击；
  - **Google Antigravity / 腾讯 WorkBuddy**：在右侧 MCP App 面板点击顶部 **`🖥️ 内嵌完整交互画布`**（或 **`📈 打开完整视图 ↗`**）进入完整策略回测页点击按钮。
- **在对话中委托 Agent 直接启动**：直接告知初始本金、标的与通知邮箱，由 Agent 调用 `rooftop_quant_lab(action="watch_start", ...)`（需已绑定通知通道，或在参数中提供 `quick_bind_email` 快速绑定邮箱）。

> **五端回测结果一致性**：DSH、Antigravity、Codex、WorkBuddy 与 Hermes Agent 全部共用本机同一套回测引擎与 `skills/user/` 本地策略域，只要策略代码与参数一致，五个客户端产出的收益率、最大回撤、成交笔数与净值曲线完全一致。

---

## 2.2 自研三类量化 Skill 与自动可视化

| Skill 类别 | 核心入口脚本 | 对应 `回测` 子页签 | 核心输出指标 |
| :--- | :--- | :--- | :--- |
| **因子 Skill (`factor_skill`)** | `generated_factor.py` | **因子回测** | Rank IC / ICIR、`T+1..T+40` 半衰期衰减、`Q1 → Q5` 五分位单调净值、多空超额与换手率（财报指标受 `notice_date <= t_0` 门控）。 |
| **策略 Skill (`strategy_skill`)** | `generated_strategy.py` | **策略回测** | `cash_ledger` 分红账本净值曲线、年化收益、夏普比率、最大回撤、样本内外对比与逐笔调仓轨迹。 |
| **数据分析 Skill (`data_analysis_skill`)** | `generated_analysis.py` | **Infra Skill (`rooftop-data-skill-tester`)** | 通过 `data_skill_tester_cli.py` 检验跨标的 `-log10(p)` 显著性谱、事后 `T+H` 真值 2×2 混淆矩阵 (`F1/ROC-AUC`)、零前视因果 (`max_prefix_diff == 0.0`) 与 5 级脏数据（`NaN` / `±5σ`）压测保持率。 |

> **异构 Skill 自动可视化**：查看、创建或修改多文件异构 Skill 时，Agent 自动嵌入 Markdown 结构图（`![<Skill 名称> 异构 Skill 结构图]` 紧接 `(<svg_path>)`）并附 L0/L1/L2 拓扑摘要；单文件 `SKILL.md` 绝不出图。

---

## 2.3 跨平台 CLI 示例（Windows vs macOS）

> **系统路径差异**：Windows 下默认位于 `%USERPROFILE%\.rooftop-lab\runtime`（使用 `.\.venv\Scripts\python.exe`）；macOS 下位于 `~/.rooftop-lab/runtime`（独立虚拟环境 `~/.rooftop-lab/venv/bin/python3` 或全局 `rooftop-lab` 命令）。

**Windows PowerShell：**
```powershell
.\.venv\Scripts\python.exe -m app.cli --json quant catalog_list
.\.venv\Scripts\python.exe -m app.cli --json quant catalog_collect --item-id rooftop-official-strategy-skill-1-original
.\.venv\Scripts\python.exe -m app.cli --json backtest check data_lake/user_configs/run.json
.\.venv\Scripts\python.exe -m app.cli --json backtest run data_lake/user_configs/run.json --wait
```

**macOS zsh：**
```zsh
~/.rooftop-lab/venv/bin/python3 -m app.cli --json quant catalog_list
~/.rooftop-lab/venv/bin/python3 -m app.cli --json quant catalog_collect --item-id rooftop-official-strategy-skill-1-original
~/.rooftop-lab/venv/bin/python3 -m app.cli --json backtest check data_lake/user_configs/run.json
~/.rooftop-lab/venv/bin/python3 -m app.cli --json backtest run data_lake/user_configs/run.json --wait
```

---

## 2.4 回测合规红线

1. **先预检后运行**：若 `backtest check` 报告日历缺口，仅如实汇报缺口范围并征求用户确认是否补齐，绝不静默下载。
2. **场外基金限制**：场外公募基金（`FUND.*`）仅支持日频净值，严禁开启分钟周期或引用盘口量额/换手率因子。
3. **收益与风险成对披露**：汇报收益率时必须同步列出最大回撤、夏普比率、交易成本假设与样本外表现。

> 本章节检索与展示由 L2 算子 `operators/tutorial_helper.py` 提供支持。
