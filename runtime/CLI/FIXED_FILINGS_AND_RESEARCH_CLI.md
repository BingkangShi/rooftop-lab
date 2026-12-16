# 插件固定功能手册 7：全球财报与机构投研统一 CLI 规范 v1.0（Filings & Institutional Research）

- **返回总目录**：[RoofTop Lab 插件总目录手册 (CLI/README.md)](./README.md)
- **关联资料库手册**：[财经资料库与结构化证据检索 (FIXED_FINANCE_LIBRARY.md)](./FIXED_FINANCE_LIBRARY.md)
- **配套 MCP 工具**：`rooftop_finance_library`（支持全部 11 项财报/研报/序列/共识/配额动作，与本 CLI 共享同一账号与设备配额池）

---

## 1. 统一入口与输出格式

以下调用入口完全等价，均支持 `--format json`（默认）与 `--format md`（含元数据溯源块与底部配额余量提示 `剩余今日配额: X/Y`）：

```bash
# 1. 全局 Node CLI（透传至统一 Python 引擎，完整保留退出码）
rooftop-lab <group> <subcommand> [options]

# 2. 本地 Shell / PowerShell / CMD 包装器
./CLI/rooftop-lab <group> <subcommand> [options]
.\CLI\rooftop-lab.ps1 <group> <subcommand> [options]

# 3. Python 模块直调
python -m app.filings_research_cli <group> <subcommand> [options]
```

---

## 2. 跨市场规范化标的代码规则（Canonical Symbol）

所有 `filing` 命令均要求**单标的输入**（严禁逗号/分号/空格拼接多标的，违规直接返回退出码 `2`），并在客户端自动归一化为标准 `<MARKET>.<CODE>` 格式：

| 市场 | 允许输入示例 | 规范化输出 |
| :--- | :--- | :--- |
| **沪市 A 股** | `600519`, `600519.SH`, `SH.600519`, `SHSE.600519` | `SHSE.600519` |
| **深市 A 股** | `000001`, `000001.SZ`, `SZ.000001`, `SZSE.000001` | `SZSE.000001` |
| **北交所** | `430047`, `830799`, `430047.BJ`, `BJSE.430047` | `BJSE.430047` / `BJSE.830799` |
| **港股** | `00700`, `0700.HK`, `700.HK`, `HK.00700` | `HK.00700`（自动补齐 5 位） |
| **台股** | `2330.TW`, `TW.2330` | `TW.2330` |
| **韩股** | `000660.KR`, `000660.KS`, `KR.000660` | `KR.000660`（自动补齐 6 位） |
| **日股** | `8035.JP`, `8035.T`, `JP.8035` | `JP.8035` |
| **美股** | `MU`, `US.MU`, `NVDA`, `BRK.B` | `US.MU` / `US.NVDA` / `US.BRK.B` |

---

## 3. 五大正交命令组（v1.0 Specification）

### 3.1 `filing` — 跨市场上市公司财报
```bash
# 1. 单标的财报目录（分页上限 page <= 3）
rooftop-lab filing list --symbol 600519 --period-type all --from 2022Q1 --to 2026Q4 --limit 10 --page 1 --format json

# 2. 单标的指定报告期财报摘要（显式区分日历季 calendar 与财年季 fiscal）
rooftop-lab filing summary --symbol MU --period 2026Q2 --basis calendar --format md

# 3. 单标的多期财务指标序列（单次最多 8 个指标）
rooftop-lab filing metrics --symbol 000660.KR --metrics revenue,gross_margin,capex,inventory_days --from 2022Q1 --to 2026Q3 --basis calendar --format json

# 4. 按 doc_token 节选阅读财报特定章节
# 可选 section: highlights | mda | segment_revenue | guidance | risk_factors |
#               balance_sheet | income_statement | cashflow | inventory_notes | capex_notes
rooftop-lab filing section --doc-token <TOKEN> --section mda --max-chars 6000 --format md

# 5. 单标的财报语义检索
rooftop-lab filing search --symbol 2330.TW --query "CoWoS 产能与先进制程资本开支" --from 2024Q1 --to 2026Q3 --top-k 5 --format json
```

### 3.2 `research` — 券商与机构研究报告
```bash
# 1. 机构研报检索（分页上限 page <= 3）
rooftop-lab research search --query "HBM4 良率与存储周期" --institutions "中金,中信" --industry 半导体 --from 2025-01-01 --to 2026-12-31 --limit 10 --page 1 --format json

# 2. 按 doc_token 节选阅读单篇研报（mode: summary | key_tables | section）
rooftop-lab research read --doc-token <TOKEN> --mode key_tables --max-chars 6000 --format md
```

