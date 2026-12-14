---
name: rooftop-market-watch
title: "RoofTop Lab 交易时段实时盯盘与持仓纪律监控"
description: "获取 2 秒级实时行情、中美国债收益率利差、运行中盯盘策略总市值与持仓成本/止损/止盈纪律线异动快照。"
domain: infra
---

# RoofTop Lab 交易时段实时盯盘与持仓纪律监控（`rooftop-market-watch`）

- **配套固定功能手册**：[FIXED_WATCH_AND_NOTIFY.md](../../../CLI/FIXED_WATCH_AND_NOTIFY.md)
- **返回插件总目录**：[CLI/README.md](../../../CLI/README.md)

## 1. 工具与跨平台 CLI

```bash
python -m app.cli --json watch snapshot --symbols 510300,518880,600036 --category etf --rankings --threshold 1.5
python -m app.cli --json quant watch_list
python -m app.cli --json quant portfolio_list
python -m app.cli --json watch alerts --send --yes
```

## 2. 边界

- 仅按真实行情与本机持仓核验成本、硬止损、移动止损与目标止盈纪律线并注明报价时间戳；严禁伪造价格或执行任何实盘自动下单。
