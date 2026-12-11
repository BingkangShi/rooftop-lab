/* Client-side Bilingual (ZH / EN) Localization for RoofTop Lab Extension UI & Plugin Settings. */
(() => {
  'use strict';
  const STORAGE_KEY = 'rooftop-ui-lang';
  const CJK_RE = /[\u4e00-\u9fff]/;

  const DICT = new Map([
    [
        "RoofTop Lab",
        "RoofTop Lab"
    ],
    [
        "RoofTop Lab 首页",
        "RoofTop Lab Home"
    ],
    [
        "RoofTop Lab 插件设置",
        "RoofTop Lab Plugin Settings"
    ],
    [
        "盯盘通知 · 因子&策略市场 · 研究池 · 持仓 · Skills · 数据与外观配置",
        "Watch Alerts · Factor & Strategy Market · Research Pool · Portfolio · Skills · Data & Appearance"
    ],
    [
        "⚙️ 插件设置",
        "⚙️ Plugin Settings"
    ],
    [
        "打开 RoofTop Lab 插件设置",
        "Open RoofTop Lab Plugin Settings"
    ],
    [
        "← 返回扩展视图",
        "← Back to Extension View"
    ],
    [
        "事件预测",
        "Event Prediction"
    ],
    [
        "事件预测 · 因果事件图谱与多角色情景推演",
        "Event Prediction · Causal Event Graphs & Multi-Role Simulation"
    ],
    [
        "财经资料库",
        "Finance Library"
    ],
    [
        "财经资料库 · 研报、公告与多模态财经资料",
        "Finance Library · Research Reports, Filings & Multimodal Materials"
    ],
    [
        "数据处理 Skill 测试",
        "Data Processing Skill Test"
    ],
    [
        "回测 · 因子回测、策略回测与数据处理 Skill 测试",
        "Backtest · Factor, Strategy & Data Processing Skill Sandboxes"
    ],
    [
        "独立 K 线",
        "Full K-Line"
    ],
    [
        "独立 K 线详情",
        "Full K-Line Details"
    ],
    [
        "前往插件设置 · 因子&策略市场",
        "Open Plugin Settings · Factor & Strategy Market"
    ],
    [
        "插件设置 · 因子&策略市场",
        "Plugin Settings · Factor & Strategy Market"
    ],
    [
        "盯盘通知",
        "Watch Alerts"
    ],
    [
        "盯盘通知 · 官方代发与本地直连提醒绑定",
        "Watch Alerts · Official Relay & Local Direct Bindings"
    ],
    [
        "因子&策略市场 · 官方推荐与每日更新策略因子收藏",
        "Factor & Strategy Market · Official & Daily Strategy/Factor Collection"
    ],
    [
        "研究池与数据同步",
        "Research Pool & Data Sync"
    ],
    [
        "研究池与数据同步 · 核心观察标的池与数据源延迟检测",
        "Research Pool & Data Sync · Watchlist Universe & Source Latency"
    ],
    [
        "持仓管理 · 自动盯盘持仓与手工实盘登记",
        "Portfolio Management · Auto-Watch & Manual Live Holdings"
    ],
    [
        "Skills 目录管理",
        "Skills Directory"
    ],
    [
        "Skills 目录管理 · 用户域 / 市场域 / Infra Skills 管理",
        "Skills Directory · User / Market / Infra Skills Management"
    ],
    [
        "数据更新与连接",
        "Data Polling & Connection"
    ],
    [
        "数据更新与连接 · 轮询频率与数据后端连接状态",
        "Data Polling & Connection · Polling Intervals & Data Backend Status"
    ],
    [
        "数据后端与运行连接状态",
        "Data Backend & Runtime Connection Status"
    ],
    [
        "正在检测数据后端连接…",
        "Checking Data Backend connection…"
    ],
    [
        "↻ 检测连接",
        "↻ Check Connection"
    ],
    [
        "数据源连通性与延迟检测",
        "Data Source Connectivity & Latency Check"
    ],
    [
        "事件模型路由",
        "Event Model Routing"
    ],
    [
        "事件模型路由配置",
        "Event Model Routing Configuration"
    ],
    [
        "事件模型路由 · 事件预测各节点 LLM 模型路由配置",
        "Event Model Routing · Per-Node Event Forecast LLM Routing"
    ],
    [
        "后端状态与用量",
        "Backend Status & Usage"
    ],
    [
        "后端状态与用量 · 数据后端配额与并行内核遥测",
        "Backend Status & Usage · Data Backend Quota & Kernel Telemetry"
    ],
    [
        "RoofTop Lab 并行内核状态（多线程 + 多进程隔离）",
        "RoofTop Lab Parallel Kernel Status (Multi-Thread + Multi-Process Isolation)"
    ],
    [
        "外观与涨跌配色",
        "Appearance & Gain/Loss Colors"
    ],
    [
        "外观与涨跌配色 · 主题、语言与 K 线红绿涨跌配色",
        "Appearance & Gain/Loss Colors · Theme, Language & K-Line Colors"
    ],
    [
        "切换 RoofTop Lab 扩展界面的显示语言（英文模式下事件预测图同步切换为英文，保留原始中文新闻与财报正文）。",
        "Switch RoofTop Lab UI language (Event Prediction Graphs switch to English while preserving original Chinese news and report texts)."
    ],
    [
        "应用于总览与独立 K 线的价格图、指标与涨跌数值。自动保存到当前浏览器。",
        "Applied to Overview and Full K-Line price charts, indicators, and change figures. Saved automatically in this browser."
    ],
    [
        "跳到页面内容",
        "Skip to content"
    ],
    [
        "主导航",
        "Main Navigation"
    ],
    [
        "总览",
        "Overview"
    ],
    [
        "总览 · 市场行情与持仓",
        "Overview · Markets & Portfolio"
    ],
    [
        "回测",
        "Backtest"
    ],
    [
        "回测 · 本地因子回测、策略回测与数据处理skill测试",
        "Backtest · Local Factor, Strategy & Data Processing Skill Sandboxes"
    ],
    [
        "因子&策略市场",
        "Factor & Strategy Market"
    ],
    [
        "因子&策略市场 · 官方推荐策略、每日最新更新策略与选股因子收藏与同步",
        "Factor & Strategy Market · Collect & Sync Official Strategies and Factors"
    ],
    [
        "前往「因子&策略市场」选择盯盘策略",
        "Go to Factor & Strategy Market to Pick Auto-Watch Strategies"
    ],
    [
        "前往「因子&策略市场」收藏并使用",
        "Go to Factor & Strategy Market to Collect & Use"
    ],
    [
        "⭐ 收藏并使用",
        "⭐ Collect & Use"
    ],
    [
        "收藏并使用",
        "Collect & Use"
    ],
    [
        "✓ 已收藏",
        "✓ Collected"
    ],
    [
        "已收藏",
        "Collected"
    ],
    [
        "🔄 更新到本地",
        "🔄 Sync Latest to Local"
    ],
    [
        "更新到本地",
        "Sync Latest to Local"
    ],
    [
        "收藏自因子&策略市场",
        "Collected from Factor & Strategy Market"
    ],
    [
        "回测 · 因子回测、策略回测、Skill 回测、因子Skill回测与数据分析方法Skill回测",
        "Backtest · Factor, Strategy, Skill, Factor Skill & Data Analysis Skill Backtests"
    ],
    [
        "事件研究",
        "Event Research"
    ],
    [
        "事件研究 · 事件预测（多角色情景推演）与财经资料库",
        "Event Research · Event Prediction (Multi-Role Simulation) & Finance Library"
    ],
    [
        "Skills · 检索与编辑 Skills",
        "Skills · Browse & Edit Skills"
    ],
    [
        "管理",
        "Management"
    ],
    [
        "管理 · 数据库、同步与持仓管理",
        "Management · Database, Sync & Portfolio"
    ],
    [
        "设置",
        "Settings"
    ],
    [
        "平台设置",
        "Platform Settings"
    ],
    [
        "平台设置 · 自选更新、外观与数据后端连接",
        "Platform Settings · Watchlist Sync, Appearance & Data Backend Connection"
    ],
    [
        "平台设置 · 数据更新频率、外观、盯盘通知与软件更新",
        "Platform Settings · Data Update Frequency, Appearance, Alerts & Software Update"
    ],
    [
        "平台设置 · 数据更新频率、外观与数据后端连接",
        "Platform Settings · Data Update Frequency, Appearance & Data Backend Connection"
    ],
    [
        "切换中英文 / Switch Language",
        "Switch Language / 切换中英文"
    ],
    [
        "后台维护中",
        "Under Maintenance"
    ],
    [
        "🔧 后台维护中",
        "🔧 Under Maintenance"
    ],
    [
        "🔔 维护预告",
        "🔔 Maintenance"
    ],
    [
        "维护预告",
        "Maintenance"
    ],
    [
        "服务维护预告 · 点击查看详情",
        "Scheduled Maintenance Notice · Click for details"
    ],
    [
        "后台服务维护中 · 点击查看维护详情",
        "Backend Under Maintenance · Click for details"
    ],
    [
        "服务维护通知详情",
        "Service Maintenance Details"
    ],
    [
        "关闭维护通知详情",
        "Close maintenance details"
    ],
    [
        "服务维护通知",
        "Service Maintenance Notice"
    ],
    [
        "后台服务维护中",
        "Backend Service Under Maintenance"
    ],
    [
        "服务维护预告",
        "Scheduled Maintenance Notice"
    ],
    [
        "维护开始时间",
        "Maintenance Start"
    ],
    [
        "计划维护时间",
        "Scheduled Start"
    ],
    [
        "预计恢复时间",
        "Estimated Recovery"
    ],
    [
        "✓ 已自动向服务端回传确认",
        "✓ Auto-acknowledged to server"
    ],
    [
        "服务端重启维护中，恢复后自动重连",
        "Server rebooting for maintenance; auto-reconnecting upon recovery"
    ],
    [
        "正在向服务端同步确认状态…",
        "Syncing acknowledgment with server…"
    ],
    [
        "页面功能",
        "Page Sections"
    ],
    [
        "市场与持仓总览",
        "Market & Portfolio Overview"
    ],
    [
        "正在载入本地分析数据…",
        "Loading local analytics…"
    ],
    [
        "已连接远端数据后端，实时按需获取最新行情、事件预测与研究资料。",
        "Connected to remote Data Backend — streaming live quotes, event predictions, and research data on demand."
    ],
    [
        "远端数据后端暂不可达（正在使用本机缓存数据，后台将自动重连）。",
        "Remote Data Backend unreachable (using local cache; auto-reconnecting in background)."
    ],
    [
        "页面同步",
        "Synced"
    ],
    [
        "页面从本地数据库实时同步的时间（每 2 秒自动刷新）；各标的来源时间见行情栏",
        "Live sync time from local database (refreshes every 2s); per-asset timestamps shown on market tiles"
    ],
    [
        "● LOCAL / 日频",
        "● LOCAL / Daily"
    ],
    [
        "全球市场概览",
        "Global Market Overview"
    ],
    [
        "全市场行情总览与国债收益率监控",
        "Global Market Quotes & Treasury Yield Monitor"
    ],
    [
        "A股",
        "A-Share"
    ],
    [
        "港股",
        "HK"
    ],
    [
        "美股",
        "US"
    ],
    [
        "数字资产",
        "Crypto"
    ],
    [
        "国债收益率",
        "Treasury Yields"
    ],
    [
        "年化 · %",
        "Annual · %"
    ],
    [
        "上证指数",
        "SSE Composite"
    ],
    [
        "深证成指",
        "SZSE Component"
    ],
    [
        "创业板指",
        "ChiNext"
    ],
    [
        "科创50",
        "STAR 50"
    ],
    [
        "北证50",
        "BSE 50"
    ],
    [
        "恒生指数",
        "Hang Seng"
    ],
    [
        "恒生科技",
        "Hang Seng Tech"
    ],
    [
        "道琼斯",
        "Dow Jones"
    ],
    [
        "标普500",
        "S&P 500"
    ],
    [
        "纳斯达克",
        "Nasdaq"
    ],
    [
        "比特币 BTC · USD",
        "Bitcoin BTC · USD"
    ],
    [
        "以太坊 ETH · USD",
        "Ethereum ETH · USD"
    ],
    [
        "比特币 BTC",
        "Bitcoin BTC"
    ],
    [
        "以太坊 ETH",
        "Ethereum ETH"
    ],
    [
        "中国 · 1年",
        "China · 1Y"
    ],
    [
        "中国 · 2年",
        "China · 2Y"
    ],
    [
        "中国 · 5年",
        "China · 5Y"
    ],
    [
        "中国 · 10年",
        "China · 10Y"
    ],
    [
        "中国 · 30年",
        "China · 30Y"
    ],
    [
        "美国 · 1年",
        "US · 1Y"
    ],
    [
        "美国 · 2年",
        "US · 2Y"
    ],
    [
        "美国 · 5年",
        "US · 5Y"
    ],
    [
        "美国 · 10年",
        "US · 10Y"
    ],
    [
        "美国 · 30年",
        "US · 30Y"
    ],
    [
        "东财量化",
        "EmQuant"
    ],
    [
        "东方财富",
        "EastMoney"
    ],
    [
        "新浪",
        "Sina"
    ],
    [
        "腾讯",
        "Tencent"
    ],
    [
        "中债",
        "ChinaBond"
    ],
    [
        "美国财政部",
        "US Treasury"
    ],
    [
        "休市",
        "Closed"
    ],
    [
        "交易中",
        "Open"
    ],
    [
        "已收盘",
        "Closed"
    ],
    [
        "24小时交易",
        "24h Trading"
    ],
    [
        "待更新",
        "Pending"
    ],
    [
        "待行情",
        "Pending Quote"
    ],
    [
        "待同步",
        "Syncing"
    ],
    [
        "无持仓",
        "No Positions"
    ],
    [
        "无持仓标的",
        "No Positions"
    ],
    [
        "当前无持仓标的",
        "No current positions"
    ],
    [
        "当前空仓待命",
        "No active positions (standing by)"
    ],
    [
        "持仓市值",
        "Portfolio Value"
    ],
    [
        "浮动盈亏",
        "Unrealized PnL"
    ],
    [
        "数据源最近记录",
        "Data Source Health"
    ],
    [
        "最近正常 / 已启用",
        "Healthy / Enabled"
    ],
    [
        "查看来源与时间",
        "View sources & timestamps"
    ],
    [
        "策略总收益",
        "Strategy Total Return"
    ],
    [
        "前往「策略参考库」选择盯盘策略",
        "Select Auto-Watch Strategy"
    ],
    [
        "➕ 指定新策略进行盯盘",
        "➕ Assign Auto-Watch Strategy"
    ],
    [
        "历史运行记录",
        "Historical Run Logs"
    ],
    [
        "运行中的策略",
        "Running Auto-Watch Strategies"
    ],
    [
        "正在读取…",
        "Loading…"
    ],
    [
        "用户策略累计总收益（含运行中+已归档）",
        "Cumulative Strategy Return (Running + Archived)"
    ],
    [
        "累计综合收益率：",
        "Cumulative Return: "
    ],
    [
        "暂无已归档的策略历史运行记录。当您在下方「运行中的策略」点击「归档」时，系统将停止该策略并卖出全部持有资产，完整运行记录将自动保存在此处。",
        "No archived strategy run logs yet. When you click \"Archive\" on a running strategy below, it stops, liquidates all held assets, and saves the full run log here."
    ],
    [
        "当前暂无运行中的自动盯盘策略（0 / 10）。请前往「",
        "No running auto-watch strategies (0 / 10). Visit \""
    ],
    [
        "当前暂无运行中的自动盯盘策略（0 / 10）。请点击上方「",
        "No running auto-watch strategies (0 / 10). Click \""
    ],
    [
        "回测 → 策略参考库",
        "Backtest → Strategy References"
    ],
    [
        "」选择策略并设定初始资金量启动自动盯盘。",
        "\" to pick a strategy and initial capital to launch auto-watch."
    ],
    [
        "」或前往「",
        "\" or go to \""
    ],
    [
        "」启动自动盯盘。",
        "\" to start auto-watch."
    ],
    [
        "策略名称",
        "Strategy Name"
    ],
    [
        "开始时间",
        "Start Time"
    ],
    [
        "开始时间：",
        "Started: "
    ],
    [
        "归档停止时间",
        "Archived At"
    ],
    [
        "初始资金量",
        "Initial Capital"
    ],
    [
        "清仓结算现金",
        "Liquidation Cash"
    ],
    [
        "实现盈亏 / 收益率",
        "Realized PnL / Return"
    ],
    [
        "清仓卖出全部持有资产明细 (Log)",
        "Liquidation Details (Log)"
    ],
    [
        "已停止策略并卖出全部持有资产",
        "Strategy stopped and all positions liquidated"
    ],
    [
        "⏹ 归档（停止并卖出全部资产）",
        "⏹ Archive (Stop & Liquidate All)"
    ],
    [
        "停止该策略并卖出全部持有资产，转入策略历史运行记录 Log",
        "Stop this strategy, liquidate all positions, and move to Historical Run Logs"
    ],
    [
        "✓ 已完成归档",
        "✓ Archived"
    ],
    [
        "归档失败",
        "Archive failed"
    ],
    [
        "归档操作失败",
        "Archive operation failed"
    ],
    [
        "当前总资产",
        "Total Equity"
    ],
    [
        "可用现金",
        "Available Cash"
    ],
    [
        "累计收益",
        "Total Return"
    ],
    [
        "总收益",
        "Total Return"
    ],
    [
        "波段硬止损：",
        "Hard Stop-Loss: "
    ],
    [
        "盯盘频率：",
        "Watch Interval: "
    ],
    [
        "实时 5 秒级盯盘",
        "Real-Time 5s Auto-Watch"
    ],
    [
        "实时盯盘",
        "Real-Time Auto-Watch"
    ],
    [
        "实时盯盘快照",
        "Real-Time Watch Snapshot"
    ],
    [
        "通知渠道：",
        "Channels: "
    ],
    [
        "飞书 + 微信 + 邮件",
        "Feishu + WeChat + Email"
    ],
    [
        "飞书 + 微信 + 邮箱",
        "Feishu + WeChat + Email"
    ],
    [
        "等待生成净值点",
        "Waiting for NAV points"
    ],
    [
        "策略净值曲线",
        "Strategy NAV Curve"
    ],
    [
        "持有资产标的",
        "Asset"
    ],
    [
        "持仓数量",
        "Quantity"
    ],
    [
        "成本价",
        "Cost Price"
    ],
    [
        "成本",
        "Cost"
    ],
    [
        "最新价",
        "Last Price"
    ],
    [
        "风控纪律线",
        "Risk Discipline"
    ],
    [
        "当前收益与持仓",
        "Returns & Positions"
    ],
    [
        "盯盘风控参数",
        "Watch Risk Parameters"
    ],
    [
        "配置与风控参数",
        "Allocation & Risk Parameters"
    ],
    [
        "默认风控参数",
        "Default Risk Parameters"
    ],
    [
        "持仓标的纪律线",
        "Position Discipline Lines"
    ],
    [
        "A股大盘基准行情（当前无持仓）",
        "A-Share Benchmark (No Positions)"
    ],
    [
        "真实持仓",
        "Live Portfolio"
    ],
    [
        "当前持仓",
        "Current Portfolio"
    ],
    [
        "当前持仓详情",
        "Current Portfolio Details"
    ],
    [
        "上证大盘 (000001.SH) K 线走势",
        "SSE Composite (000001.SH) Candlestick"
    ],
    [
        "管理持仓",
        "Manage Portfolio"
    ],
    [
        "当前收益",
        "Returns"
    ],
    [
        "总市值（K线图）",
        "Total Equity (K-Line)"
    ],
    [
        "纪律线与图表",
        "Discipline & Chart"
    ],
    [
        "持仓风控",
        "Position Risk"
    ],
    [
        "查看持仓风控",
        "Inspect Position Risk"
    ],
    [
        "上证指数日K与多周期走势",
        "SSE Composite Multi-Period Chart"
    ],
    [
        "分析标的",
        "Target"
    ],
    [
        "选择分析标的",
        "Select Target Symbol"
    ],
    [
        "图表周期",
        "Chart Timeframe"
    ],
    [
        "分时",
        "Intraday"
    ],
    [
        "5日",
        "5D"
    ],
    [
        "五日",
        "5D"
    ],
    [
        "1分钟",
        "1m"
    ],
    [
        "5分钟",
        "5m"
    ],
    [
        "15分钟",
        "15m"
    ],
    [
        "30分钟",
        "30m"
    ],
    [
        "60分钟",
        "60m"
    ],
    [
        "120分钟",
        "120m"
    ],
    [
        "日K",
        "1D"
    ],
    [
        "日K（旧后台）",
        "1D (Legacy)"
    ],
    [
        "周K",
        "1W"
    ],
    [
        "月K",
        "1M"
    ],
    [
        "季K",
        "1Q"
    ],
    [
        "年K",
        "1Y"
    ],
    [
        "刷新分析数据",
        "Refresh Analytics"
    ],
    [
        "债基分析",
        "Bond Fund Look-Through"
    ],
    [
        "债基风险与底层资产穿透",
        "Bond Fund Risk & Underlying Look-Through"
    ],
    [
        "A股ETF三风格组合研究",
        "A-Share ETF 3-Style Portfolio Research"
    ],
    [
        "A股个股综合选股排名",
        "A-Share Stock Composite Ranking"
    ],
    [
        "回测参数配置",
        "Backtest Parameters"
    ],
    [
        "适应窗口",
        "Fit View"
    ],
    [
        "重置视图",
        "Reset View"
    ],
    [
        "北京时间",
        "CST"
    ],
    [
        "数据更新",
        "Data Updates"
    ],
    [
        "更新记录",
        "Update History"
    ],
    [
        "K线 / 收盘价",
        "Candles / Close"
    ],
    [
        "成本线",
        "Cost Basis"
    ],
    [
        "持仓成本线",
        "Cost Basis Line"
    ],
    [
        "止损红线",
        "Stop-Loss"
    ],
    [
        "止损",
        "Stop-Loss"
    ],
    [
        "止损价",
        "Stop-Loss"
    ],
    [
        "移动止损",
        "Trailing Stop"
    ],
    [
        "移动止损价",
        "Trailing Stop"
    ],
    [
        "止盈线",
        "Take-Profit"
    ],
    [
        "止盈",
        "Take-Profit"
    ],
    [
        "止盈价",
        "Take-Profit"
    ],
    [
        "止盈目标线",
        "Take-Profit Target"
    ],
    [
        "绿线研究价",
        "Buy-Watch Price"
    ],
    [
        "绿线研究区",
        "Buy-Watch Zone"
    ],
    [
        "卖出红线复核",
        "Stop-Loss Review"
    ],
    [
        "止盈复核",
        "Take-Profit Review"
    ],
    [
        "纪律区间内",
        "Within Discipline Band"
    ],
    [
        "行情观察",
        "Market Watch"
    ],
    [
        "非持仓标的，仅展示行情",
        "Not in portfolio — displaying market quote only"
    ],
    [
        "该标的不在当前持仓中，因此不生成成本、止盈或止损纪律线。",
        "This symbol is not in your current portfolio; cost, take-profit, and stop-loss lines are not generated."
    ],
    [
        "该标的行情缺失，暂不计算纪律线",
        "Quote unavailable for this symbol; discipline lines skipped"
    ],
    [
        "当前持仓或行情尚未核验，不生成纪律建议。",
        "Portfolio or quote not yet verified; no discipline advice generated."
    ],
    [
        "持仓快照待同步；暂不显示旧纪律线。",
        "Portfolio snapshot syncing; old discipline lines hidden."
    ],
    [
        "持仓已保存，正在从本地数据库同步总览；旧纪律线暂不使用。",
        "Portfolio saved; syncing overview from local database."
    ],
    [
        "持仓已刷新。",
        "Portfolio refreshed."
    ],
    [
        "真实持仓已同步；与总览共用本地行情、持仓和研报",
        "Live portfolio synced; shares local quotes, holdings, and reports with Overview"
    ],
    [
        "持仓接口响应不完整，未替换为推测账户",
        "Incomplete portfolio response; kept previous verified state"
    ],
    [
        "持仓汇总响应不完整，未知估值不能当作零",
        "Incomplete portfolio summary; unknown valuation cannot be treated as zero"
    ],
    [
        "数量、成本或价格无效",
        "Invalid quantity, cost, or price"
    ],
    [
        "缺少对应行情记录",
        "Missing quote record"
    ],
    [
        "行情响应不完整",
        "Incomplete market response"
    ],
    [
        "价格趋势和纪律线",
        "Price Trend & Discipline Lines"
    ],
    [
        "鼠标滚轮缩放横轴 · 按住左键拖动 · 悬停查看涨跌/OHLC/换手/量额/区间涨幅 · 右侧筹码分布为量价估算",
        "Scroll to zoom · Drag to pan · Hover for OHLC / turnover / volume · Right bar shows volume profile"
    ],
    [
        "涨跌幅",
        "Chg"
    ],
    [
        "开",
        "O"
    ],
    [
        "高",
        "H"
    ],
    [
        "低",
        "L"
    ],
    [
        "换",
        "Turn"
    ],
    [
        "量",
        "Vol"
    ],
    [
        "额",
        "Amt"
    ],
    [
        "至今涨幅",
        "Cum"
    ],
    [
        "点位",
        "Index"
    ],
    [
        "成交额 · 暂无可靠数据",
        "Turnover · No reliable data"
    ],
    [
        "筹码分布",
        "Volume Profile"
    ],
    [
        "筹码分布（量价估算）",
        "Volume Profile (Vol-Weighted)"
    ],
    [
        "筹码分布（价格驻留）",
        "Volume Profile (Price Dwell)"
    ],
    [
        "70%集中度",
        "70% Concentration"
    ],
    [
        "90%集中度",
        "90% Concentration"
    ],
    [
        "筹码密集度",
        "Chip Concentration"
    ],
    [
        "获利盘比例",
        "Profit Ratio"
    ],
    [
        "全域筹码分布",
        "Full Volume Profile"
    ],
    [
        "该周期暂无本地数据，请先刷新该标的。",
        "No local bars for this timeframe; please refresh this symbol."
    ],
    [
        "图表接口响应不完整：缺少 periods/series，请重启本地后台",
        "Incomplete chart API response: missing periods/series"
    ],
    [
        "当前后台不支持此接口，请重启项目服务",
        "Endpoint not supported by running backend; please restart service"
    ],
    [
        "标的",
        "Symbol"
    ],
    [
        "份额",
        "Shares"
    ],
    [
        "数量",
        "Qty"
    ],
    [
        "市值",
        "Market Value"
    ],
    [
        "盈亏",
        "PnL"
    ],
    [
        "纪律",
        "Discipline"
    ],
    [
        "状态",
        "Status"
    ],
    [
        "重新执行纪律检查",
        "Re-run Discipline Check"
    ],
    [
        "持仓收益明细",
        "Position Breakdown"
    ],
    [
        "重新载入",
        "Reload"
    ],
    [
        "搜索",
        "Search"
    ],
    [
        "页面搜索",
        "Page Search"
    ],
    [
        "没有匹配结果",
        "No matching results"
    ],
    [
        "关闭",
        "Close"
    ],
    [
        "取消",
        "Cancel"
    ],
    [
        "启用",
        "Enable"
    ],
    [
        "全部",
        "All"
    ],
    [
        "或",
        "or"
    ],
    [
        "元",
        "CNY"
    ],
    [
        "未知",
        "Unknown"
    ],
    [
        "无",
        "None"
    ],
    [
        "暂缺",
        "N/A"
    ],
    [
        "未设置",
        "Not Set"
    ],
    [
        "未记录",
        "Unrecorded"
    ],
    [
        "未运行",
        "Not Run"
    ],
    [
        "进行中",
        "In Progress"
    ],
    [
        "● 处理中",
        "● Processing"
    ],
    [
        "极高",
        "Very High"
    ],
    [
        "中",
        "Med"
    ],
    [
        "轻度",
        "Low"
    ],
    [
        "自选更新",
        "Watchlist Sync"
    ],
    [
        "数据更新频率",
        "Data Update Frequency"
    ],
    [
        "设置①：数据更新频率",
        "Settings 1: Data Update Frequency"
    ],
    [
        "正在请求数据后端纳入标的并同步近 3 年多周期数据…",
        "Requesting Data Backend to onboard symbol and sync 3-year multi-timeframe data…"
    ],
    [
        "✓ 已纳入数据后端支持，日频近 3 年数据已就绪，多周期分钟线正在后台补全",
        "✓ Onboarded to Data Backend — 3-year daily data ready; multi-interval minute bars backfilling in background"
    ],
    [
        "✓ 已加入研究池，近 3 年数据已同步就绪",
        "✓ Added to Research Universe — 3-year data ready"
    ],
    [
        "数据后端连接",
        "Data Backend Connection"
    ],
    [
        "正在读取连接状态…",
        "Checking connection…"
    ],
    [
        "通过 API 读取行情、文章和 Skill，并调用模型服务。",
        "Fetches market bars, research articles, Skills, and model invocations via the Data Backend API."
    ],
    [
        "外观与图表",
        "Appearance & Language"
    ],
    [
        "设置分类",
        "Settings Categories"
    ],
    [
        "界面主题",
        "Theme"
    ],
    [
        "主题",
        "Theme"
    ],
    [
        "浅蓝 · Light",
        "Light · Blue"
    ],
    [
        "Light · 浅蓝",
        "Light · Blue"
    ],
    [
        "浅蓝底色与白色内容卡片",
        "Light blue background with clean white cards"
    ],
    [
        "黑色 · Dark",
        "Dark"
    ],
    [
        "Dark · 黑色",
        "Dark"
    ],
    [
        "黑色底色与高对比文字",
        "Dark slate background with high-contrast text"
    ],
    [
        "立即生效，自动保存到当前浏览器。",
        "Applies immediately and saves automatically."
    ],
    [
        "涨跌配色",
        "Price Color Convention"
    ],
    [
        "涨跌颜色",
        "Price Color"
    ],
    [
        "红涨绿跌",
        "Red Up / Green Down"
    ],
    [
        "绿涨红跌",
        "Green Up / Red Down"
    ],
    [
        "应用于总览的价格图、指标与涨跌数值。自动保存到当前浏览器。",
        "Applied to overview charts, metrics, and PnL badges."
    ],
    [
        "图表操作",
        "Chart Controls"
    ],
    [
        "滚轮缩放时间轴，按住鼠标左键拖动，悬停查看对应时点数据。周期切换仍在图表工具栏。",
        "Scroll to zoom timeline, drag left mouse button to pan, hover for point-in-time metrics."
    ],
    [
        "界面语言 / Language",
        "Language / 界面语言"
    ],
    [
        "语言",
        "Language"
    ],
    [
        "简体中文",
        "简体中文 (Chinese)"
    ],
    [
        "伴随式微投教胶囊",
        "Inline Micro-Education Capsules"
    ],
    [
        "伴随式微投教胶囊显示设置",
        "Inline Micro-Education Capsule Visibility"
    ],
    [
        "伴随式微投教胶囊无限次解析",
        "Unlimited Inline Micro-Education Capsule Insights"
    ],
    [
        "恢复全部胶囊",
        "Restore All Capsules"
    ],
    [
        "已恢复全部伴随式微投教胶囊显示",
        "Restored all inline micro-education capsules"
    ],
    [
        "无（全部正常显示）",
        "None hidden (all capsules visible)"
    ],
    [
        "🚫 不再显示",
        "🚫 Hide Capsule"
    ],
    [
        "💬 问问Agent",
        "💬 Ask Agent"
    ],
    [
        "信源",
        "Source"
    ],
    [
        "信源分类",
        "Source Categories"
    ],
    [
        "信源管理",
        "Source Management"
    ],
    [
        "按数据类型查看信源",
        "Filter Sources by Category"
    ],
    [
        "正在读取信源…",
        "Loading data sources…"
    ],
    [
        "自选信源",
        "Subscribed Sources"
    ],
    [
        "其他信源",
        "Other Sources"
    ],
    [
        "其他资料",
        "Other Materials"
    ],
    [
        "尚未归入上述类型的信源",
        "Sources not categorized above"
    ],
    [
        "尚未加入信源。",
        "No subscribed sources yet."
    ],
    [
        "全部已加入。",
        "All sources subscribed."
    ],
    [
        "暂无此类信源。",
        "No sources in this category."
    ],
    [
        "同步远程数据缓存",
        "Sync Remote Data Cache"
    ],
    [
        "更新境内信源",
        "Refresh Domestic Sources"
    ],
    [
        "更新境外信源",
        "Refresh Overseas Sources"
    ],
    [
        "境内",
        "Domestic"
    ],
    [
        "境外",
        "Overseas"
    ],
    [
        "未标注地区",
        "Unspecified Region"
    ],
    [
        "新闻自动更新：关闭",
        "Auto News Refresh: Off"
    ],
    [
        "已加入下载队列。进度和失败原因见“数据库 → 更新记录”。",
        "Added to download queue. Check \"Database → Update History\" for progress."
    ],
    [
        "已有下载任务运行中，未重复启动。",
        "A download job is already running."
    ],
    [
        "最近调用成功",
        "Last Call Succeeded"
    ],
    [
        "最近调用失败",
        "Last Call Failed"
    ],
    [
        "最近采集成功",
        "Last Scrape Succeeded"
    ],
    [
        "最近采集失败",
        "Last Scrape Failed"
    ],
    [
        "暂无调用记录",
        "No Call History"
    ],
    [
        "最后记录正常",
        "Last Record Healthy"
    ],
    [
        "异常或降级",
        "Degraded / Error"
    ],
    [
        "已停用",
        "Retired"
    ],
    [
        "未接入",
        "Not Connected"
    ],
    [
        "请求延迟",
        "Latency"
    ],
    [
        "<br>最近调用失败；详情见信源分类",
        "<br>Recent call failed; see Source Categories"
    ],
    [
        "价格数据",
        "Market Price Feeds"
    ],
    [
        "信息源（新闻/研报/视频）",
        "Information Feeds (News / Reports / Video)"
    ],
    [
        "宏观与固收",
        "Macro & Fixed Income"
    ],
    [
        "只读行情桥",
        "Read-Only Quote Bridge"
    ],
    [
        "免费行情",
        "Free Market Feed"
    ],
    [
        "财经资料库",
        "Finance Library"
    ],
    [
        "新建研究产物",
        "New Research Note"
    ],
    [
        "输入代码、名称、事实、观点或概念",
        "Enter symbol, name, fact, thesis, or concept"
    ],
    [
        "语义匹配",
        "Semantic Match"
    ],
    [
        "严格匹配",
        "Exact Match"
    ],
    [
        "ETF 研究",
        "ETF Research"
    ],
    [
        "因子回测",
        "Factor Eval"
    ],
    [
        "策略回测",
        "Strategy Backtest"
    ],
    [
        "Skill 回测",
        "Skill Backtest"
    ],
    [
        "因子Skill回测",
        "Factor Skill Backtest"
    ],
    [
        "数据分析方法Skill回测",
        "Data Analysis Skill Backtest"
    ],
    [
        "策略参考库",
        "Strategy References"
    ],
    [
        "因子 · 因子回测",
        "Factor · Factor Evaluation"
    ],
    [
        "策略 · 策略回测",
        "Strategy · Strategy Backtest"
    ],
    [
        "策略 Skill · Skill 回测",
        "Strategy Skill · Skill Backtest"
    ],
    [
        "策略Skill · Skill 回测",
        "Strategy Skill · Skill Backtest"
    ],
    [
        "因子 Skill · 因子Skill回测",
        "Factor Skill · Factor Skill Backtest"
    ],
    [
        "因子Skill · 因子Skill回测",
        "Factor Skill · Factor Skill Backtest"
    ],
    [
        "数据分析方法 Skill · 数据分析方法Skill回测",
        "Data Analysis Skill · Data Analysis Skill Backtest"
    ],
    [
        "数据分析方法Skill · 数据分析方法Skill回测",
        "Data Analysis Skill · Data Analysis Skill Backtest"
    ],
    [
        "通用诊断异构 Skill · 数据分析方法Skill回测",
        "Diagnostic Skill · Data Analysis Skill Backtest"
    ],
    [
        "异构 Skill",
        "Heterogeneous Skill"
    ],
    [
        "异构 Skill 标识与路径",
        "Skill ID & Relative Path"
    ],
    [
        "内置因子",
        "Built-in Factor"
    ],
    [
        "趋势因子",
        "Trend Factor"
    ],
    [
        "20日动量",
        "20D Momentum"
    ],
    [
        "双均线",
        "Dual MA Crossover"
    ],
    [
        "均值反转",
        "Mean Reversion"
    ],
    [
        "通道突破",
        "Channel Breakout"
    ],
    [
        "多因子合成",
        "Multi-Factor Synthesis"
    ],
    [
        "经典策略模板",
        "Classic Strategy Template"
    ],
    [
        "经典趋势策略",
        "Classic Trend Strategy"
    ],
    [
        "波段趋势策略",
        "Swing Trend Strategy"
    ],
    [
        "震荡市策略",
        "Range-Bound Strategy"
    ],
    [
        "可另写自定义因子公式",
        "Custom factor formula supported"
    ],
    [
        "核心量化公式 / 信号定义",
        "Core Quant Formula / Signal Definition"
    ],
    [
        "分析函数有效性预检",
        "Analysis Function Validity Pre-Check"
    ],
    [
        "横截面因子预检指标",
        "Cross-Sectional Factor Pre-Check Metrics"
    ],
    [
        "预检基准表现（2025）",
        "Pre-Check Benchmark Performance (2025)"
    ],
    [
        "计算IC、Rank IC与无费用前瞻排序示意，不模拟成交。",
        "Computes IC, Rank IC, and zero-cost forward-sort curve (no trade execution simulated)."
    ],
    [
        "无费用前瞻排序示意曲线，不是可成交模拟盘",
        "Zero-cost forward-sort illustrative curve (not an executable paper account)"
    ],
    [
        "无费用买入持有参考",
        "Zero-Cost Buy & Hold Benchmark"
    ],
    [
        "前瞻排序示意曲线",
        "Forward-Sort Illustrative Curve"
    ],
    [
        "前瞻收益排序，未扣费用。",
        "Forward return sort before transaction costs."
    ],
    [
        "示意累计变化",
        "Illustrative Cumulative Change"
    ],
    [
        "实验性单标的 · 前复权价格近似",
        "Experimental Single-Asset · Forward-Adjusted Approx."
    ],
    [
        "实验性单标的回测净值",
        "Experimental Single-Asset Backtest NAV"
    ],
    [
        "研究净值曲线",
        "Research NAV Curve"
    ],
    [
        "可缩放拖动的收益曲线",
        "Zoomable & Pannable Return Curve"
    ],
    [
        "收益曲线：滚轮缩放、左键拖动、双击恢复全图",
        "Return Curve: Scroll to zoom, drag to pan, double-click to reset"
    ],
    [
        "暂无已保存曲线，请运行后查看",
        "No saved curve yet — run backtest to view"
    ],
    [
        "<p>暂无曲线数据</p>",
        "<p>No curve data available</p>"
    ],
    [
        "曲线含缺失或无效数值，未连接为净值走势",
        "Curve contains missing/invalid values; not connected as NAV series"
    ],
    [
        "仅有1个真实数据点，无法绘制走势",
        "Only 1 data point available; cannot plot trend"
    ],
    [
        "评估已完成，但有效前瞻标签不足，不能绘制完整累计走势。",
        "Evaluation complete, but insufficient forward labels to plot cumulative curve."
    ],
    [
        "点击评估后，这里显示结果。",
        "Click Evaluate to display results here."
    ],
    [
        "正在读取本地因子回测配置…",
        "Loading local factor backtest configuration…"
    ],
    [
        "载入统一回测配置",
        "Load Unified Backtest Config"
    ],
    [
        "运行本地历史回测",
        "Run Local Historical Backtest"
    ],
    [
        "重新评估",
        "Re-evaluate"
    ],
    [
        "选择标的后运行，结果会留在本卡片内。",
        "Select symbols and run; results stay inside this card."
    ],
    [
        "可回测试验标的池",
        "Backtestable Universe"
    ],
    [
        "无可回测标的",
        "No backtestable symbols"
    ],
    [
        "最近标的",
        "Recent Symbols"
    ],
    [
        "数据区间",
        "Date Range"
    ],
    [
        "本地已入库行情",
        "Local Stored Bars"
    ],
    [
        "本地记录",
        "Local Record"
    ],
    [
        "最近回测已完成",
        "Latest Backtest Completed"
    ],
    [
        "近期已保存回测",
        "Recently Saved Backtests"
    ],
    [
        "历史回测参考记录",
        "Historical Backtest Reference Logs"
    ],
    [
        "预置经典策略与因子历史回测参考记录",
        "Pre-built Classic Strategy & Factor Backtest Reference Logs"
    ],
    [
        "自建策略在下方策略库管理",
        "Custom strategies are managed in the strategy library below"
    ],
    [
        "构建完成可执行",
        "Built & Executable"
    ],
    [
        "已构建：",
        "Built: "
    ],
    [
        "一键构建该观点的skill并回测",
        "One-Click Build Skill & Backtest from Thesis"
    ],
    [
        "因子评估",
        "Factor Evaluation"
    ],
    [
        "因子探讨",
        "Factor Discussion"
    ],
    [
        "因子有效性",
        "Factor Predictive Power"
    ],
    [
        "因子稳定性",
        "Factor Stability"
    ],
    [
        "因子相关性",
        "Factor Correlation"
    ],
    [
        "回测造假排雷",
        "Lookahead & Overfitting Audit"
    ],
    [
        "未来函数",
        "Lookahead Bias"
    ],
    [
        "实盘交易损耗",
        "Execution Friction & Slippage"
    ],
    [
        "夏普比率",
        "Sharpe Ratio"
    ],
    [
        "最大回撤",
        "Max Drawdown"
    ],
    [
        "年化波动",
        "Annual Volatility"
    ],
    [
        "年化波动率",
        "Annualized Volatility"
    ],
    [
        "收益风险比",
        "Return / Risk Ratio"
    ],
    [
        "次日上涨占比",
        "Next-Day Win Rate"
    ],
    [
        "换手率",
        "Turnover Rate"
    ],
    [
        "换手上限",
        "Turnover Cap"
    ],
    [
        "仓位上限",
        "Max Position Weight"
    ],
    [
        "单日损失",
        "Max Daily Loss"
    ],
    [
        "回撤红线",
        "Max Drawdown Limit"
    ],
    [
        "本金与佣金",
        "Capital & Commission"
    ],
    [
        "单边滑点",
        "One-Way Slippage"
    ],
    [
        "其他执行成本",
        "Other Execution Costs"
    ],
    [
        "信号时点",
        "Signal Timing"
    ],
    [
        "下一交易日开盘",
        "Next Trading Day Open"
    ],
    [
        "成交规则",
        "Fill Policy"
    ],
    [
        "执行口径与限制",
        "Execution Basis & Constraints"
    ],
    [
        "查看执行成本、数据来源与限制",
        "View Execution Costs, Data Provenance & Constraints"
    ],
    [
        "读取本地单一来源行情，实际区间与执行限制随结果显示。",
        "Reads single-source local bars; actual range and execution constraints shown with results."
    ],
    [
        "历史回测以当次快照为准。换手、流动性文字规则与压力情景尚未接入经典执行引擎。",
        "Historical backtests reflect point-in-time snapshots. Text liquidity rules and stress scenarios are not yet wired to the classic engine."
    ],
    [
        "没有自动重试。若请求中断，请先检查已保存记录，再决定是否重新运行。",
        "No automatic retry. If interrupted, check saved runs before re-running."
    ],
    [
        "系统 · 未自动重试",
        "System · No Auto-Retry"
    ],
    [
        "尚未评估",
        "Not Yet Evaluated"
    ],
    [
        "在当前小样本中有一定截面区分度",
        "Shows cross-sectional discrimination in current sample"
    ],
    [
        "区分度偏弱，需要扩大样本验证",
        "Weak discrimination; expand sample to verify"
    ],
    [
        "当前样本中几乎没有稳定区分度",
        "Little stable discrimination in current sample"
    ],
    [
        "优点",
        "Strengths"
    ],
    [
        "局限",
        "Limitations"
    ],
    [
        "机制",
        "Mechanism"
    ],
    [
        "研究口径",
        "Research Basis"
    ],
    [
        "执行版本",
        "Engine Version"
    ],
    [
        "执行阶段",
        "Execution Stage"
    ],
    [
        "当次风控快照",
        "Risk Snapshot"
    ],
    [
        "策略当前风控配置",
        "Current Strategy Risk Config"
    ],
    [
        "本金保护纪律",
        "Capital Protection Discipline"
    ],
    [
        "浮盈锁定纪律",
        "Profit Lock-In Discipline"
    ],
    [
        "极端亏损控制",
        "Tail-Loss Control"
    ],
    [
        "持仓盈亏分界",
        "Breakeven Threshold"
    ],
    [
        "止损成本基准",
        "Stop-Loss Cost Basis"
    ],
    [
        "收盘止损",
        "Close Stop-Loss"
    ],
    [
        "收盘止盈",
        "Close Take-Profit"
    ],
    [
        "收盘移动止损",
        "Close Trailing Stop"
    ],
    [
        "引擎账户回撤门槛",
        "Engine Account Drawdown Limit"
    ],
    [
        "引擎单日损失门槛",
        "Engine Daily Loss Limit"
    ],
    [
        "引擎实际成交价与买入费用",
        "Engine Fill Price & Buy Fees"
    ],
    [
        "已接入引擎",
        "Wired to Engine"
    ],
    [
        "未接入执行",
        "Not Wired to Execution"
    ],
    [
        "流动性文字规则",
        "Textual Liquidity Rule"
    ],
    [
        "压力情景",
        "Stress Scenario"
    ],
    [
        "未超过",
        "Within Limit"
    ],
    [
        "已超出",
        "Exceeded"
    ],
    [
        "未知／未检测",
        "Unknown / Unchecked"
    ],
    [
        "复权未记录",
        "Adjustment Unrecorded"
    ],
    [
        "来源未记录",
        "Source Unrecorded"
    ],
    [
        "来源未知",
        "Unknown Source"
    ],
    [
        "时点未知",
        "Unknown Timestamp"
    ],
    [
        "起点未知",
        "Unknown Start"
    ],
    [
        "终点未知",
        "Unknown End"
    ],
    [
        "未改用其他标的代替该证据",
        "Did not substitute another symbol for missing evidence"
    ],
    [
        "旧口径／配置不全，无法与新结果直接比较",
        "Legacy basis / incomplete config — not directly comparable"
    ],
    [
        "未识别的执行口径，无法与新结果直接比较",
        "Unrecognized execution basis — not directly comparable"
    ],
    [
        "<span>（观测）缺少当次回撤或预算快照，无法核对是否越线。</span>",
        "<span>(Observation) Missing drawdown or budget snapshot; cannot verify threshold breach.</span>"
    ],
    [
        "：中位数 p-value",
        ": Median p-value"
    ],
    [
        "：年化收益",
        ": Annualized Return"
    ],
    [
        "｜ 事后真值 F1",
        " | Ex-Post Truth F1"
    ],
    [
        "｜ 半衰期",
        " | Half-Life"
    ],
    [
        "｜ 因果无未来函数",
        " | Causal (No Lookahead)"
    ],
    [
        "｜ 夏普",
        " | Sharpe"
    ],
    [
        "｜ 多空超额",
        " | L/S Alpha"
    ],
    [
        "｜ 最大回撤",
        " | Max DD"
    ],
    [
        "｜ 脏数据抗噪保持度",
        " | Noise Robustness"
    ],
    [
        "（4 大角色异构协同：信号感知 / 反事实错题审计 / 风控否决 / 执行校准）",
        "(4-Role Heterogeneous Collaboration: Signal / Counterfactual Audit / Risk Veto / Execution Calibration)"
    ],
    [
        "主业真实盈利",
        "Core Operating Profit"
    ],
    [
        "财报核心利润",
        "Core Financial Profit"
    ],
    [
        "归母净利润",
        "Net Profit Attributable to Parent"
    ],
    [
        "扣非净利润",
        "Non-GAAP Net Profit"
    ],
    [
        "经营现金流",
        "Operating Cash Flow"
    ],
    [
        "盈利含金量",
        "Earnings Quality"
    ],
    [
        "同业对比",
        "Peer Comparison"
    ],
    [
        "量价结构",
        "Volume-Price Structure"
    ],
    [
        "交投活跃度",
        "Trading Activity"
    ],
    [
        "情绪与抛压",
        "Sentiment & Selling Pressure"
    ],
    [
        "量化阿尔法",
        "Quantitative Alpha"
    ],
    [
        "宏观无风险锚",
        "Macro Risk-Free Anchor"
    ],
    [
        "风险度量",
        "Risk Metrics"
    ],
    [
        "排雷",
        "Risk Red-Flag Audit"
    ],
    [
        "排雷预警",
        "Red-Flag Warning"
    ],
    [
        "综合评分：",
        "Composite Score: "
    ],
    [
        "策略",
        "Strategy"
    ],
    [
        "策略研发",
        "Strategy R&D"
    ],
    [
        "实战心得",
        "Practical Insights"
    ],
    [
        "蒸馏方法",
        "Distillation Method"
    ],
    [
        "回测沙箱",
        "Backtest Sandbox"
    ],
    [
        "解锁经典量化因子与双均线/反转沙箱",
        "Unlock classic quant factors & dual-MA / reversal sandbox"
    ],
    [
        "依据帖子核心逻辑与指标自动路由对应回测沙箱",
        "Automatically routes to the matching backtest sandbox based on post logic"
    ],
    [
        "🔔 指定策略自动盯盘 & 绑定飞书/微信/邮箱极简买卖通知",
        "🔔 Assign Strategy Auto-Watch & Bind Feishu / WeChat / Email Trade Alerts"
    ],
    [
        "📲 极简买卖通知推送（飞书 / 微信 / 邮箱）",
        "📲 Minimalist Buy/Sell Alerts (Feishu / WeChat / Email)"
    ],
    [
        "🔗 绑定飞书/微信/邮箱",
        "🔗 Bind Feishu / WeChat / Email"
    ],
    [
        "绑定买入 / 卖出极简通知接收渠道（支持多选）",
        "Bind Buy / Sell Alert Channels (multi-select)"
    ],
    [
        "立即启动盯盘并绑定通知渠道",
        "Start Auto-Watch & Bind Alert Channels"
    ],
    [
        "保存渠道绑定并推送极简测试通知",
        "Save Channel Bindings & Send Test Alert"
    ],
    [
        "已绑定通知渠道：",
        "Bound Alert Channels: "
    ],
    [
        "持仓成本线、止盈止损红线自动盯盘",
        "Automated watch on cost basis, take-profit, and stop-loss lines"
    ],
    [
        "💡 极简买卖通知原则：",
        "💡 Minimalist Trade Alert Principle:"
    ],
    [
        "调仓换股与做T本质均为买卖，系统统一转化为极简【买入】/【卖出】指令发送给用户",
        "Rebalancing and intraday T+0 trades are unified into concise [BUY] / [SELL] instructions"
    ],
    [
        "调仓换股和日内做T本质上都是买入与卖出，系统全部统一转化为极简的",
        "Rebalancing and intraday T+0 trades are unified into concise"
    ],
    [
        "单行指令推送至您的飞书、微信与邮箱，绝不发送冗长废话！",
        "single-line alerts pushed to your Feishu, WeChat, and Email!"
    ],
    [
        "🟢 触发【买入】通知",
        "🟢 Trigger [BUY] Alert"
    ],
    [
        "🔴 触发【卖出】通知",
        "🔴 Trigger [SELL] Alert"
    ],
    [
        "【买入】",
        "[BUY]"
    ],
    [
        "【卖出】",
        "[SELL]"
    ],
    [
        "买入",
        "Buy"
    ],
    [
        "卖出",
        "Sell"
    ],
    [
        "发送盯盘简报邮件",
        "Send Watch Briefing Email"
    ],
    [
        "生成实时盯盘简报并通过加密 SMTP 发送到收件箱",
        "Generate real-time watch briefing and send via encrypted SMTP"
    ],
    [
        "盯盘通知设置",
        "Watch Alert Settings"
    ],
    [
        "暂无通知记录",
        "No notification logs yet"
    ],
    [
        "通知触发失败",
        "Notification trigger failed"
    ],
    [
        "事件预测（多角色情景推演）",
        "Event Prediction & Multi-Role Simulation"
    ],
    [
        "当前事件预测图",
        "Event Graph"
    ],
    [
        "选择节点查看属性",
        "Select a node to inspect"
    ],
    [
        "正在读取事件预测图…",
        "Loading event prediction graph…"
    ],
    [
        "图谱读取失败",
        "Failed to load graph"
    ],
    [
        "暂无事件预测图",
        "No event graphs available"
    ],
    [
        "核心结局与全因果链",
        "Core Outcomes & Causal Chain"
    ],
    [
        "含全部原文主张全图",
        "Full Graph w/ Claims"
    ],
    [
        "无过滤全图",
        "Unfiltered Full Graph"
    ],
    [
        "请选择节点",
        "Select a node"
    ],
    [
        "点击图上节点或使用此列表查看完整名称、引用和属性。",
        "Click any node on the canvas or choose from the list to inspect details."
    ],
    [
        "查看本信源关联节点",
        "View Linked Nodes for Source"
    ],
    [
        "核心内容与推演逻辑",
        "Core Content & Reasoning"
    ],
    [
        "触发前提条件",
        "Trigger Conditions"
    ],
    [
        "价格预估与多维传导方向",
        "Price Estimate & Market Impacts"
    ],
    [
        "上下游与跨市场传导",
        "Supply-Chain & Cross-Market Transmission"
    ],
    [
        "关联资产与指标映射",
        "Linked Assets & Indicator Mapping"
    ],
    [
        "推翻与失效边界",
        "Invalidation Boundary"
    ],
    [
        "查看引用原文 ↗",
        "Open Original Source ↗"
    ],
    [
        "原文证据摘录",
        "Original Source Excerpt"
    ],
    [
        "来源正文暂不可读，请打开引用原文。",
        "Source text unavailable locally; please open original link."
    ],
    [
        "当前正文已更新。图中主张仍引用分析时的旧快照，待重新复核。",
        "Article text updated. Graph claims still reference earlier snapshot pending review."
    ],
    [
        "节点类型",
        "Node Type"
    ],
    [
        "观测时间",
        "Observed At"
    ],
    [
        "关系库引用",
        "Relational Ref"
    ],
    [
        "查看原始节点属性 JSON",
        "View Raw Node Properties JSON"
    ],
    [
        "核心事件",
        "Core Event"
    ],
    [
        "演进阶段 / 事件",
        "Evolution Stage / Event"
    ],
    [
        "研究节点",
        "Research Node"
    ],
    [
        "研究问题",
        "Research Question"
    ],
    [
        "研究对话",
        "Research Dialogue"
    ],
    [
        "预测基线",
        "Forecast Baseline"
    ],
    [
        "分阶段预测",
        "Staged Forecast"
    ],
    [
        "条件组合触发分支",
        "Conditional Trigger Branch"
    ],
    [
        "分支推演结局",
        "Branch Scenario Outcome"
    ],
    [
        "多维组合终局与预测",
        "Multi-Dimensional Endgame & Forecast"
    ],
    [
        "核心驱动因子",
        "Core Drivers"
    ],
    [
        "核心影响维度一",
        "Impact Dimension 1"
    ],
    [
        "核心影响维度二",
        "Impact Dimension 2"
    ],
    [
        "核心影响维度三",
        "Impact Dimension 3"
    ],
    [
        "维度一·红色分支结局",
        "Dim 1 · Red Branch Outcome"
    ],
    [
        "维度二·橙色分支结局",
        "Dim 2 · Orange Branch Outcome"
    ],
    [
        "维度三·青蓝分支结局",
        "Dim 3 · Cyan Branch Outcome"
    ],
    [
        "多角色情景推演",
        "Multi-Role Scenario Simulation"
    ],
    [
        "查看 11 个博弈角色设定",
        "View 11 Simulation Roles"
    ],
    [
        "＋ 新建自定义情景推演",
        "+ New Custom Scenario"
    ],
    [
        "自定义情景或政策冲击假设",
        "Custom Scenario / Policy Shock Hypothesis"
    ],
    [
        "输入新的宏观、地缘或行业冲击假设，触发11角色多轮推演…",
        "Enter a macro, geopolitical, or sector shock hypothesis to trigger an 11-role simulation…"
    ],
    [
        "轮数",
        "Rounds"
    ],
    [
        "查看调用上限",
        "Preview Cost"
    ],
    [
        "· 本次费用估计上界 ¥",
        "· Est. cost ceiling ¥"
    ],
    [
        "运行推演",
        "Run Simulation"
    ],
    [
        "按工作流配置模型执行",
        "Uses configured workflow model routing"
    ],
    [
        "在画布展示角色博弈拓扑",
        "Show Role Topology on Canvas"
    ],
    [
        "在画布展示事件预测图",
        "Show Event Graph on Canvas"
    ],
    [
        "停止后续调用",
        "Stop Remaining Calls"
    ],
    [
        "多角色博弈核心结论",
        "Core Simulation Conclusions"
    ],
    [
        "推演汇总章节",
        "Simulation Summary Sections"
    ],
    [
        "角色博弈发言",
        "Role Simulation Turns"
    ],
    [
        "切换多角色推演记录",
        "Switch Simulation Run"
    ],
    [
        "重新生成报告（保留角色发言）",
        "Regenerate Report (Keep Role Turns)"
    ],
    [
        "所有定量事实均自动校验 [编号] 引用。",
        "All quantitative facts are automatically cross-checked against [ID] citations."
    ],
    [
        "编号",
        "ID"
    ],
    [
        "事件研究工作流配置",
        "Event Research Workflow Config"
    ],
    [
        "事件图工作流",
        "Event Graph Workflows"
    ],
    [
        "旧版后台不包含事件图观测 API，请重启后台。",
        "Running backend lacks Event Graph API; please restart backend."
    ],
    [
        "新建会话",
        "+ New Chat"
    ],
    [
        "新建对话",
        "+ New Chat"
    ],
    [
        "新会话",
        "New Chat"
    ],
    [
        "＋ 新会话",
        "+ New Chat"
    ],
    [
        "投研对话",
        "Research Chat"
    ],
    [
        "会话操作",
        "Session Actions"
    ],
    [
        "归档会话",
        "Archive"
    ],
    [
        "取消归档",
        "Unarchive"
    ],
    [
        "删除会话",
        "Delete"
    ],
    [
        "删除会话失败",
        "Failed to delete session"
    ],
    [
        "已归档会话",
        "Archived Sessions"
    ],
    [
        "暂无归档会话",
        "No archived sessions"
    ],
    [
        "暂无活动会话",
        "No active sessions"
    ],
    [
        "当前聊天正在回复，完成后再打开指定会话。",
        "Wait for the current response to complete before switching sessions."
    ],
    [
        "尽管问，带我去任何地方",
        "Ask anything — let's explore"
    ],
    [
        "当前工作区",
        "Current Workspace"
    ],
    [
        "当前 Agent 模式",
        "Current Agent Mode"
    ],
    [
        "选择 Agent 模式",
        "Select Agent Mode"
    ],
    [
        "极简模式",
        "Minimal Mode"
    ],
    [
        "仅加载最小集基础工具，不挂载复杂盯盘与外发插件。",
        "Loads minimal core tools without complex watch or outbound plugins."
    ],
    [
        "只提供基础检索工具，适合快速问答，或测试和对比模型本身的表现。",
        "Provides basic retrieval tools for quick Q&A or model benchmarking."
    ],
    [
        "标准模式",
        "Standard Mode"
    ],
    [
        "适合日常个股、行业 ETF、债基基本面拆解与宏观政策研判。",
        "Ideal for daily stock, sector ETF, bond fund look-through, and macro analysis."
    ],
    [
        "创造模式",
        "Creator Mode"
    ],
    [
        "可通过对话设计、定制和调试新的投研 Skill 与自动化监控流程。",
        "Design, customize, and debug new research Skills and automated watch workflows via chat."
    ],
    [
        "dsh-superagent 主 Session",
        "dsh-superagent Primary Session"
    ],
    [
        "切换 dsh-superagent 主 Session",
        "Switch to dsh-superagent Primary Session"
    ],
    [
        "启用主从 Session 架构协同投研、后台盯盘与邮件通知",
        "Enable master/worker Session architecture for research, background watch & email alerts"
    ],
    [
        "可直接下达「帮我盯盘自选股与中债利差，发现异动立刻发邮件提醒我」等复合指令。",
        "Supports compound instructions like \"Watch my symbols and ChinaBond spreads and email me on anomalies\"."
    ],
    [
        "dsh-superagent 执行器",
        "dsh-superagent Executor"
    ],
    [
        "切换 dsh-superagent 执行器",
        "Switch to dsh-superagent Executor"
    ],
    [
        "启用精简高频执行器 Session，专注 2s 盯盘与即时告警投递",
        "Enable streamlined high-frequency executor Session for 2s watch & instant alerts"
    ],
    [
        "适合跨多只标的批量扫描实时涨跌幅、中债 1Y/10Y 利差与三类投资标的排名。",
        "Built for batch scanning real-time quotes, 1Y/10Y yield spreads, and multi-asset rankings."
    ],
    [
        "PTC 模式",
        "PTC Mode"
    ],
    [
        "切换 PTC 编程工具调用模式",
        "Toggle Programmatic Tool Calling (PTC) Mode"
    ],
    [
        "DSH 快捷指令",
        "DSH Quick Commands"
    ],
    [
        "快捷指令与技能",
        "Quick Commands & Skills"
    ],
    [
        "添加文件或执行命令",
        "Attach file or run command"
    ],
    [
        "选择 Agent 拥有的权限",
        "Select Agent Permissions"
    ],
    [
        "选择 Agent 权限预设",
        "Select Permission Preset"
    ],
    [
        "仅可查看",
        "Read-Only"
    ],
    [
        "Agent 可以查看文件、行情与研究资料，不能修改工作区或外发邮件",
        "Agent can read files, quotes, and research data, but cannot modify workspace or send emails"
    ],
    [
        "工作区内修改",
        "Workspace Edit"
    ],
    [
        "Agent 可以在工作区内执行研究、实时盯盘与经确认的邮件提醒",
        "Agent can run research, live watch, and confirmed email alerts within the workspace"
    ],
    [
        "自动审查",
        "Auto-Approve"
    ],
    [
        "实验功能：由分类器自动审查工具操作，自动放行常规盯盘与检索命令",
        "Experimental: classifier auto-reviews tool calls and approves routine watch/retrieval commands"
    ],
    [
        "完全权限",
        "Full Access"
    ],
    [
        "Agent 无需确认即可调用全部盯盘、CLI、PTC 脚本与邮件发送能力",
        "Agent can invoke all watch, CLI, PTC scripts, and email alerts without confirmation"
    ],
    [
        "确认启用完全权限？",
        "Confirm enabling Full Access?"
    ],
    [
        "确认启用自动审查（实验）？",
        "Confirm enabling Auto-Approve (Experimental)?"
    ],
    [
        "确认启用高权限模式？",
        "Confirm enabling elevated permissions?"
    ],
    [
        "计划",
        "Plan"
    ],
    [
        "· 计划模式",
        "· Plan Mode"
    ],
    [
        "先通过只读工具收集本地证据并输出分步执行计划",
        "Gathers local evidence with read-only tools first and outputs a step-by-step execution plan"
    ],
    [
        "计划模式已启用：发送消息或执行任务，/ 调用命令，Ctrl+Enter 发送",
        "Plan Mode enabled: send a message or task, type / for commands, Ctrl+Enter to send"
    ],
    [
        "发送消息或执行任务，/ 调用命令，Ctrl+Enter 发送",
        "Send a message or task, type / for commands, Ctrl+Enter to send"
    ],
    [
        "输入投资研究问题，或输入 /graph 主题 构建事件图…",
        "Ask a research question, or type /graph <topic> to build an event graph…"
    ],
    [
        "输入研究问题（Ctrl+Enter 发送）…",
        "Ask a research question (Ctrl+Enter to send)…"
    ],
    [
        "选择模型",
        "Select Model"
    ],
    [
        "切换模型",
        "Switch Model"
    ],
    [
        "模型与推理等级",
        "Model & Reasoning Effort"
    ],
    [
        "选择模型与推理等级",
        "Select Model & Reasoning Effort"
    ],
    [
        "思考强度调节",
        "Reasoning Effort"
    ],
    [
        "关闭思考链 · 快速直接响应",
        "Chain-of-Thought Off · Fast Direct Reply"
    ],
    [
        "DeepSeek / GPT-6.1 多模型深度推演优先队列",
        "DeepSeek / GPT-6.1 Multi-Model Deep Reasoning Priority Queue"
    ],
    [
        "发送",
        "Send"
    ],
    [
        "发送消息",
        "Send Message"
    ],
    [
        "复制",
        "Copy"
    ],
    [
        "撤回并编辑",
        "Withdraw & Edit"
    ],
    [
        "撤回并重新发送",
        "Withdraw & Resend"
    ],
    [
        "已撤回该轮对话并回填至输入框，可修改后重新发送",
        "Withdrawn and restored to composer for editing"
    ],
    [
        "撤回并重发失败",
        "Failed to withdraw and resend"
    ],
    [
        "前往回测 →",
        "Go to Backtest →"
    ],
    [
        "查看完整回测结果",
        "View Full Backtest Result"
    ],
    [
        "Harness 自动识别类型",
        "Harness Auto-Detected Type"
    ],
    [
        "你",
        "You"
    ],
    [
        "你 · ✏️ 针对上一轮回复纠错",
        "You · ✏️ Correction"
    ],
    [
        "Agent 上一轮回答",
        "Agent's Previous Reply"
    ],
    [
        "有帮助",
        "Helpful"
    ],
    [
        "👍 有帮助",
        "👍 Helpful"
    ],
    [
        "👍 已标记有帮助",
        "👍 Marked Helpful"
    ],
    [
        "标记该条 Agent 回复有帮助，同步保存至数据后端轨迹库",
        "Mark this reply helpful and archive to Data Backend trajectory store"
    ],
    [
        "已记录「👍 有帮助」并同步保存至数据后端历史轨迹库",
        "Recorded \"👍 Helpful\" and archived to Data Backend trajectory store"
    ],
    [
        "纠错",
        "Correct"
    ],
    [
        "✏️ 纠错",
        "✏️ Correct"
    ],
    [
        "取消纠错",
        "Cancel Correction"
    ],
    [
        "针对该条回复在输入框发起纠错对话，同步保存至数据后端轨迹库",
        "Start a correction turn for this reply and archive to Data Backend trajectory store"
    ],
    [
        "刚刚",
        "Just now"
    ],
    [
        "Skill 搜索",
        "Search Skills"
    ],
    [
        "Skill评测",
        "Skill Evaluation"
    ],
    [
        "我的 Skill（仅存本机）",
        "My Skills (this device only)"
    ],
    [
        "数据提供方 Skill（只读）",
        "Provider Skills (read-only)"
    ],
    [
        "＋ 新建 Skill",
        "+ New Skill"
    ],
    [
        "从本机导入 Skill 文件夹",
        "Import Skill Folder"
    ],
    [
        "导入文件夹",
        "Import Folder"
    ],
    [
        "编辑标签",
        "Edit Tags"
    ],
    [
        "新建 Skill",
        "New Skill"
    ],
    [
        "Skill 名称",
        "Skill Name"
    ],
    [
        "功能简介",
        "Description"
    ],
    [
        "SKILL.md 正文（Markdown / Prompt）",
        "SKILL.md Body (Markdown / Prompt)"
    ],
    [
        "保存（仅本机）",
        "Save (local only)"
    ],
    [
        "创建（仅保存在本机）",
        "Create (local only)"
    ],
    [
        "一键回测",
        "One-Click Backtest"
    ],
    [
        "删除",
        "Delete"
    ],
    [
        "自动识别回测类型",
        "Auto-detect backtest type"
    ],
    [
        "策略 Skill 回测",
        "Strategy Skill Backtest"
    ],
    [
        "因子 Skill 回测",
        "Factor Skill Backtest"
    ],
    [
        "数据分析方法 Skill 回测",
        "Data Analysis Skill Backtest"
    ],
    [
        "仅保存在本机",
        "Local only"
    ],
    [
        "Skills 页面新建",
        "Created on Skills page"
    ],
    [
        "从本机导入",
        "Imported from this computer"
    ],
    [
        "复制自数据提供方 Skill",
        "Copied from provider Skill"
    ],
    [
        "一键回测生成的可执行包",
        "Executable package from one-click backtest"
    ],
    [
        "本地保存的策略 Skill",
        "Locally saved strategy Skill"
    ],
    [
        "数据提供方 · 只读",
        "Provider · read-only"
    ],
    [
        "数据提供方",
        "Provider"
    ],
    [
        "复制到我的 Skill（在本机修改）",
        "Copy to My Skills (edit locally)"
    ],
    [
        "选择左侧 Skill 查看或编辑。",
        "Select a Skill on the left to view or edit."
    ],
    [
        "选择左侧任意 Skill 查看内容。",
        "Select any Skill on the left to view it."
    ],
    [
        "此 Skill 目前只保存在本机，尚未上传到数据后端。",
        "This Skill is stored only on this device and has not been uploaded to the data backend."
    ],
    [
        "已基于社区帖子",
        "Built from community post"
    ],
    [
        "（作者：",
        " (Author: "
    ],
    [
        "），采用默认",
        "), using default"
    ],
    [
        "数据库",
        "Database"
    ],
    [
        "数据库同步",
        "Database Sync"
    ],
    [
        "数据同步",
        "Data Sync"
    ],
    [
        "研究池",
        "Research Universe"
    ],
    [
        "研究池管理",
        "Research Universe Management"
    ],
    [
        "持仓管理",
        "Portfolio Management"
    ],
    [
        "本地数据库中没有可展示的持仓或行情标的",
        "No displayable positions or market symbols in local database"
    ],
    [
        "合规与客服",
        "Compliance & Support"
    ],
    [
        "🛡️ 合规与客服",
        "🛡️ Compliance & Support"
    ],
    [
        "🛡️ 合规与客服（实时联动数据后端客服工作台）",
        "🛡️ Compliance & Support (Live-linked to Data Backend Support Desk)"
    ],
    [
        "消息通知",
        "Notifications"
    ],
    [
        "➕ 向后台客服发起合规或异常反馈",
        "➕ Submit Compliance or Issue Feedback to Support"
    ],
    [
        "➕ 新建反馈工单",
        "➕ New Support Ticket"
    ],
    [
        "提交反馈工单",
        "Submit Support Ticket"
    ],
    [
        "回测与数据异常",
        "Backtest & Data Issue"
    ],
    [
        "回测沙箱与行情数据异常",
        "Backtest Sandbox & Market Data Issue"
    ],
    [
        "简要描述您遇到的问题…",
        "Briefly describe the issue you encountered…"
    ],
    [
        "请填写具体细节，后台客服将在数据后端『客服记录（脱敏）』页面实时接收并回复您…",
        "Provide details — support staff will receive and reply in real time via the Data Backend Support Console…"
    ],
    [
        "继续向客服补充说明…",
        "Add a follow-up message to support…"
    ],
    [
        "工单已提交并完成隐私脱敏，后台客服可在数据后端实时查看回复",
        "Ticket submitted (privacy-redacted); support staff can view and reply in real time"
    ],
    [
        "消息已发送至后台客服",
        "Message sent to support desk"
    ],
    [
        "已结单",
        "Resolved"
    ],
    [
        "示例：",
        "Example: "
    ],
    [
        "例如：【沙箱实测】将 ROE 因子与动量因子结合后的回撤表现…",
        "e.g., [Sandbox Test] Drawdown performance when combining ROE and Momentum factors…"
    ]
]);

  function getLang() {
    return localStorage.getItem(STORAGE_KEY) === 'en' ? 'en' : 'zh';
  }

  function isEn() {
    return getLang() === 'en';
  }

  function t(zh, en) {
    return isEn() ? en : zh;
  }

  function translateMarketMeta(s) {
    let out = s;
    out = out.replace(/（北京时间）/g, ' (CST)');
    out = out.replace(/\b24小时交易\b|24小时交易/g, '24h Trading');
    out = out.replace(/午间休市/g, 'Midday Break');
    out = out.replace(/交易中/g, 'Open');
    out = out.replace(/已收盘/g, 'Closed');
    out = out.replace(/休市/g, 'Closed');
    out = out.replace(/盘前/g, 'Pre-Mkt');
    out = out.replace(/盘后/g, 'After-Hrs');
    out = out.replace(/东财量化/g, 'EmQuant');
    out = out.replace(/东方财富/g, 'EastMoney');
    out = out.replace(/新浪/g, 'Sina');
    out = out.replace(/腾讯/g, 'Tencent');
    out = out.replace(/中债/g, 'ChinaBond');
    out = out.replace(/美国财政部/g, 'US Treasury');
    out = out.replace(/日终/g, 'EOD');
    out = out.replace(/待更新/g, 'Pending');
    out = out.replace(/暂无行情来源/g, 'No quote source');
    out = out.replace(/暂无行情时间/g, 'No quote time');
    return out;
  }

  function translateText(raw) {
    if (!raw || typeof raw !== 'string') return raw;
    const trimmed = raw.trim();
    if (!trimmed || !CJK_RE.test(trimmed)) return raw;
    if (DICT.has(trimmed)) {
      return raw.replace(trimmed, DICT.get(trimmed));
    }
    let out = trimmed;
    out = out.replace(/^🔔\s*维护预告\s*·\s*(.+)$/, '🔔 Maintenance · $1');
    out = out.replace(/^维护预告\s*·\s*(.+)$/, 'Maintenance · $1');
    out = out.replace(/^检索与切换节点（共\s*(\d+)\s*个节点）$/, 'Search & Switch Nodes ($1 total)');
    out = out.replace(/^全图共\s*(\d+)\s*个节点\s*\/\s*(\d+)\s*条边\s*·\s*当前展示\s*(\d+)\s*个已连线节点、(\d+)\s*条曲线箭头$/,
      'Total $1 nodes / $2 edges · Showing $3 linked nodes, $4 curved edges');
    out = out.replace(/^生成时间：(.+)$/, 'Generated: $1');
    out = out.replace(/^预测终点时间：(.+)$/, 'Horizon End: $1');
    out = out.replace(/^多角色情景推演\s*·\s*(.+)$/, 'Multi-Role Simulation · $1');
    out = out.replace(/^已完成\s*(\d+)\/(\d+)\s*次角色与汇总响应$/, 'Completed $1/$2 role & report calls');
    out = out.replace(/^角色发言（(\d+)\s*·\s*默认收起，点击展开）$/, 'Role Turns ($1 · click to expand)');
    out = out.replace(/^第\s*(\d+)\s*轮\s*·\s*(.+)$/, 'Round $1 · $2');
    out = out.replace(/^调用轨迹（共\s*(\d+)\s*步.*）$/, 'Invocation Trace ($1 steps · local retrieval & sandbox check)');
    out = out.replace(/^(\d+)\s*项$/, '$1 items');
    out = out.replace(/^(\d+)\s*分钟$/, '$1m');
    out = out.replace(/^·\s*(\d+)\s*个$/, '· $1');
    out = out.replace(/^(\d+)\s*个外部信源$/, '$1 External Sources');
    out = out.replace(/^(\d+)\s*个$/, '$1');
    out = out.replace(/^新闻自动更新：每\s*(\d+)\s*秒$/, 'Auto News Refresh: Every $1s');
    out = out.replace(/^Harness 识别：(.+)$/, 'Detected: $1');
    out = out.replace(/^已构建：(.+)$/, 'Built: $1');
    out = out.replace(/^历史运行记录\s*\((\d+)\)$/, 'Historical Run Logs ($1)');
    out = out.replace(/^自动盯盘策略配额：(\d+)\s*\/\s*(\d+)$/, 'Auto-Watch Quota: $1 / $2');
    out = out.replace(/^当前运行中\s*(\d+)\s*\/\s*(\d+)\s*个自动盯盘策略$/, '$1 / $2 Auto-Watch Strategies Running');
    out = out.replace(/^当前运行中策略总净值（(\d+)\s*\/\s*(\d+)\s*个）$/, 'Running Strategies Net Equity ($1 / $2)');
    out = out.replace(/^已归档策略落袋收益（共\s*(\d+)\s*条记录）$/, 'Archived Realized Return ($1 records)');
    out = out.replace(/^·\s*累计投入总本金\s*(.+)$/, '· Total Capital $1');
    out = out.replace(/^运行中初始总资金\s*(.+?)\s*·\s*浮动盈亏$/, 'Initial Capital $1 · Unrealized PnL');
    out = out.replace(/^已归档策略总结算现金\s*(.+?)（已全部卖出变现）$/, 'Archived Settled Cash $1 (fully liquidated)');
    out = out.replace(/^🟢\s*自动盯盘运行中\s*·\s*开始时间：(.+)$/, '🟢 Auto-Watch Running · Started: $1');
    out = out.replace(/^初始资金：(.+)$/, 'Initial Capital: $1');
    out = out.replace(/^点位\s+(.+)$/, 'Index $1');
    out = out.replace(/^成交额[\s\u3000]+峰值\s+(.+)$/, (_, v) => 'Turnover · Peak ' + v.replace(/亿/g, '×10⁸').replace(/万/g, '×10⁴'));
    out = out.replace(/^(70%|90%)\s+(.+?)[\s\u3000]+集中\s+(.+)$/, '$1 $2 · Conc. $3');
    out = out.replace(/^(\d+(?:\.\d+)?)亿$/, '$1×10⁸');
    out = out.replace(/^(\d+(?:\.\d+)?)万$/, '$1×10⁴');
    out = out.replace(/^止损\s+(.+?)\s*\/\s*移动止损\s+(.+)$/, 'SL $1 / Trail $2');
    out = out.replace(/^成本\s+(.+?)\s*·\s*现价\s+(.+)$/, 'Cost $1 · Last $2');
    out = out.replace(/^([A-Z0-9._-]+)\s*·\s*成本\s+(.+?)\s*·\s*现价\s+(.+)$/, '$1 · Cost $2 · Last $3');
    out = out.replace(/^(成本|止损|止盈)\s+([0-9,.]+)$/, (_, k, v) => ({ '成本': 'Cost', '止损': 'SL', '止盈': 'TP' }[k] || k) + ' ' + v);
    if (out.includes('·') || /休市|交易中|已收盘|24小时交易|新浪|东财量化|东方财富|中债|美国财政部|北京时间/.test(out)) {
      out = translateMarketMeta(out);
    }
    if (out !== trimmed) return raw.replace(trimmed, out);
    return raw;
  }

  let translating = false;
  let observer = null;
  const pending = new Set();
  const SKIP_SELECTOR = '#langToggleBtn, #langSelect, [data-no-i18n], [data-i18n-skip], .eg-preserve-source, .fl-article-body';

  function skipped(el) {
    if (!el) return true;
    if (el.tagName === 'SCRIPT' || el.tagName === 'STYLE' || el.tagName === 'TEXTAREA') return true;
    return Boolean(el.closest && el.closest(SKIP_SELECTOR));
  }

  // Translate one text node. Writes ONLY when the value actually changes, so our own
  // writes cannot keep re-triggering the MutationObserver (that loop froze the page).
  function translateTextNode(node, lang) {
    if (skipped(node.parentElement)) return;
    const current = node.nodeValue || '';
    if (node._i18nOut !== undefined && current !== node._i18nOut) {
      node._i18nZh = undefined;
      node._i18nOut = undefined;
    }
    if (node._i18nZh === undefined) {
      if (!CJK_RE.test(current)) return;
      node._i18nZh = current;
    }
    const next = lang === 'en' ? translateText(node._i18nZh) : node._i18nZh;
    if (next !== current) node.nodeValue = next;
    node._i18nOut = next;
  }

  function translateAttrs(el, lang) {
    if (el.id === 'langToggleBtn' || skipped(el)) return;
    for (const attr of ['placeholder', 'title', 'aria-label']) {
      if (!el.hasAttribute(attr)) continue;
      const key = attr === 'placeholder' ? 'i18nPhZh' : attr === 'title' ? 'i18nTitleZh' : 'i18nAriaZh';
      const current = el.getAttribute(attr) || '';
      const outKey = key + 'Out';
      if (el.dataset[outKey] !== undefined && current !== el.dataset[outKey]) {
        delete el.dataset[key];
        delete el.dataset[outKey];
      }
      if (el.dataset[key] === undefined) {
        if (!CJK_RE.test(current)) continue;
        el.dataset[key] = current;
      }
      const next = lang === 'en' ? translateText(el.dataset[key]) : el.dataset[key];
      if (next !== current) el.setAttribute(attr, next);
      el.dataset[outKey] = next;
    }
  }

  function translateTree(root, lang) {
    if (!root) return;
    if (root.nodeType === 3) { translateTextNode(root, lang); return; }
    if (root.nodeType !== 1 && root.nodeType !== 9 && root.nodeType !== 11) return;
    if (root.nodeType === 1 && skipped(root)) return;
    const walker = document.createTreeWalker(root, 4 /* NodeFilter.SHOW_TEXT */);
    let node;
    while ((node = walker.nextNode())) translateTextNode(node, lang);
    if (root.nodeType === 1 && (root.hasAttribute('placeholder') || root.hasAttribute('title') || root.hasAttribute('aria-label'))) {
      translateAttrs(root, lang);
    }
    if (root.querySelectorAll) {
      root.querySelectorAll('[placeholder], [title], [aria-label]').forEach(el => translateAttrs(el, lang));
    }
  }

  function syncChrome(lang) {
    document.documentElement.lang = lang === 'en' ? 'en' : 'zh-CN';
    if (document.title) {
      if (!document._i18nTitleZh) document._i18nTitleZh = document.title;
      const wanted = lang === 'en' ? translateText(document._i18nTitleZh) : document._i18nTitleZh;
      if (document.title !== wanted) document.title = wanted;
    }
    const toggleBtn = document.getElementById('langToggleBtn');
    const label = lang === 'en' ? '中文' : 'EN';
    if (toggleBtn && toggleBtn.textContent !== label) toggleBtn.textContent = label;
    const langSelect = document.getElementById('langSelect');
    if (langSelect && langSelect.value !== lang) langSelect.value = lang;
  }

  function runQuietly(fn) {
    translating = true;
    try {
      fn();
    } finally {
      if (observer) observer.takeRecords(); // drop records caused by our own writes
      translating = false;
    }
  }

  function translateDom(root) {
    const target = root || document.body;
    if (!target || typeof document.createTreeWalker !== 'function') return;
    const lang = getLang();
    runQuietly(() => {
      syncChrome(lang);
      translateTree(target, lang);
    });
  }

  function flushPending() {
    if (!pending.size) return;
    const nodes = Array.from(pending);
    pending.clear();
    if (!isEn()) return;
    runQuietly(() => {
      for (const node of nodes) {
        if (node.isConnected) translateTree(node, 'en');
      }
    });
  }

  function scheduleFlush() {
    flushPending();
  }

  function onMutations(records) {
    if (translating || !isEn()) return;
    for (const rec of records) {
      if (rec.type === 'characterData') pending.add(rec.target);
      else rec.addedNodes.forEach(n => pending.add(n));
    }
    if (pending.size) scheduleFlush();
  }

  function setLang(next) {
    const normalized = next === 'en' ? 'en' : 'zh';
    localStorage.setItem(STORAGE_KEY, normalized);
    pending.clear();
    translateDom(document.body);
    window.dispatchEvent(new CustomEvent('rooftop:lang-changed', { detail: { lang: normalized } }));
  }

  function bindControls() {
    const btn = document.getElementById('langToggleBtn');
    if (btn && !btn.dataset.i18nBound) {
      btn.dataset.i18nBound = '1';
      btn.addEventListener('click', () => setLang(isEn() ? 'zh' : 'en'));
    }
    const sel = document.getElementById('langSelect');
    if (sel && !sel.dataset.i18nBound) {
      sel.dataset.i18nBound = '1';
      sel.value = getLang();
      sel.addEventListener('change', e => setLang(e.target.value));
    }
    if (typeof MutationObserver !== 'undefined' && document.body && !observer) {
      observer = new MutationObserver(onMutations);
      observer.observe(document.body, { childList: true, subtree: true, characterData: true });
      window.__rooftopI18nObserver = observer;
    }
    if (!window.__rooftopI18nStorageBound) {
      window.__rooftopI18nStorageBound = true;
      window.addEventListener('storage', e => {
        if (e.key !== STORAGE_KEY) return;
        pending.clear();
        translateDom(document.body);
        window.dispatchEvent(new CustomEvent('rooftop:lang-changed', { detail: { lang: getLang() } }));
      });
    }
    translateDom(document.body);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bindControls);
  } else {
    bindControls();
  }

  window.RoofTopI18n = { getLang, setLang, isEn, t, translateText, translateDom };
})();
