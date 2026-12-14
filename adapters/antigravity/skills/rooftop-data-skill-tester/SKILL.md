---
name: rooftop-data-skill-tester
title: "数据分析 Skill 统计与因果测试器"
description: "RoofTop Lab 基础设施域 (infra) 异构测试 Skill：对任意数据分析方法 Skill (analyze_market_series) 执行统计显著性 p-value、事件校准 F1/ROC-AUC/混淆矩阵、AST 与零前视因果一致性 (max_prefix_diff == 0.0) 以及缺失值/极值脏数据注入鲁棒性测试。"
domain: infra
category: infra_skill
paradigm: heterogeneous_skill
---

# 数据分析 Skill 统计与因果测试器 (`rooftop-data-skill-tester`)

`rooftop-data-skill-tester` 是 RoofTop Lab 属于 **`infra`（基础设施域）** 的异构测试 Skill（`L0 -> L1 -> L2`）。
回测面板固定聚焦于 **「策略回测」** 与 **「因子回测」** 两大核心板块；针对 `data_analysis_skill`（量价诊断、统计变点、阻力突破、尾部风险传染等 `analyze_market_series` 函数型 Skill）的自动化核验统一通过本 Infra Skill 按需向 Agent 与开发者提供，无需占用固定页面标签。

## 1. 四维自动化验收门控（L0 路由总览）

对任意官方或用户自建 `data_analysis_skill`（标准签名 `def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame`），依次执行以下四项硬性门控（数学定义详见 `references/statistical_validation_protocol.md`）：

1. **AST 安全与零前视因果检验 (`Causality & AST Gate`)**
   - 静态 AST 白名单校验（仅允许 `math` / `numpy` / `pandas`，拦截文件、网络、动态反射与 `.shift(-k)` / `.bfill()` / `center=True`）。
   - 前缀截断一致性核验：比较截断序列 `[0..t]` 与全量序列 `[0..T]` 在时刻 `t` 的输出差异，强制要求 `max_prefix_diff == 0.0`（容差 `<= 1e-9`）。
2. **统计显著性检验 (`Statistical Significance Gate`)**
   - 基于事后客观 `T + H` 窗口真值计算信号触发组与基线组的条件收益/变幅差异、双侧 Student/Welch `t-stat`、`p-value` 与 `-log10(p)`，默认显著性阈值 `--alpha 0.05`。
3. **事件校准与分类混淆矩阵 (`Event Calibration Gate`)**
   - 输出 `2×2` 混淆矩阵（`TP / FP / FN / TN`）、精确率（Precision）、召回率（Recall）、`F1-Score`、`ROC-AUC` 与概率校准 `Brier Score`。
4. **脏数据与扰动鲁棒性压测 (`Dirty-Data Robustness Gate`)**
   - 按 `--dirty-noise-pct`（默认 `5.0%`）注入随机 `NaN` 缺失 K 线、`±5σ` 极端价格尖峰与高斯微幅抖动，验证算子无异常崩溃、无 `NaN/Inf` 泄漏且信号相关性稳健保持。

## 2. L2 CLI 确定性算子调用指南

优先调用本 Skill 内置的 `operators/data_skill_tester_cli.py`（自动优先连接本地运行态 `:18765` Sidecar，离线时无缝回退至本地 `app.skill_backtest.run_data_analysis_skill_backtest` / 数据后端沙箱引擎）：

### 2.1 列出全部可测试的数据分析 Skill
```powershell
python skills/infra/rooftop-data-skill-tester-infra/operators/data_skill_tester_cli.py --list
```

### 2.2 对指定 `data_analysis_skill` 与标的池执行四维统计与因果压测
```powershell
python skills/infra/rooftop-data-skill-tester-infra/operators/data_skill_tester_cli.py `
  --skill-id da-ma60-pinbar-vs-breakdown `
  --symbols 600519,517520,688981 `
  --start-date 2025-01-02 `
  --end-date 2026-12-11 `
  --window 20 `
  --horizon 10 `
  --dirty-noise-pct 5.0 `
  --alpha 0.05 `
  --json
```

## 3. 异构 Skill 可视化契约联动（`rooftop-skill-visualizer`）

每当查看、检查、创建或修改本 Skill 或任何包含多文件拓扑的异构 `data_analysis_skill` 时，**必须**同步调用 `rooftop_quant_lab(action="skill_inspect", skill_id="...")`（或 `rooftop-skill-visualizer` 的 `render_structure.py`）：
- 若 `is_heterogeneous === true`，在回复中单独成段内嵌生成的纯 SVG DAG 结构图（`![<name> 异构 Skill 结构图](<svg_path>)`），并附简明 `L0 -> L1 -> L2` 分层职责摘要。
- 若为单文件 `SKILL.md`（`is_heterogeneous === false`），不输出结构图。
