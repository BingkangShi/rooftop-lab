# 插件固定功能手册 6：研究池行情同步、用户信息与插件平台自检（Data & Platform）

- **返回总目录**：[RoofTop Lab 插件总目录手册 (CLI/README.md)](./README.md)
- **配套 `infra` 域 Skills**：
  - [`rooftop-platform-infra`](../skills/infra/rooftop-platform-infra/SKILL.md)（跨宿主 Agent 平台能力自检与公共路由）
  - [`rooftop-data-update-infra`](../skills/infra/rooftop-data-update-infra/SKILL.md)（行情覆盖率检查、研究池增量更新与缺口补齐）
- **关联服务状态手册**：[本地插件 CLI 与云端数据服务状态手册 (DATA_BACKEND_SERVICES.md)](./DATA_BACKEND_SERVICES.md)
- **对应可视化面板**：`rooftop_open_panel(panel="plugin-settings")`（**插件设置**）

---

## 1. 插件平台自检与跨宿主能力发现（`platform` / `tutorial` / `skill-graph`）

RoofTop Lab 为 **DSH**、**Antigravity**、**Codex** 与 **Hermes Agent** 提供统一的机器可读能力清单与离线直调诊断接口：

```powershell
# 1. 输出当前插件版本、统一工具入口、可用 Skill 目录与运行时环境摘要
python -m app.cli --json platform capabilities

# 2. 检索交互式分章教程（离线与在线 Sidecar 均毫秒级可用）
python -m app.cli --json tutorial list
python -m app.cli --json tutorial show 01
python -m app.cli --json tutorial search --query "收藏并使用"

# 3. 检查任意已注册或本地路径 Skill 的拓扑结构（异构 Skill 自动渲染纯 SVG 1.1 DAG 图）
python -m app.cli --json skill-graph inspect rooftop-lab-tutorial
```

### Sidecar 地址自动探测优先级
`app.cli` 连接本地 HTTP Sidecar 时按以下顺序解析目标回环地址（仅接受 `127.0.0.1`、`localhost`、`::1`，并强制 `ProxyHandler({})` 绕过一切系统 HTTP 代理）：
1. 命令行显式传入 `--url http://127.0.0.1:<port>`；
2. 环境变量 `ROOFTOP_LAB_URL`；
3. 环境变量 `ROOFTOP_LAB_PORT`（构造 `http://127.0.0.1:<ROOFTOP_LAB_PORT>` 优先探测）；
4. 自动探测默认候选端口：`http://127.0.0.1:18765` → `http://127.0.0.1:8765`；
5. 若 Sidecar 未启动，`tutorial`、`skill-graph`、`skills`、`platform`、`watch`、`mail` 及本地 SQLite 查询类 `quant` / `event-forecast` / `finance-library` 子命令自动无缝回退至**纯 Python 本地直调模式**。

---

## 2. 研究池行情状态、覆盖率审计与增量缺口修复（`data`）

插件本地通过 `data_lake/db/market_intelligence.db` 缓存研究池与自选池的日线（近 3 年）、分钟线（`1m`/`5m`/`15m`/`30m`/`60m`，近 180 自然日）、场外基金日净值及主权国债收益率序列：

### 2.1 只读健康检查与交易日历缺口审计（零网络消耗）

```powershell
# 1. 查看本地服务运行状态、研究池标的总数（按股票/ETF/基金/指数/债券分类）、联网开关与活跃同步任务
python -m app.cli --json data status

# 2. 审计全部研究池标的的日线缺失交易日与分钟线周期完整度（上市前与法定休市日不计为缺口）
python -m app.cli data coverage
python -m app.cli --json data coverage
```

### 2.2 经用户确认后的增量更新与定点补缺（需 `--yes`）

```powershell
# 1. 按范围（watchlist 自选池 | pool 全部研究池 | history 全历史窗口）与区域（domestic 境内 | overseas 境外 | all）增量同步
python -m app.cli --json data update --scope watchlist --region domestic --yes --wait
python -m app.cli --json data update --scope pool --region overseas --yes --wait

# 2. 针对特定缺口标的执行定点日历补缺（省略 --symbols 则修补整个研究池已检出缺口）
python -m app.cli --json data repair --region domestic --symbols 510300,600036 --yes --wait

# 3. 查询或取消后台同步任务，或调整联网开关与并发进程数（1..64）
python -m app.cli --json data job <任务ID>
python -m app.cli --json data cancel <任务ID> --yes
python -m app.cli --json data settings --network on --workers 16 --yes
```

---

## 3. 用户信息与会员生命周期

RoofTop Lab 在顶栏与 **`⚙️ 插件设置 → 用户信息`** 中提供精简透明的账户与会员管理：

1. **顶部状态与用户信息展示**：
   - 顶栏常驻展示 **`RoofTop MCP服务器：连接正常`** 状态指示、可点击的 **`用户名`** 标签（直达 `插件设置 → 用户信息`，仅展示 `用户名`、`注册时间`、`会员管理`）与可点击的 **`会员等级`** 标签（直达 `用户信息 → 会员管理`）。
2. **会员等级与权益说明**：
   - `TRIAL`（**新用户 2 周免费体验**）：首次注册享 14 天全功能免费体验期；
   - `MEMBER`（**正式会员 · `¥20/月`**）：畅享 RoofTop 云端行情与投研数据服务、官方每日 `newest` 策略更新、回测验证、财经资料库及双向盯盘通知服务；
   - `PERMANENT`（**核心终端永久豁免**）：长期有效；
   - `UNPAID`（**待开通/续费会员**）：体验期结束后可在 **`插件设置 → 用户信息 → 会员管理`** 中开通或续费正式会员（本地已保存的 `skills/user/*-user/` 自定义 Skill 与手工持仓数据始终安全保留在本机）。

---

## 4. Agent 执行边界

- **只读优先**：用户仅询问“行情最新到哪天”或“某标的有没有缺口”时，只能运行 `data status` 或 `data coverage`，严禁擅自附带 `--yes` 发起下载或开启 `--network on`。
- **防重复提交**：`data update --wait` 若超过 `--timeout`（默认 600 秒）返回退出码 `3`，后台任务仍在继续运行，应通过 `data job <ID>` 跟进进度。
