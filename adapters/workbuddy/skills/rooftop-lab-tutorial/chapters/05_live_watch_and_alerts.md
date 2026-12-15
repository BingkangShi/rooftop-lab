# 第 5 章：一键盯盘与交易时段双向确认通知

RoofTop Lab 内置交易时段纪律监控与双向调仓确认机制，坚持 **“只做研究纪律提醒、绝不自动代客实盘下单”**。

---

## 5.1 启动策略实时盯盘的两种正规入口

> **禁止伪造按钮**：五大 Agent App（DSH / Antigravity / Codex / WorkBuddy / Hermes）的聊天回复均不支持内嵌可点击按钮，Agent **绝不会**在聊天文字中输出伪造的 `[启动盯盘]` 占位符。同时最多运行 10 个盯盘策略：

1. **方式一（可视化面板一键启动 · 推荐）**：
   - 先在 **`因子&策略市场`** 点击 **`⭐ 收藏并使用`** 复制到本机 `user` 域；
   - 进入 **`回测 → 策略回测`**（参数操作栏或 **`回测结果`** 顶栏横幅，以及 `因子&策略市场` 已收藏策略卡片）点击 **`⚡ 使用这个策略进行盯盘`**；
   - 填写**初始本金**、**硬止损线**、**通知邮箱**及**可选初始持仓**即可启动，随后在顶栏 **`总览`** 实时展示总市值 K 线与风控纪律线。
2. **方式二（对话直调 `watch_start`）**：
   - 告知策略名、初始资金与通知邮箱，由 Agent 调用 `rooftop_quant_lab(action="watch_start", ...)` 启动（未绑定通知通道时可传 `quick_bind_email` 快速绑定收件邮箱，或在 **`⚙️ 插件设置 → 盯盘通知设置`** 绑定官方微信/官方邮箱/本机加密 SMTP/飞书）。

---

## 5.2 交易时段发信、T+1 锁仓与双向回复规则

1. **仅标的交易时段发信**：严格按标的所属市场交易日历判断开盘时段（A 股/场内 ETF `09:30–11:30, 13:00–15:00`；港股 `09:30–12:00, 13:00–16:00`；美股对应美东常规交易时段），非交易时段、午休或节假日绝不打扰发信。
2. **A 股 T+1 卖出锁定**：A 股与场内 T+1 标的当日买入份额自动锁定至次一交易日方可卖出，盯盘信号与账本核算严格遵守可卖份额约束。
3. **交易时段内 30 分钟未确认重发**：盘中触发止损、止盈或调仓信号后，若满 **30 分钟** 仍未回复且标的仍在交易时段内，自动重发提醒；非交易时段绝不重发。
4. **收盘自动过期**：当日收盘仍未确认的调仓信号自动置为 **`EXPIRED`（已过期）**，绝不跨夜重发过时价格建议。
5. **双向回复关键词门控账本更新**：
   - **确认执行调仓**：回复 **`收到`** / **`yes`** / **`Yes`** / **`YES`** → 立即停止重发，并将该笔调仓正式写入盯盘策略仓位与现金账本；
   - **拒绝/跳过今日调仓**：回复 **`不接受`** / **`No`** / **`NO`** / **`no`**（也兼容 **`不接受调仓内容`**）→ 立即停止今日该信号重发，原持仓保持不变。
   - 若未启用外部通知渠道（`DISABLED`），告警仅写入本机 `alert_outbox` 并在 **`总览`** 面板展示，Agent 必须如实说明未向外发送。

---

## 5.3 多端云端同步与本机隐私说明

- **随账号跨设备 / 跨 5 款 Agent App 自动云端同步**：正在盯盘的策略配置与调仓日志自动随账号同步，在任意已登录客户端的 **`总览`** 中均可一致查看。
- **100% 仅存本机，绝不上传**：手动录入的账户持仓明细、用户自创策略/因子以及本机加密存储的邮箱 SMTP 授权码（Windows DPAPI / macOS Keychain）。
- **交易时段后台保活**：盯盘轮询依赖本机 `:18765` 服务存活；macOS 笔记本合盖休眠会暂停轮询，盘中建议保持设备唤醒。

---

## 5.4 跨平台 CLI 快速巡检

**Windows PowerShell**（在 `%USERPROFILE%\.rooftop-lab\runtime` 执行）：
```powershell
$py = "$env:USERPROFILE\.rooftop-lab\venv\Scripts\python.exe"
& $py -m app.cli --json quant watch_list
& $py -m app.cli --json watch snapshot --symbols 510300,518880,600036 --category etf --rankings --threshold 1.5
& $py -m app.cli --json mail status
```

**macOS Terminal (zsh)**（`cd ~/.rooftop-lab/runtime` 后执行）：
```zsh
~/.rooftop-lab/venv/bin/python3 -m app.cli --json quant watch_list
~/.rooftop-lab/venv/bin/python3 -m app.cli --json watch snapshot --symbols 510300,518880,600036 --category etf --rankings --threshold 1.5
~/.rooftop-lab/venv/bin/python3 -m app.cli --json mail status
```
