---
name: rooftop-email-notify
title: "RoofTop Lab 盯盘多渠道通知与双向确认投递"
description: "检查官方微信/官方邮箱/本地加密 SMTP/飞书通知通道状态，遵循交易时段门控、30 分钟未确认重发、收盘过期与双向回复确认闭环投递盯盘提醒。"
domain: infra
---

# RoofTop Lab 盯盘多渠道通知与双向确认投递（`rooftop-email-notify`）

- **配套固定功能手册**：[FIXED_WATCH_AND_NOTIFY.md](../../../CLI/FIXED_WATCH_AND_NOTIFY.md)
- **返回插件总目录**：[CLI/README.md](../../../CLI/README.md)

## 1. 跨平台 CLI

```bash
python -m app.cli --json mail status
python -m app.cli --json watch alerts --send --yes
python -m app.cli --json mail digest --symbols 510300,518880,600036 --yes
python -m app.cli --json mail send --subject "[RoofTop Lab] 盘中纪律提醒" --body "510300 触及预设复核阈值。" --yes
python -m app.cli --json mail flush --yes
```

## 2. 边界

- 仅在标的开盘交易时段外发调仓提醒；满 30 分钟未确认重发，收盘自动流转为 `EXPIRED`；收到回复 `收到`/`确认调仓` 后才更新盯盘仓位，回复 `不接受调仓内容` 则保持原仓位。
- 禁读本机加密授权码；`delivery.status == "DISABLED"` 时如实告知仅入本地 `alert_outbox`，严禁谎称已送达。