### 3.3 `series` — 机构景气与行业高频指标序列
```bash
# 1. 搜索机构指标序列（分页上限 page <= 3）
rooftop-lab series search --query "DRAM 合约价" --industry 半导体 --limit 10 --page 1 --format json

# 2. 获取单条指标时间序列（严禁逗号拼接多 series_id；freq: D|W|M|Q|Y）
rooftop-lab series get --series-id <SERIES_ID> --from 2023-01-01 --to 2026-12-31 --freq M --format md
```

### 3.4 `consensus` — 机构共识观点时间线
```bash
rooftop-lab consensus timeline --topic "AI 服务器液冷渗透率" --institutions "摩根士丹利,中金" --from 2025-01-01 --to 2026-12-31 --limit 20 --format md
```

### 3.5 `quota` — 共享配额状态查询
```bash
rooftop-lab quota status --format md
```

---

## 4. 防未来函数时间契约（Anti-Lookahead Contract）

跨市场公司（如美股/日股非自然年财年与 A 股/港股/台股/韩股自然年财年）同时对比时，所有财报与研报输出严格遵循三时间字段契约：

1. **`fiscal_period`**：公司法定财年季度（例如美光 `FY2026Q2`）。
2. **`calendar_period`**：对齐至自然历法的季度（例如 `2026Q1`），跨公司横向对比时默认使用 `--basis calendar`。
3. **`publish_date`**：法定公告/研报正式公开日期；在历史回溯分析或事件截止日（`cutoff`）评测中，**严禁引用 `publish_date > cutoff` 的任何报告或修正数据**。
4. 同时在溯源元数据中标明 `currency`（报告币种）与 `accounting_standard`（会计准则，如 `CAS` / `IFRS` / `US-GAAP` / `J-GAAP` / `K-IFRS`）。

---

## 5. 反抓取护栏、退出码与 429 强制停止规则

### 5.1 禁止参数与单次查询上限
以下批量导出或全量抓取参数在客户端立即被拦截并返回退出码 **`2`**（`code: "FORBIDDEN_BULK_FLAG"`）：
- `--all`、`--symbols-file`、`--export-all`、`--export-csv-all`、`--full-text`、`--raw-pdf-bulk`、`--dump`

单次查询约束（超限均返回退出码 **`2`**）：
- 每次查询仅允许 **1 个** `symbol` 或 **1 个** `series_id`；
- 分页深度硬上限 **`page <= 3`**；
- `filing metrics` 单次最多 **`8` 个**指标；
- `filing section` / `research read` 默认 `--max-chars 6000`（上限 `20000`）。

### 5.2 标准退出码对照表

| 退出码 | 对应 HTTP 状态 | 语义与处理建议 |
| :---: | :---: | :--- |
| **`0`** | `200` | 请求成功（`ok: true`） |
| **`2`** | `400` / `422` | 参数非法、多标的逗号输入、禁用批量标志、`page > 3` 或指标数 `> 8` |
| **`3`** | `401` / `402` / `403` | 账号未登录、会员未激活或无权限访问 |
| **`4`** | `404` | 未找到指定财报、研报或指标序列 |
| **`42`** | **`429`** | **触发反抓取频控或今日配额耗尽（见下方强制停止规则）** |
| **`50`** | `5xx` / 网络异常 | 数据服务暂时不可用或网络未连通 |

### 5.3 HTTP `429` / 退出码 `42` 强制停止规则（Stop-on-429）
当 CLI 返回退出码 **`42`**，或 MCP `rooftop_finance_library` / 本地 Sidecar HTTP 返回 `ok: false`、`http_status: 429`、`agent_action: "STOP_AND_SUMMARIZE"` 时：
1. **立即停止所有后续查询、翻页与重试循环**，严禁使用脚本轮询或切换入口绕过限流（CLI 与 MCP 共享同一账号 + 设备配额池）。
2. 在输出中如实告知用户 `retry_after_seconds` 与剩余配额情况，并**直接基于已获取的证据完成总结回答**。

---

## 6. MCP 工具与本地 Sidecar HTTP 接口映射

| 统一 CLI 命令 | MCP `rooftop_finance_library` `action` | 本地 Sidecar HTTP `GET` 路由 |
| :--- | :--- | :--- |
| `filing list` | `filing_list` | `GET /api/filings/list` |
| `filing summary` | `filing_summary` | `GET /api/filings/summary` |
| `filing metrics` | `filing_metrics` | `GET /api/filings/metrics` |
| `filing section` | `filing_section` | `GET /api/filings/section` |
| `filing search` | `filing_search` | `GET /api/filings/search` |
| `research search` | `research_search` | `GET /api/research/search` |
| `research read` | `research_read` | `GET /api/research/read` |
| `series search` | `series_search` | `GET /api/series/search` |
| `series get` | `series_get` | `GET /api/series/get` |
| `consensus timeline` | `consensus_timeline` | `GET /api/consensus/timeline` |
| `quota status` | `quota_status` | `GET /api/quota/status` |
