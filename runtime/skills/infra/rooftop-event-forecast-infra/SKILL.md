---
name: rooftop-event-forecast
title: "RoofTop Lab 因果事件预测与多角色情景博弈"
description: "查询与构建 RoofTop Lab 宏观及产业链有向因果事件图谱（DAG），执行 11 角色多轮情景博弈推演（preview 免费预检 → run 确认执行），并对固定信息截止日（cutoff）历史案例进行后验校准评测。"
domain: infra
---

# RoofTop Lab 因果事件预测与多角色情景博弈（`rooftop-event-forecast`）

- **配套固定功能手册**：[FIXED_EVENT_FORECAST.md](../../../CLI/FIXED_EVENT_FORECAST.md)
- **返回插件总目录**：[CLI/README.md](../../../CLI/README.md)

## 1. 跨平台 CLI 流程

```bash
# 1. 查询现有因果事件图谱列表与指定图谱节点/有向边详情
python -m app.cli --json event-forecast graphs_list
python -m app.cli --json event-forecast graph_detail --graph-id <graph_id>

# 2. 多角色情景博弈：先免费预检角色与轮次，再执行推演并查看情景概率与时间-价格曲线
python -m app.cli --json event-forecast simulation_preview --graph-id <graph_id>
python -m app.cli --json event-forecast simulation_run --graph-id <graph_id> --rounds 3
python -m app.cli --json event-forecast simulation_show --simulation-id <simulation_id>

# 3. 严格信息截止日（cutoff）历史案例回放与后验校准评分
python -m app.cli --json event-forecast cases_list
python -m app.cli --json event-forecast case_show --case-id ai_2026
python -m app.cli --json event-forecast case_evaluate --case-id ai_2026
```

## 2. 边界

- 构建新图谱（`graph_build`）或启动多轮角色博弈（`simulation_run`）前，应优先调用 `graphs_list` 与 `simulation_preview` 核对已有图谱与预检开销。
- 历史案例评测严格遵守 `cutoff` 信息截止日门控，禁止引入截止日之后的后验价格或新闻作为输入证据。
