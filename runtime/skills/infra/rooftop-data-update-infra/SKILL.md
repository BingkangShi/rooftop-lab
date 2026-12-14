---
name: rooftop-data-update
title: "RoofTop Lab 行情覆盖率审计与增量更新"
description: "只读检查本地 SQLite 研究池日线与分钟线覆盖率缺口，并在用户确认后按区域与范围执行增量同步或定点补缺。"
domain: infra
---

# RoofTop Lab 行情覆盖率审计与增量更新（`rooftop-data-update`）

- **配套固定功能手册**：[FIXED_DATA_AND_PLATFORM.md](../../../CLI/FIXED_DATA_AND_PLATFORM.md)
- **返回插件总目录**：[CLI/README.md](../../../CLI/README.md)

## 1. 跨平台 CLI 流程

```bash
python -m app.cli --json data status
python -m app.cli --json data coverage
python -m app.cli --json data update --scope watchlist --region domestic --yes --wait
python -m app.cli --json data repair --region domestic --symbols 510300,600036 --yes --wait
python -m app.cli --json data job <任务ID>
python -m app.cli --json data cancel <任务ID> --yes
```

## 2. 边界

- 仅查询时严禁触发下载或开启联网；经用户确认后再运行 `update`（`--scope watchlist|pool|history`，`--region domestic|overseas|all`）或 `repair`；`--wait` 超时仅查 `data job <ID>`，不重复提交。
