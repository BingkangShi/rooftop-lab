# 插件固定功能手册 5：交易时段实时盯盘、持仓风控与双向确认通知（Watch & Notify）

- **返回总目录**：[RoofTop Lab 插件总目录手册 (CLI/README.md)](./README.md)
- **配套 `infra` 域 Skills**：
  - [`rooftop-market-watch-infra`](../skills/infra/rooftop-market-watch-infra/SKILL.md)（实时行情快照、国债利差与持仓纪律线巡检）
  - [`rooftop-email-notify-infra`](../skills/infra/rooftop-email-notify-infra/SKILL.md)（多渠道告警投递、30 分钟未确认重发与双向回复确认）
- **关联服务状态手册**：[本地插件 CLI 与云端数据服务状态手册 (DATA_BACKEND_SERVICES.md)](./DATA_BACKEND_SERVICES.md)
- **对应可视化面板**：`rooftop_open_panel(view="overview")`（**总览**视图）与 `rooftop_open_panel(view="plugin-settings")`（**插件设置 → 盯盘通知设置 / 持仓管理**）

---

## 1. 实时盯盘与多策略并行风控体系

RoofTop Lab 内置 **2 秒级实时行情监控与投资纪律守卫内核**，支持同时托管最多 **10 个运行中的自动盯盘策略**，并与用户手工登记的本机实盘持仓统一联动：

1. **多市场实时快照与主权国债收益率锚**：
   - 实时聚合 A 股核心指数/个股/ETF、港股指数、美股指数与加密资产最新盘口及涨跌幅异动（默认异动阈值 `2.0%`，支持自定义 `--threshold`）；
   - 同步追踪 **中国 1Y / 2Y / 10Y 国债收益率** 与 **美国 2Y / 10Y 国债收益率** 年化利差走势，为红利、债基与高久期成长资产提供宏观贴现率锚点。
2. **运行中盯盘策略卡片与总市值 K 线**：
   - 每张运行中策略卡片实时核算 **初始本金、可用现金余额、各持仓标的数量/成本/市值/浮盈亏与合计策略总市值**；
   - 在策略总市值 K 线与单标的 K 线上直观叠加 **初始本金线 / 持仓成本线、硬止损红线、移动止损线（Trailing Stop）与目标止盈线**。
3. **云端同步与本机隐私边界**：
   - **随账号跨设备 / 跨 5 款 Agent App 自动云端同步**：正在盯盘的策略配置与调仓日志（以及官方市场收藏策略/因子、用户自建事件图谱与预测曲线微调），确保多端 `总览` 一致。
   - **100% 仅存本机，绝不上传**：手动录入的账户持仓明细、用户自创策略/因子以及本地加密存储的邮箱 SMTP 授权码（Windows DPAPI / macOS Keychain）。

---

## 2. 多渠道通知架构与双向确认状态机

在 **插件设置 → 盯盘通知设置** 中，用户可按需启用**数据后端官方免配置中继通道**或**本机直连加密通道**（全新安装默认 `0` 绑定通道，本机密钥通过 Windows DPAPI / macOS 本地安全密钥在仓库目录之外加密存储）：

| 通道方案 | 配置入口与传输路径 | 核心特点 |
| :--- | :--- | :--- |
| **方案一：官方微信公众号双向通知** | 插件设置扫码发送 `绑定 <6位码>`（经 RoofTop 官方云端通知服务推送与回执同步） | 零公众号开发门槛，原生支持微信消息推送与直接微信回复确认指令 |
| **方案二：官方托管邮箱双向通知** | 插件设置绑定收件邮箱（经 RoofTop 官方云端通知服务推送与回执同步） | 免填个人 SMTP 授权码，支持直接回复邮件完成调仓确认 |
| **方案三：本机加密 SMTP + IMAP 邮箱** | 插件设置填写个人 SMTP（如 `smtp.qq.com:465`）与可选 IMAP（`:993`） | 凭据保存在项目目录外本机加密区，点对点直连邮件服务商 |
| **方案四：本机微信网关 / 企业微信 / 飞书** | 支持 WxPusher、PushPlus、企业微信 Webhook 与飞书机器人 Webhook V2（含 HMAC-SHA256 签名） | 适合团队群组或个人即时消息客户端低延迟群发提醒 |

### 五大硬性交易时段发信、T+1 锁仓与双向回复规则

1. **仅标的交易时段发信（Market-Session Gate）**：
   - 自动按监控标的所属市场日历判定开盘窗口（如 A 股/场内 ETF 仅在交易日 `09:30–11:30, 13:00–15:00`；港股 `09:30–12:00, 13:00–16:00`；美股对应美东常规时段）。
   - **非交易时段、午间休市或法定节假日严禁外发调仓打扰通知**。
