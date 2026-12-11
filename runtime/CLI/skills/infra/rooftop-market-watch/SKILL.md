---
name: rooftop-market-watch
title: "实时盯盘与纪律监控"
description: "2秒行情、国债利差、持仓纪律线与标的排名，协同 dsh-superagent-router 与 dsh-superagent-worker。"
domain: infra
---

# 实时盯盘与纪律监控

供 `dsh-superagent-router`（调度与邮件联动）与 `dsh-superagent-worker`（行情、利差、纪律线与排名扫描）调用。

## 工具与 CLI
- `market_watch(include_yields=true, include_portfolio=true, threshold_pct=2.0)`
- `market_watch(symbols=["510300","600036"], category="etf", include_rankings=true, threshold_pct=1.5)`
- `platform_cli(query='["watch","snapshot","--threshold","2.0"]')`

```powershell
python -m app.cli --json watch snapshot --symbols 510300,600036 --category etf --rankings --threshold 1.5
python -m app.cli --json watch alerts --send --yes
```

## 边界
仅按真实行情与持仓核验成本/止损/止盈纪律线；严禁伪造价格或自动下单。
