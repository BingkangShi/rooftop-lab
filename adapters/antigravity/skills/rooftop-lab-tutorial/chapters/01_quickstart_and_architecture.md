# 第 1 章：RoofTop Lab 架构总览与跨平台快速连接

**RoofTop Lab** 是面向 **DSH**（Coding Agent 宿主）构建的跨平台量化与事件投研插件，原生支持 **Windows** 与 **macOS**。用户不再需要切换独立的重客户端对话窗，只需在 DSH 中直接与 Agent 对话，即可驱动三大统一投研工具、四个可视化扩展界面以及本地隐私隔离的回测与盯盘内核。

---

## 1.1 核心架构：三合一工具 + 四视图扩展面板 + 数据后端 (`:8770`)

RoofTop Lab 采用 **“本机隐私计算内核 + 远端/局域网共享投研数据后端”** 的双层协同架构：

1. **三大统一 Agent 工具（DSH 原生注册）**
   - `rooftop_quant_lab`：**因子、策略挖掘与回测**（覆盖因子挖掘、策略回测、数据处理 Skill 验证及用户域 Skill 生命周期管理）。
   - `rooftop_event_forecast`：**事件预测**（因果事件图谱构建、多角色情景博弈推演、价格影响曲线及历史截止日回溯评分）。
   - `rooftop_finance_library`：**财经资料库**（券商研报、上市公司公告、宏观日历与公开投研视频/图文证据库的向量语义检索与原文核验）。

2. **四视图 Extension UI 扩展界面 + 统一 DSH 插件设置**
   - **总览**：实时自选与持仓 K 线、中美主权国债收益率曲线利差、持仓成本/止损/止盈纪律线监控。
   - **回测**：因子分层净值、IC/IR 衰减、策略回测净值与最大回撤、样本内外对比及交易明细可视化。
   - **事件预测**：因果事件传导 DAG 图谱、多角色博弈共识度与多空情景价格影响曲线。
   - **财经资料库**：多源研报、公告、宏观事件与视频/图文证据原文分栏阅读与时间戳定位。
   - **DSH 插件设置（Plugin Settings）**：统一收纳数据后端连接（`:8770` / EasyTier P2P）、**因子&策略市场**、实盘通知渠道绑定（邮箱/SMTP/微信/飞书）、本机持仓台账与数据增量更新配置。

3. **数据后端协同机制（`:8770` / EasyTier P2P）**
   - 数据后端（默认 `http://127.0.0.1:8770` 或通过 EasyTier P2P 虚拟组网网关直连）统一负责多源行情采集、4,375+ 篇财经证据索引、事件图基线、每日最新官方策略增量快照与跨模型路由。
   - **本机 100% 隐私隔离**：用户的个人持仓、私人自研因子与策略（`skills/user/*-user/`）、盯盘阈值与通知凭据**仅存储在本机**，永不回传至数据后端。

---

## 1.2 Windows 与 macOS 快速启动与连接校验

### Windows（PowerShell）

```powershell
# 1. 进入插件仓库并激活虚拟环境
cd K:\rooftop-investment-harness
.\.venv\Scripts\python.exe -m app.cli --json platform capabilities

# 2. 检查数据后端 (:8770 / EasyTier P2P) 连通性与本机行情覆盖度
.\.venv\Scripts\python.exe -m app.cli --json data status
```

### macOS（zsh）

```zsh
# 1. 进入插件目录并检查平台能力
cd ~/rooftop-investment-harness
./.venv/bin/python -m app.cli --json platform capabilities

# 2. 检查数据后端 (:8770 / EasyTier P2P) 连通性与本机行情覆盖度
rooftop-lab --json data status
```

> **代理与 VPN 直连提示**：若 Windows 或 macOS 开启了 Clash / Mihomo / Surge 等代理软件，请务必开启 `Rule`（规则模式）并将本机回环地址 `127.0.0.1`、局域网网段及 EasyTier P2P 虚拟网段设为 `DIRECT` 直连，避免代理劫持导致 `:8770` 或 P2P 隧道断连。

---

## 1.3 推荐上手提问示例（直接在 DSH 中问 Agent）

- *“帮我检查当前 RoofTop Lab 数据后端 `:8770` 连接状态和本机 ETF 行情覆盖度。”*
- *“带我看一下 RoofTop Lab 的教程目录，告诉我怎么把官方策略收藏到本地跑一次回测。”*
- *“检索最近关于半导体资本开支的研报摘要，并在财经资料库核验原文出处。”*

> 本章节检索与展示由 L2 算子 `operators/tutorial_helper.py` 提供支持。
