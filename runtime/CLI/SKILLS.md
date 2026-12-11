# 全部 Skill 目录索引

本项目客户端内置源码模板位于 `CLI/skills/` 下（划分为 **`infra/` 内部运行技能**、**`creators/` 官方推荐策略**、**`factors/` 因子**、**`data_analysis/` 数据分析方法**、**`tools/` 官方工具类** 与 **`private/` 已保存策略导出**），运行时客户端目录位于安装根路径 `skills/{user,official,infra}/`。运行 `.\rooftop.ps1 skills list` 可列出当前磁盘全部已注册路径。

> **与「Skills 工作台」及「回测」工作台的映射关系**：
> - `infra/` → 仅供客户端内部运行、CLI 与 `dsh-superagent` 调度使用，不在前端 Skills 页面暴露；
> - `creators/` → 对应 **官方推荐 · `策略`** 及 **`策略回测`（`#modelsView`）**；
> - `factors/` → 对应 **`因子回测`（`#strategyView`）**，全新客户端初始内置为 0，用户自建因子作为**本地** Skill 保存并自动注册；
> - `data_analysis/` → 对应 **官方推荐 · `数据分析`** 及 **`数据处理skill测试`（`#dataskillbtView`）**；
> - `tools/` → 对应 **官方推荐 · `工具类`**，服务于数据质检、财报排雷、研报摘要与投研写作。

---

## 1. 内部运行技能 (`CLI/skills/infra/` · 内部只读)

| Skill | 用途 | 位置 |
| --- | --- | --- |
| `rooftop-platform` | 跨 Agent 公共 CLI 与原生工具入口、能力发现 | [SKILL.md](skills/infra/rooftop-platform/SKILL.md) |
| `rooftop-data-update` | 数据状态检查、研究池增量更新与缺口补齐 | [SKILL.md](skills/infra/rooftop-data-update/SKILL.md) |
| `rooftop-backtest` | 策略配置生成、预检、回测执行与结果查询 | [SKILL.md](skills/infra/rooftop-backtest/SKILL.md) |
| `rooftop-market-watch` | 2秒实时盯盘、国债利差、持仓纪律线与板块排名扫描 | [SKILL.md](skills/infra/rooftop-market-watch/SKILL.md) |
| `rooftop-email-notify` | SMTP状态检查、盘中异动提醒与盯盘简报邮件投递 | [SKILL.md](skills/infra/rooftop-email-notify/SKILL.md) |
| `rooftop-research` | 新闻检索、信源延迟、事件推演与历史案例回放 | [SKILL.md](skills/infra/rooftop-research/SKILL.md) |

---

## 2. 官方推荐策略技能 (`CLI/skills/creators/` · 对应 `策略回测`)

客户端内置的 8 套天台官方推荐策略 Skill（`original` 基准版；每日推荐更新版本 `newest` 由数据后端动态同步至客户端，仅保留最新单日版本）：

| Skill | 策略名称 | 用途摘要 | 位置 |
| --- | --- | --- | --- |
| `rooftop-official-strategy-skill-1-original` | `天台官方推荐策略skill-1-original` | 宏观跨资产 · 经验规则自演进与情景记忆调权 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-1-original/SKILL.md) |
| `rooftop-official-strategy-skill-2-original` | `天台官方推荐策略skill-2-original` | 宏观跨资产 · 多角色协同分析与多空辩论风控 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-2-original/SKILL.md) |
| `rooftop-official-strategy-skill-3-original` | `天台官方推荐策略skill-3-original` | 宏观跨资产 · 分层决策树与确定性规则执行 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-3-original/SKILL.md) |
| `rooftop-official-strategy-skill-4-original` | `天台官方推荐策略skill-4-original` | 宏观跨资产 · 历史错题反事实比对与尾部风控 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-4-original/SKILL.md) |
| `rooftop-official-strategy-skill-5-original` | `天台官方推荐策略skill-5-original` | 财报基本面 · 三表排雷自演进与情景记忆调权 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-5-original/SKILL.md) |
| `rooftop-official-strategy-skill-6-original` | `天台官方推荐策略skill-6-original` | 财报基本面 · 多角色财报审计与多空辩论风控 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-6-original/SKILL.md) |
| `rooftop-official-strategy-skill-7-original` | `天台官方推荐策略skill-7-original` | 财报基本面 · 分层财报排雷树与确定性规则执行 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-7-original/SKILL.md) |
| `rooftop-official-strategy-skill-8-original` | `天台官方推荐策略skill-8-original` | 财报基本面 · 财务陷阱反事实拦截与红利防守风控 | [SKILL.md](skills/creators/rooftop-official-strategy-skill-8-original/SKILL.md) |

