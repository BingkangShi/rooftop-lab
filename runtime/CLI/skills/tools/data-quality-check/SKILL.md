---
name: data-quality-check
title: "数据质量检查"
description: "核验本机 SQLite PIT 日线/净值时序完整性、披露日防未来函数与异常极值缺口。"
category: tool_skill
domain: official
tags: ["数据质检"]
---

# 数据质量检查

建模与回测前对本机 SQLite 日线（OHLCV）与场外基金净值（NAV）做四项核验：
1. **PIT 防未来函数**：财报与分红须满足 `notice_date <= t_0`，禁混未披露数据。
2. **日历与停牌**：比对应有交易日，定位连续停牌、断档与首尾截断。
3. **复权与口径**：排查零成交、负价、除权跳空及场外净值误用分钟/量额因子。
4. **极值检验**：统计 `NaN` 占比与超 `±5σ` 异常点，超限先报缺口而不强行插值。
