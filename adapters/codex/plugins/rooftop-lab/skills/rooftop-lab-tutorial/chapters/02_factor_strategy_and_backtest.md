# 第 2 章：工具一 —— 因子、策略挖掘与回测（`rooftop_quant_lab`）

`rooftop_quant_lab` 是 RoofTop Lab 面向因子研究、异构策略挖掘、数据处理诊断与严格无未来函数沙箱回测的核心统一工具，并与 DSH 扩展界面的 **回测** 面板以及 **DSH 插件设置 → 因子&策略市场** 深度联动。

---

## 2.1 从“因子&策略市场”收藏并使用官方推荐策略/因子

为了防止数据后端推送更新覆盖用户的个人参数，RoofTop Lab 实行严格的 **官方推荐域（`official`）→ 用户域（`user`）写时复制（Copy-on-Collect / Copy-on-Write）隔离机制**：

1. 打开 **DSH 插件设置 → 因子&策略市场**（或让 Agent 调用 `rooftop_quant_lab` 浏览市场目录）。
2. 在市场中查看官方基线策略（`original`）、每日最新演进策略（`newest`）或官方因子说明。
3. 点击 **`收藏并使用`**（或由 Agent 在经你确认后调用收藏动作）：
   - 系统会将完整的异构 Skill 目录（包含 `SKILL.md`、`manifest.json`、`subskills/*.md`、`operators/*.py`、`generated_strategy.py` 等）一键复制到本机用户域 `skills/user/<slug>-user/`。
   - 复制完成后，该策略立即出现在 **回测** 面板的可执行列表中，且后续任何数据后端推送更新都**绝不会覆盖**你的用户域副本。

---

## 2.2 自研三类量化 Skill：因子、策略与数据处理

你可以在 DSH 中直接让 Agent 帮你创建或迭代以下三类量化 Skill（均保存在 `skills/user/*-user/`）：

| Skill 类别 | 核心产出代码文件 | 对应回测沙箱视图 | 典型用途与防未来函数约束 |
| :--- | :--- | :--- | :--- |
| **因子 Skill (`factor_skill`)** | `generated_factor.py` | **因子回测** | 横截面或时序 Alpha 因子挖掘，输出分层回测净值、Rank IC、ICIR 与换手率衰减；财报字段严格受 `notice_date <= t_0` 门控。 |
| **策略 Skill (`strategy_skill`)** | `generated_strategy.py` | **策略回测** | 多子技能（L0/L1/L2）择时与资产配置策略，输出净值曲线、夏普比率、最大回撤、卡玛比率与样本外（OOS）盲测表现。 |
| **数据处理 Skill (`data_analysis_skill`)** | `generated_analysis.py` | **数据处理测试** | 量价结构诊断（如 60 日压力位双头背离、MA60 支撑真伪、CUSUM 波动率变点检测），对照事后 `T+H` ATR 拐点真值做客观混淆矩阵评估。 |

> **异构结构自动可视化**：每当你在 DSH 中查看或修改含有 `manifest.json`、`subskills/` 或 `.py` 算子的异构 Skill 时，Agent 会自动触发 `rooftop-skill-visualizer`，在回复中内嵌最新的 L0/L1/L2 DAG 结构图（仅单文件 `SKILL.md` 不展示结构图）。

---

## 2.3 `rooftop_quant_lab` 与“回测”面板联动流程

### 方式 A：直接在 DSH 对话中驱动

你可以直接对 Agent 说：
- *“列出因子&策略市场里的宏观跨资产策略，帮我收藏 `rooftop-official-strategy-skill-1-newest` 并在 510300、518880、511260 上跑 2025-01-01 至 2026-06-30 的回测。”*
- *“帮我新建一个 20 日量价背离反转因子 Skill，做完 AST 无未来函数校验后跑一次因子分层回测，并把结果同步到回测面板。”*

### 方式 B：跨平台 CLI 预检与执行

**Windows PowerShell：**
```powershell
.\.venv\Scripts\python.exe -m app.cli --json backtest methods
.\.venv\Scripts\python.exe -m app.cli --json backtest init --method ma_trend_20_60 --symbols 510300,518880 --start 2025-01-02 --end 2026-06-30 --output data_lake/user_configs/run.json
.\.venv\Scripts\python.exe -m app.cli --json backtest check data_lake/user_configs/run.json
.\.venv\Scripts\python.exe -m app.cli --json backtest run data_lake/user_configs/run.json --wait
```

**macOS zsh：**
```zsh
rooftop-lab --json backtest methods
rooftop-lab --json backtest init --method ma_trend_20_60 --symbols 510300,518880 --start 2025-01-02 --end 2026-06-30 --output data_lake/user_configs/run.json
rooftop-lab --json backtest check data_lake/user_configs/run.json
rooftop-lab --json backtest run data_lake/user_configs/run.json --wait
```

---

## 2.4 回测纪律红线

1. **先预检后运行**：若 `backtest check` 报告本机日线缺口，Agent 只会如实汇报缺口范围并请求你确认是否从 `:8770` 补齐，不会静默拉取全量历史。
2. **场外基金限制**：场外公募基金仅具备日频单位净值/累计净值（NAV），严禁套用分钟线或成交额/换手率因子。
3. **拒绝过拟合挑参**：报告收益率时必须同步报告最大回撤、夏普比率、双边交易成本假设及样本外区间表现。

> 本章节检索与展示由 L2 算子 `operators/tutorial_helper.py` 提供支持。
