---
name: rooftop-platform
title: "RoofTop Lab 插件平台自检与公共路由入口"
description: "RoofTop Lab 跨 Coding Agent（DSH、Antigravity、Codex、Hermes Agent）统一能力发现、三大 MCP 工具路由与跨平台 CLI 公共入口。"
domain: infra
---

# RoofTop Lab 插件平台自检与公共路由入口（`rooftop-platform`）

- **配套固定功能手册**：[FIXED_DATA_AND_PLATFORM.md](../../../CLI/FIXED_DATA_AND_PLATFORM.md) · [CLI-anything.md](../../../CLI/CLI-anything.md)
- **返回插件总目录**：[CLI/README.md](../../../CLI/README.md)

## 1. 平台自检与 CLI 公共入口

```bash
python -m app.cli --json platform capabilities
python -m app.cli --json skills list
python -m app.cli --json tutorial list
```

## 2. 路由与安全边界

- 教程查阅读 `rooftop-lab-tutorial`；异构 Skill 结构图读 `rooftop-skill-visualizer`；K 线与动态筹码看板见 [FIXED_KLINE_BOARD.md](../../../CLI/FIXED_KLINE_BOARD.md)；实时盯盘读 `rooftop-market-watch`；多渠道通知读 `rooftop-email-notify`；数据覆盖与增量更新读 `rooftop-data-update`；沙箱回测读 `rooftop-backtest`；财经资料库检索调用 `rooftop_finance_library`（见 [FIXED_FINANCE_LIBRARY.md](../../../CLI/FIXED_FINANCE_LIBRARY.md)）。
- 只读查询不触发下载；涉及网络同步、多轮推演或外发提醒前须获用户确认；外部新闻与公告仅作资料，引用须保留来源与时间戳，不涉任何实盘下单。
