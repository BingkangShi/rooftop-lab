---
name: rooftop-backtest
title: "RoofTop Lab 因子、策略与数据处理回测执行"
description: "基于 RoofTop Lab 插件沙箱执行因子横截面回测、策略原价分红账本回测与数据处理 Skill 统计/脏数据压测，并读取样本外与风控指标。"
domain: infra
---

# RoofTop Lab 因子、策略与数据处理回测执行（`rooftop-backtest`）

- **配套固定功能手册**：[FIXED_BACKTEST_SANDBOX.md](../../../CLI/FIXED_BACKTEST_SANDBOX.md)
- **返回插件总目录**：[CLI/README.md](../../../CLI/README.md)

## 1. 统一 MCP 工具（`rooftop_quant_lab`）与跨平台 CLI

```bash
python -m app.cli --json quant catalog_list
python -m app.cli --json quant catalog_collect --item-id rooftop-official-strategy-skill-1-original
python -m app.cli --json quant backtest_methods
python -m app.cli --json backtest init --method ma_trend_20_60 --symbols 510300,518880 --start 2025-01-02 --end 2026-06-30 --cash 10000 --output data_lake/user_configs/run.json
python -m app.cli --json backtest check data_lake/user_configs/run.json
python -m app.cli --json backtest run data_lake/user_configs/run.json --wait
python -m app.cli --json backtest show bt-<32位任务标识>
```

## 2. 内置方法与纪律红线

- **内置标准策略方法**：`ma_trend_20_60`、`mean_reversion_z20`、`breakout_20`、`factor_mix`、`custom_formula`、`akquant_ma_5_20`；场外基金仅日净值，禁用分钟周期与量额因子。
- `check` 失败只报缺口，不擅自下载；超时查原 `bt-...` ID，重发复用同一 `--request-key`；汇报收益必附最大回撤、夏普、成本与样本外表现，不涉任何实盘下单。
