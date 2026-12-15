# 第 5 章：一键盯盘与实盘交易时段双向通知闭环

RoofTop Lab 内置交易时段纪律监控与双向调仓确认机制，坚持 **“只做研究纪律提醒、绝不自动代客实盘下单”**。

---

## 5.1 启动策略实时盯盘的两种正规入口

> **重要说明**：五大 Agent App（DSH / Antigravity / Codex / WorkBuddy / Hermes）的聊天回复均不支持渲染嵌入式可点击按钮，Agent **绝不会**在聊天文字中输出伪造的 `[启动盯盘]` 占位符。请使用以下任一真实方式开启盯盘（最多同时运行 10 个策略）：

1. **方式一（可视化面板一键启动 · 推荐）**：
   - 先在 **`因子&策略市场`** 点击 **`⭐ 收藏并使用`** 将策略复制到本机 `user` 域；
   - 进入 **`回测 → 策略回测`**（参数操作栏或 **`回测结果`** 顶栏横幅，以及 `因子&策略市场` 已收藏策略卡片），直接点击 **`⚡ 使用这个策略进行盯盘`**；
   - 在弹窗中填写**初始本金**、**硬止损线**、**通知邮箱**及**可选初始持仓**即可启动，启动后自动在顶栏 **`总览`** 展示实时总市值 K 线与风控纪律线。
2. **方式二（对话委托 Agent 直接调用 `watch_start`）**：
   - 在对话中告知本地策略名称、初始资金与通知邮箱，由 Agent 直接调用 `rooftop_quant_lab(action="watch_start", ...)` 启动（若尚未绑定通知通道，可通过参数 `quick_bind_email` 快速绑定收件邮箱，或前往 **`⚙️ 插件设置 → 盯盘通知设置`** 绑定官方微信/官方邮箱/本机加密 SMTP/飞书）。

---

## 5.2 四项交易时段发信与双向回复状态机规则

1. **仅标的交易时段发信**：自动按标的所属市场交易日历判断开盘时段（如 A 股/场内 ETF `09:30–11:30, 13:00–15:00`），非交易时段、午休或节假日绝不发送调仓打扰通知。
2. **30 分钟未确认自动重发**：盘中触发止损、止盈或调仓信号后，若满 **30 分钟** 仍未收到确认回复且市场仍在交易时段内，自动重发提醒。
3. **收盘自动过期**：当日收盘仍未确认的调仓信号自动置为 **`EXPIRED`（已过期）**，绝不跨夜重发过时价格建议。
4. **双向回复门控账本更新**：
   - 回复 **`收到`** 或 **`确认调仓`**：立即停止重发，并将调仓动作同步写入本机盯盘策略仓位与现金账本；
   - 回复 **`不接受调仓内容`**：立即停止今日该信号重发，本机原持仓保持不变。
   - 若未启用任何外部通知渠道（`DISABLED`），告警仅写入本机 `alert_outbox` 并在 **`总览`** 面板展示，Agent 必须如实告知未向外发送。

---

## 5.3 Windows 与 macOS 盯盘与凭据存储差异

- **本机加密 SMTP 凭据**：Windows 使用 **DPAPI** 加密保存邮箱授权码；macOS 使用系统 **Keychain（钥匙串）** 保存，首次读取/写入时系统可能弹出钥匙串授权框，点选「始终允许」即可。
- **交易时段后台保活**：盯盘轮询依赖本机 `:18765` 运行时存活；macOS 笔记本合盖休眠会暂停轮询，建议在交易时段保持唤醒（如在系统设置或 Codex 桌面设置中开启防休眠，或保持至少一个已连接 RoofTop Lab 的客户端在线）。
- **多端共享盯盘状态**：无论你在 5 个 Agent App 中哪一个开启盯盘，均写入同一份本机 SQLite 盯盘账本，在其他客户端的 **`总览`** 页面均可同步看到实时运行状态。

---

## 5.4 跨平台 CLI 快速巡检命令

**Windows PowerShell：**
```powershell
.\.venv\Scripts\python.exe -m app.cli --json quant watch_list
.\.venv\Scripts\python.exe -m app.cli --json watch snapshot --symbols 510300,518880,600036 --category etf --rankings --threshold 1.5
.\.venv\Scripts\python.exe -m app.cli --json mail status
```

**macOS zsh（`cd ~/.rooftop-lab/runtime` 后执行）：**
```zsh
~/.rooftop-lab/venv/bin/python3 -m app.cli --json quant watch_list
~/.rooftop-lab/venv/bin/python3 -m app.cli --json watch snapshot --symbols 510300,518880,600036 --category etf --rankings --threshold 1.5
~/.rooftop-lab/venv/bin/python3 -m app.cli --json mail status
```

> 本章节检索与展示由 L2 算子 `operators/tutorial_helper.py` 提供支持。
