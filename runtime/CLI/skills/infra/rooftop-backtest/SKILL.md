---
name: rooftop-backtest
title: "策略回测执行"
description: "基于本机行情配置、预检、执行策略回测并读取样本外与风控结果。"
domain: infra
---

# 策略回测执行

```powershell
.\rooftop.ps1 --json backtest methods
.\rooftop.ps1 --json backtest init --method ma_trend_20_60 --symbols 510300 --start 2025-01-02 --end 2026-06-30 --output data_lake/user_configs/run.json
.\rooftop.ps1 --json backtest check data_lake/user_configs/run.json
.\rooftop.ps1 --json backtest run data_lake/user_configs/run.json --wait
.\rooftop.ps1 --json backtest show bt-任务ID
```

## 边界
- 内置方法：`ma_trend_20_60`、`mean_reversion_z20`、`breakout_20`、`factor_mix`、`custom_formula`、`akquant_ma_5_20`；场外基金仅日净值，禁用分钟/量额因子。
- `check` 失败只报缺口，不擅自下载；超时查原 `bt-...` ID，重发复用同一 `--request-key`；严禁事后挑参冒充盲测，不涉实盘。
