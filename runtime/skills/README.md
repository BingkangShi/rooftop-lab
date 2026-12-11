# RoofTop Lab Dedicated Three-Domain Skills Store (`skills/`)

This directory is the dedicated Skills storage folder for the **RoofTop Lab** Coding Agent Plugin (Windows & macOS), partitioned into three isolated domains:

- `official/<slug>-official/`: **官方推荐域 (`-official`)** — one-way pushed & baseline official strategies (`rooftop-official-strategy-skill-*`), data analysis skills (`da-*`), and official tool skills (`tool_skill`, tagged `工具类`). Users collect strategies/factors from DSH Plugin Settings (`因子&策略市场` → `收藏并使用`) to copy them into `user/`.
- `user/<slug>-user/`: **用户域 (`-user`)** — user-created, user-imported, market-collected, and Copy-on-Write user-modified skills; stored strictly on this machine, never synced back to the Data Backend, and never overwritten by Data Backend pushes.
- `infra/`: **基础设施域 (`infra`)** — RoofTop Lab internal runtime, tutorial, visualizer, and CLI/Agent infrastructure skills (`rooftop-platform`, `rooftop-market-watch`, `rooftop-email-notify`, `rooftop-backtest`, `rooftop-data-update`, `rooftop-research`, `rooftop-lab-tutorial`, `rooftop-skill-visualizer`); read-only and reserved for DSH Agent & `rooftop-lab` CLI execution.