---

## 3. 因子技能 (`CLI/skills/factors/` · 对应 `因子回测`)

全新客户端默认不包含内置预置因子（初始为 0 个），用户通过 Agent 对话或 Skills 页面创建的自建因子将保存在本机并自动注册至 `因子回测` 沙箱。

---

## 4. 数据分析方法技能 (`CLI/skills/data_analysis/` · 对应 `数据处理skill测试`)

内置纯统计与结构诊断型数据分析方法 Skill，在 `数据处理skill测试`（`#dataskillbtView`）中检验跨标的 `-log10(p)` 显著性谱、2×2 真值混淆矩阵、Brier 校准曲线、前缀截断无未来函数断言及 5 级脏数据（`NaN`/`±5σ`）鲁棒性：

| Skill | 用途 | 位置 |
| --- | --- | --- |
| `da-60d-resistance-double-top` | 量价结构·60日密集成交压力区与双头量价背离诊断 Skill | [SKILL.md](skills/data_analysis/da-60d-resistance-double-top/SKILL.md) |
| `da-ma60-pinbar-vs-breakdown` | 均线结构·单针探底插针 vs 反抽不过有效跌破鉴别 Skill | [SKILL.md](skills/data_analysis/da-ma60-pinbar-vs-breakdown/SKILL.md) |
| `da-three-band-cost-overheat` | 成本通道·三段式成本通道偏离与过热反噬冲击诊断 Skill | [SKILL.md](skills/data_analysis/da-three-band-cost-overheat/SKILL.md) |
| `da-liquidity-drain-tail-contagion` | 流动性结构·存量流动性抽水与高Beta拥挤踩踏预警 Skill | [SKILL.md](skills/data_analysis/da-liquidity-drain-tail-contagion/SKILL.md) |
| `da-cusum-volatility-changepoint` | 时间序列方差变点与波动率制度突变检测 Skill | [SKILL.md](skills/data_analysis/da-cusum-volatility-changepoint/SKILL.md) |
| `da-chip-divergence-nonparam` | 筹码振幅收敛与量价背离非参数检验 Skill | [SKILL.md](skills/data_analysis/da-chip-divergence-nonparam/SKILL.md) |
| `da-cross-asset-tail-contagion` | 跨资产领滞相关性与尾部极端风险传染分析 Skill | [SKILL.md](skills/data_analysis/da-cross-asset-tail-contagion/SKILL.md) |

---

## 5. 官方推荐工具类技能 (`CLI/skills/tools/` · `tool_skill` / `工具类`)

| Skill | 名称 | 用途 | 位置 |
| --- | --- | --- | --- |
| `data-quality-check` | 数据质量检查 | SQLite PIT 日线/净值时序完整性、披露日防未来函数与极值缺口核验 | [SKILL.md](skills/tools/data-quality-check/SKILL.md) |
| `clear-writing` | 清晰写作 | Agent Chat 投研结论先行、事实与推演分离及收益风险成对表达 | [SKILL.md](skills/tools/clear-writing/SKILL.md) |
| `financial-statement-reading` | 财报阅读 | 投资标的财报扣非汇兑还原、净现比验真、存货预付款排雷与估值透支检验 | [SKILL.md](skills/tools/financial-statement-reading/SKILL.md) |
| `research-summary` | 财经资料摘要 | 财经资料库研报与公告核心论点、量化证据链、多空分歧与证伪指标提炼 | [SKILL.md](skills/tools/research-summary/SKILL.md) |

---

## 6. 私人导出策略 (`CLI/skills/private/`)

运行 `.\rooftop.ps1 skills sync`，可为每个已保存回测模板生成版本锁定的 `CLI/skills/private/rooftop-saved-策略ID/SKILL.md`（Git 忽略，索引见 `CLI/skills/private/INDEX.md`）；端侧 Skills 页面中的新建、导入与派生副本统一存储于 `skills/user/<名称>-user/`。
