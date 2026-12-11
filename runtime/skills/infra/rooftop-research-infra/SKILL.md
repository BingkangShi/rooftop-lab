---
name: rooftop-research
title: "新闻检索与事件推演"
description: "查询本机财经证据、信源延迟、模型路由状态并执行事件图推演与历史案例回放。"
domain: infra
---

# 新闻检索与事件推演

## CLI 流程
```powershell
.\rooftop.ps1 --json research context --query "芯片"
.\rooftop.ps1 --json sources list
.\rooftop.ps1 --json models status
.\rooftop.ps1 --json events graphs
.\rooftop.ps1 --json events preview data_lake/user_configs/event.json
.\rooftop.ps1 --json events run data_lake/user_configs/event.json --yes
.\rooftop.ps1 --json cases summary ai_2026
```

## 边界
- 先读本地资料与 `events preview`，经用户确认费用后再执行计费 `events run` 或 `sources latency --run --region domestic --yes`；超时用 `events show ID` 查询，不重复提交。
- 历史回放仅用截止日前资料，事后行情仅作评分，严禁冒充事前预测或私改模型/并发配置。
