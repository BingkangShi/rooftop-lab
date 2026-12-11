---
name: rooftop-data-update
title: "数据检查与增量更新"
description: "检查本地行情覆盖状态、执行自选/研究池增量更新与缺口补齐。"
domain: infra
---

# 数据检查与增量更新

## CLI 流程
```powershell
.\rooftop.ps1 --json data status
.\rooftop.ps1 --json data coverage
.\rooftop.ps1 --json data update --scope watchlist --region domestic --yes
.\rooftop.ps1 --json data repair --region domestic --symbols SHSE.510300 --yes
.\rooftop.ps1 --json data job 任务ID
.\rooftop.ps1 --json data cancel 任务ID --yes
```

## 边界
- 仅查询时严禁触发下载或开启联网；确认代理与流量后再运行 `update`（`--scope watchlist|pool|history`，`--region domestic|overseas`）或 `repair`。
- 联网关闭时先告知用户，获准后方可执行 `data settings --network on --yes`；`--wait` 超时仅查 `data job ID`，不重复提交。
