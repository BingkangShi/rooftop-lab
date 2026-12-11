---
name: rooftop-email-notify
title: "邮件通知与盯盘简报"
description: "SMTP检查、异动提醒与盯盘简报发送，协同 dsh-superagent-router 与 dsh-superagent-worker。"
domain: infra
---

# 邮件通知与盯盘简报

供 `dsh-superagent-router`（告警判定）与 `dsh-superagent-worker`（证据组装、投递与核验 `delivery.status`）调用。

## 工具与 CLI
- `email_notify(action="status")`
- `email_notify(action="send", subject="[RoofTop Lab] 提醒", body="510300 波动超阈值。", send_now=true)`
- `email_notify(action="market_digest", symbols=["510300","600036"], send_now=true)`

```powershell
python -m app.cli --json mail status
python -m app.cli --json mail send --subject "[RoofTop Lab] 提醒" --body "触及纪律线。" --yes
python -m app.cli --json mail digest --symbols 510300,600036 --yes
python -m app.cli --json mail flush --yes
```

## 边界
禁读 DPAPI 加密授权码；`delivery.status=="DISABLED"` 时如实告知仅入本地 `alert_outbox`，严禁谎称已送达。