2. **A 股 T+1 卖出锁定（T+1 Sellable Lock）**：
   - A 股及场内 T+1 标的当日买入份额自动锁定至次一交易日方可卖出，盯盘信号生成与账本扣减严格遵守 T+1 可卖约束。
3. **交易时段内 30 分钟未确认自动重发（30-Minute Escalation Retry）**：
   - 盘中首次触发买卖/调仓/止损信号时，生成带唯一确认编号（如 `TR-XXXXXX`）的通知；
   - 若发出满 **30 分钟（1800 秒）** 仍未收到用户回复确认，且标的仍处于当日开盘交易时段内，系统自动附加 `[30分钟未确认重发 #N]` 再次提醒；非交易时段绝不重发。
4. **收盘自动过期（Market-Close Expiration）**：
   - 直至当日标的所属市场收盘仍未确认的待处理信号自动流转为 `EXPIRED`（已过期），绝不跨夜重发过时价格建议；次一交易日开盘后基于最新行情重新独立评估。
5. **双向回复关键词门控仓位更新**：
   - **确认执行调仓**：回复 **`收到`** / **`yes`** / **`Yes`** / **`YES`**（支持在微信、回复邮件正文中直接回复，自动剥离邮件引用历史防止误判）→ 立即终止 30 分钟重发，**此时才将调仓动作正式同步写入盯盘策略仓位与现金账本**。
   - **拒绝/跳过今日调仓**：回复 **`不接受`** / **`No`** / **`NO`** / **`no`**（也兼容 **`不接受调仓内容`**）→ 立即终止今日对该信号的重发，**今日持仓保持原状不变**，下一交易日继续按策略规则正常判断。

---

## 3. MCP 工具与跨平台 CLI 操作指南

### 3.1 统一工具 `rooftop_quant_lab` 盯盘与持仓子命令

```powershell
# 1. 获取实时行情、中美国债收益率利差与持仓纪律线异动快照
python -m app.cli --json quant watch_snapshot --symbols "510300,518880,600036" --params "{\"threshold_pct\": 1.5}"

# 2. 查看、启动或归档停止运行中的自动盯盘策略（上限 10 个）
python -m app.cli --json quant watch_list
python -m app.cli --json quant watch_start --params "{\"strategy_id\":\"ma_trend_20_60\",\"initial_cash\":50000,\"symbols\":[\"510300\",\"518880\"]}"
python -m app.cli --json quant watch_stop --id <盯盘策略ID>

# 3. 执行策略调仓与持仓纪律线巡检（默认不直接外发，传 send_now=true 才触发已启用通道）
python -m app.cli --json quant rebalance_alerts --params "{\"force\": true, \"send_now\": false}"

# 4. 查询、登记/更新或删除本机手工实盘持仓
python -m app.cli --json quant portfolio_list
python -m app.cli --json quant portfolio_upsert --params "{\"symbol\":\"510300\",\"quantity\":2000,\"cost_price\":3.95}"
python -m app.cli --json quant portfolio_delete --params "{\"symbol\":\"510300\"}"
```

### 3.2 专用 `watch` 与 `mail` CLI 子命令

```powershell
# 快速拉取盘中盯盘快照（含国债利差与可选 ETF/债基/个股排名摘要）
python -m app.cli --json watch snapshot --symbols 510300,600036 --category etf --rankings --threshold 1.5

# 扫描持仓纪律线并在确认后（--send --yes）通过已配置通道投递提醒
python -m app.cli --json watch alerts
python -m app.cli --json watch alerts --send --yes

# 检查本地通知通道配置状态与 alert_outbox 发件箱队列（不暴露任何加密密钥）
python -m app.cli --json mail status

# 生成实时盯盘+国债利差+持仓纪律简报并发送（或加 --queue-only 仅入队）
python -m app.cli --json mail digest --symbols 510300,518880,600036 --yes
python -m app.cli --json mail send --subject "[RoofTop Lab] 盘中纪律提醒" --body "510300 接近预设跟踪线，请复核。" --yes
python -m app.cli --json mail flush --yes
```

---

## 4. 安全与诚实投递红线

1. **严禁读取或打印加密凭据**：Agent 永远只通过 `mail status` 检查通道是否启用（`enabled`），绝不尝试读取或解密用户本机存储的 SMTP 授权码或 Webhook 密钥。
2. **如实报告 `DISABLED` 状态**：若用户尚未配置任何外部通知通道（`delivery.status == "DISABLED"`），告警消息仅写入本机 SQLite `alert_outbox` 队列表并在 **总览** 面板展示，Agent **必须如实说明仅记录在本地发件箱、未向外发送**，严禁谎称邮件或微信已送达。
3. **只做纪律提醒，绝不代客下单**：所有调仓信号均需用户本人在实盘账户自行决策操作并回复确认，系统不连接任何券商交易柜台。
