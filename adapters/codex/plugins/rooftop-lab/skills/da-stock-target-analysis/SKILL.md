---
name: da-stock-target-analysis
title: "A股个股五步选股与深度诊断数据分析 Skill"
description: "基于固定五步选股框架对 8 大一级行业、70+ 核心 A 股标的执行盈利质量、资产负债与现金流排雷、三年估值分位与量价收益风险比综合排名及单股深度诊断。"
skill_category: data_analysis_skill
paradigm: heterogeneous_skill
tags: ["估值选股"]
creator: "RoofTop Lab 官方投研"
version: 1.0.0
architecture: "L0 五步选股总控路由 -> L1 行业估值与盈利质量 / 财务安全排雷与估值带 / 风险收益排名与单股档案 -> L2 行业选股算子与时序因果诊断"
ground_truth_mode: atr_inflection
---

# A股个股五步选股与深度诊断数据分析 Skill (`da-stock-target-analysis`)

本异构数据分析 Skill 将原 **投资标的分析 · A股个股五步法工作台** 完整沉淀为 **L0 → L1 → L2** 三层可执行投研与统计诊断组件包，兼具 **全行业截面五步选股排名/单股深度体检（CLI & Python 算子）** 与 **数据处理 Skill 测试沙箱因果量价质量诊断（`#dataskillbtView`）** 双重能力。

组件编排清单见 [manifest.json](manifest.json)，沙箱时序验证算子见 [generated_analysis.py](generated_analysis.py)。

---

## 一、L0 总控路由与固定五步选股评估体系

本 Skill 严格遵循无未来函数（财报受法定披露日 `notice_date <= t_0` 门控、行情仅取 `<= t_0` 已收盘序列）的固定五步评估流程，按序调度三大 L1 领域子模块：

1. **L1 子模块 01 —— 行业估值锚定与财报盈利质量（Step 1 基准校准 + Step 2 权重 25%）**
   - 详见 [subskills/L1_01_Industry_Valuation_And_Profitability.md](subskills/L1_01_Industry_Valuation_And_Profitability.md)
   - 将 A 股核心池归入 **8 大一级行业赛道**（差异化匹配 `PB-ROE`、`PEG`、`股息现金流`、`ROIC+营运周转` 估值标尺），提取最新定期报告核验年化 ROE、ROIC、毛利率、净利率、扣非净利润同比与单季扣非环比增速。
2. **L1 子模块 02 —— 资产负债表安全排雷与三年估值分位核验（Step 3 权重 20% + Step 4 权重 20%）**
   - 详见 [subskills/L1_02_Balance_Sheet_Safety_And_Valuation_Band.md](subskills/L1_02_Balance_Sheet_Safety_And_Valuation_Band.md)
   - 穿透核查非金融企业资产负债率、经营现金流净现比（`OCF / Net Profit`）、存货与应收周转天数，以及商业银行不良率、拨备覆盖率与净息差（`NIM`），自动生成 **绿旗亮点认证（Green Flags）** 与 **红旗排雷警示（Red Flags）**；同时核验 `PE-TTM`、`PB` 三年历史分位、`PB-ROE` 性价比、`PEG` 与股息率 `DY-TTM`。
3. **L1 子模块 03 —— 量价收益风险合成、十维排序与单股深度诊断档案（Step 5 权重 35%）**
   - 详见 [subskills/L1_03_Return_Risk_Ranking_And_Stock_Dossier.md](subskills/L1_03_Return_Risk_Ranking_And_Stock_Dossier.md)
   - 合成 `20D/60D/120D/1Y` 区间收益、年化波动率、下行波动率、1年/3年最大回撤、夏普比率、卡玛比率及 `MA20/MA60` 趋势信号，按 `0.25×盈利 + 0.20×安全 + 0.20×估值 + 0.35×收益风险` 输出综合选股分与四档评级（`核心首选 Top Tier` / `重点配置 Quality Pick` / `跟踪观察 Watchlist` / `审慎规避 Caution`）。

---

## 二、L2 跨平台 CLI 与独立算子调用规范

既可通过统一 CLI 子命令组 `target-analysis stock` 调用，也可直接运行本 Skill 内置 L2 算子：

```powershell
# 1. 查看 A 股个股五步选股全局摘要、五步权重说明与四档分层统计
python -m app.cli --json target-analysis stock overview

# 2. 查看 8 大一级行业估值框架、行业平均 ROE/PE/PB 与行业领头羊对比
python -m app.cli --json target-analysis stock industries

# 3. 多维筛选与排序（支持 composite | profitability | safety | valuation | return_risk | roe | deduct_yoy | return_60d | sharpe | max_drawdown）
python -m app.cli --json target-analysis stock rank --industry manufacturing_shipping --sort-by composite --top 15
python -m app.cli --json target-analysis stock rank --query "银行" --sort-by safety --top 10

# 4. 生成单只个股完整五步深度诊断档案（含 Step1..Step5 拆解、红绿旗排雷标签与 120 日走势摘要）
python -m app.cli --json target-analysis stock diagnose --symbol 600519.SH

# 5. 直接运行 L2 独立算子脚本（支持离线本地 SQLite 自动回退）
python CLI/skills/data_analysis/da-stock-target-analysis/operators/stock_target_ops.py --json rank --sort-by composite --top 10
```

---

## 三、数据处理 Skill 沙箱可执行契约（`#dataskillbtView`）

- **绑定文件**：[generated_analysis.py](generated_analysis.py)
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **统计算法**：严格无未来函数（`<= t`）计算个股 **五维质量-动量-低波-回撤护垫-量能确认复合诊断分**（`3.5×MAD` 抗尖峰滤波 + 考夫曼复利路径效率 + 风险调整动量与下行半波动比 + `MA20/MA60` 趋势支撑与高位长上影透支抑制），输出标准列 `["score", "upper_thresh", "lower_thresh", "detected"]`。
