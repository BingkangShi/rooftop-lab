# RoofTop Lab 插件化并行内核 (`plugins/`)

RoofTop Lab 将核心视图与设置后端拆分为 **8 个独立、生命周期受控、资源隔离的插件目录**（4 个 `"main"` 主界面插件 + 4 个 `"plugin_settings"` 设置与基础设施插件）。

## 1. 插件目录与协议规范

注册表位于 `plugins/plugin-registry.json`，每个插件目录 `plugins/<plugin_id>/` 包含：
- `plugin.json`：声明式插件清单（`id`、`name`、`sidebar_view`、`sidebar_section`、`sidebar_order`、`thread_workers`、`process_offload`、`sub_units`、`owned_routes`）。
- `__init__.py`：插件包标识。
- `plugin.py`：暴露 `register(ctx: PluginContext) -> None`，向内核注册 GET/POST 路由、`on_setup` / `on_start` / `on_stop` 生命周期钩子与专属守护线程。

## 2. 8 大插件一览

| 顺序 | 分区 | 插件目录 | 视图 (`data-view`) | 名称 | 多进程卸载 |
| --- | --- | --- | --- | --- | --- |
| 10 | `main` | `plugins/overview/` | `overview` | 总览 | 是 |
| 20 | `main` | `plugins/backtest/` | `strategy` | 回测 | 是 |
| 30 | `main` | `plugins/event-forecast/` | `graphs` | 事件预测 | 否 |
| 40 | `main` | `plugins/finance-library/` | `reports` | 财经资料库 | 否 |
| 50 | `plugin_settings` | `plugins/factor-strategy-market/` | `strategyrefs` | 因子&策略市场 | 否 |
| 60 | `plugin_settings` | `plugins/skills-hub/` | `skills` | Skills | 否 |
| 70 | `plugin_settings` | `plugins/management/` | `management` | 管理 | 是 |
| 80 | `plugin_settings` | `plugins/settings/` | `settings` | 设置 | 否 |

## 3. 统一 Agent 工具与内核自省 API

- `POST /api/tools/quant-lab`：工具 1（因子、策略挖掘、Skill 管理与回测）
- `POST /api/tools/event-forecast`：工具 2（事件因果图谱、多角色推演与历史案例）
- `POST /api/tools/finance-library`：工具 3（财经资料库检索、阅读与创作者证据）
- `GET /POST /api/skills/visualize`、`GET /api/skills/graph.svg`：异构 Skill 纯 SVG 1.1 拓扑图生成器
- `GET /api/tutorial`：交互式异构分章教程服务
- `GET /api/plugins`、`GET /api/plugins/<plugin_id>`：内核运行状态与遥测自省
