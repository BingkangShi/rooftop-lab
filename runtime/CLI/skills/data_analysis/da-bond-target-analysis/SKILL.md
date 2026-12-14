---
name: da-bond-target-analysis
title: "债基与固收利率期限结构及底层穿透数据分析 Skill"
description: "对中债 1Y/10Y/30Y 收益率期限结构、期限利差与中美利差宏观锚进行实时诊断，并对债基与固收标的执行收益回撤排名与底层重仓券种、杠杆率、二级资本债/永续债及次级贷穿透核查。"
skill_category: data_analysis_skill
paradigm: heterogeneous_skill
tags: ["资产配置"]
creator: "RoofTop Lab 官方投研"
version: 1.0.0
architecture: "L0 固收穿透总控路由 -> L1 国债期限结构与久期策略 / 债基风险收益综合排名 / 底层重仓与永续次级债信用穿透 -> L2 固收穿透算子与净值尾部冲击诊断"
ground_truth_mode: left_tail
---

# 债基与固收利率期限结构及底层穿透数据分析 Skill (`da-bond-target-analysis`)

本异构数据分析 Skill 将原 **投资标的分析 · 债基与固收底层穿透工作台** 完整转化为 **L0 → L1 → L2** 三层可执行组件包，解决固收与底仓资产配置中最关键的三大痛点：**宏观利率曲线现在适合拉长还是缩短久期？哪些债基在控回撤前提下收益最高？表观稳健的高收益债基底层是否暗藏银行永续债/二级资本债、可转债权益敞口或次级贷/ABS次级档信用风险？**

组件编排清单见 [manifest.json](manifest.json)，沙箱时序验证算子见 [generated_analysis.py](generated_analysis.py)。

---

## 一、L0 总控路由与三步固收穿透诊断体系

1. **L1 子模块 01 —— 主权国债收益率期限结构与久期策略锚定**
   - 详见 [subskills/L1_01_Sovereign_Yield_Curve_And_Duration_Regime.md](subskills/L1_01_Sovereign_Yield_Curve_And_Duration_Regime.md)
   - 追踪中国 `1Y / 10Y / 30Y` 国债收益率（`CNGB.1Y`、`CNGB.10Y`、`CNGB.30Y`）及 60 日前收益率曲线平移/陡峭化形态，计算 `10Y-1Y` 期限利差、`30Y-10Y` 超长端利差与 `US-CN 10Y` 中美利差（`bps`），自动输出利率环境定性（`regime_label`）与推荐组合久期区间（`recommended_duration`）。
2. **L1 子模块 02 —— 债基与固收标的四维风险收益综合排名**
   - 详见 [subskills/L1_02_Bond_Target_Risk_Return_Ranking.md](subskills/L1_02_Bond_Target_Risk_Return_Ranking.md)
   - 基于收益表现（30%）、回撤控制（25%）、底层信用穿透洁净度（30%）、杠杆与规模流动性（15%）合成 `composite_score`，横向对比纯利率债基、国债 ETF、高等级信用纯债与二级债基的年化收益、近 1 年/3 年最大回撤、夏普比率、卡玛比率、久期估计（`estimated_duration_years`）与利率敏感度 `Beta`。
3. **L1 子模块 03 —— 底层资产结构与永续/二级资本债/次级贷信用穿透核查器**
   - 详见 [subskills/L1_03_Underlying_Asset_And_Credit_Penetration.md](subskills/L1_03_Underlying_Asset_And_Credit_Penetration.md)
   - 逐只穿透核查债券占净值比（杠杆率 `bond_pct`）、股票与转债含权敞口、前五大/十大重仓券逐笔清偿顺位，显式标记是否持有 **银行二级资本债 / 永续债（次级条款估值波动风险）** 以及 **次级贷 / 不良 ABS 次级档（信用违约风险）**，支持 `--pure-rate-only` 一键筛选零次级条款、零含权的纯利率/高等级存单安全垫标的。

---

## 二、L2 跨平台 CLI 与独立算子调用规范

既可通过统一 CLI 子命令组 `target-analysis bond` 调用，也可直接运行本 Skill 内置 L2 算子：

```powershell
# 1. 查看固收市场总览：利率体制结论、推荐久期、纯利率标的数量与榜首标的
python -m app.cli --json target-analysis bond overview

# 2. 查看中债 1Y/10Y/30Y 期限结构、60日前曲线对比与中美 10Y 利差明细
python -m app.cli --json target-analysis bond rates

# 3. 债基与固收标的排名（支持 --pure-rate-only 仅保留零次级永续/零含权纯利率安全底仓）
python -m app.cli --json target-analysis bond rank
python -m app.cli --json target-analysis bond rank --pure-rate-only

# 4. 单只债基/国债 ETF 底层重仓券种与次级债/次级贷逐笔穿透核查
python -m app.cli --json target-analysis bond penetrate --symbol FUND.013138
python -m app.cli --json target-analysis bond penetrate --symbol 003547

# 5. 直接运行 L2 独立算子脚本（支持离线本地 SQLite 国债收益率与债券 ETF 自动回退）
python CLI/skills/data_analysis/da-bond-target-analysis/operators/bond_target_ops.py --json penetrate --symbol 511260
```

---

## 三、数据处理 Skill 沙箱可执行契约（`#dataskillbtView`）

- **绑定文件**：[generated_analysis.py](generated_analysis.py)
- **入口函数**：`analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`
- **统计算法**：严格无未来函数（`<= t`）计算固收净值/债券价格序列的 **票息骑乘收益回撤失衡度 × 利率冲击下行半方差跃迁 × 信用/杠杆负偏尾部偏离诊断分**，对应事后 `T+H` 左尾净值回撤风险真值（`ground_truth_mode: left_tail`），输出标准列 `["score", "upper_thresh", "lower_thresh", "detected"]`。
