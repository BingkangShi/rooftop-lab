# 第 1 章：各 Agent 客户端入口、顶部五大视图、K线筹码看板与连接状态核验

**RoofTop Lab** 是运行于 **Windows** 与 **macOS** 的跨平台量化与事件投研插件，直接复用宿主 Coding Agent 自身配置的大模型（LLM），通过原生 MCP 工具与顶部五大可视化视图闭环驱动投研。

---

## 1.0 不同 Agent App 如何打开 RoofTop Lab 界面

五大 Agent App 的宿主 UI 设计不同，**并非所有客户端都提供类似 DSH 的常驻独立插件标签页**：

| Agent App | 宿主 UI 形态 | 如何打开 RoofTop Lab 界面 | 如何查看已安装的插件/技能 |
| :--- | :--- | :--- | :--- |
| **DeepSeek Harness (DSH)** | 原生常驻独立插件页 | 直接在 DSH 中打开 **RoofTop Lab** 插件页，完整展示顶部五视图工作台 | DSH 插件管理列表 |
| **Google Antigravity** | 侧边栏 + 右侧辅栏 MCP App | 点击左侧全局栏或右侧辅栏 `+` 中的 **RoofTop Lab**，或在对话中调用 `rooftop_open_panel` | Antigravity 插件管理器 |
| **Hermes Agent** | 桌面右侧工作区面板 | 点击窗口**底部状态栏右下角 `RoofTop Lab :18765`**，弹出与 DSH 对齐的 5 视图右侧面板 | `~/.hermes/desktop-plugins/rooftop-lab` 与 `skills/finance/` |
| **OpenAI Codex** | 无常驻插件页（右侧边栏 In-App Browser 展开） | 1. 先在 Codex 中打开/选中一个本地工作区文件夹（避免点「立即试用」报“无法加载工作空间设置”）；<br>2. 在对话中输入“调用 `rooftop_open_panel` 打开 RoofTop Lab 总览”（或指定 `事件预测`/`因子&策略市场`/`回测`/`财经资料库`），Codex 会自动通过内置 `@browser`（`iab`）在**右侧边栏**展开完整五视图工作台（而非嵌在对话气泡内）；<br>3. 如需独立浏览器访问，打开 `http://127.0.0.1:18765/?view=overview` | Codex 左侧 **Plugins / 插件** 与 MCP 设置 |
| **腾讯 WorkBuddy**（macOS v5.13+） | 无左侧栏插件页（右侧工作台 MCP Apps 面板） | 1. 在对话中输入“调用 `rooftop_open_panel` 打开 RoofTop Lab”，窗口**右侧工作台（MCP Apps 面板）**自动展开交互界面，对话中同时生成可重开的卡片；<br>2. 如需全屏大屏五视图，直接访问 `http://127.0.0.1:18765/?view=overview` | 左侧栏 **「专家」→「技能」→「已安装」** 查看全部 7 个技能；如需查看隐藏插件页，在终端运行 `open "workbuddy://plugins"`（切勿手动在 `~/.workbuddy/mcp.json` 中重复添加 `rooftop-lab`） |

> **统一兜底大屏入口**：只要通过任意客户端拉起本地运行时（或调用过任意 `rooftop_*` 工具），浏览器访问 `http://127.0.0.1:18765/?view=overview` 即可使用完整五视图工作台，访问 `http://127.0.0.1:18765/?mode=plugin-settings&view=userinfo` 可直达登录与会员管理页。

---

## 1.1 顶部导航栏与五大核心视图

打开 RoofTop Lab 面板后，全部功能均从**顶部导航栏**直达（无旧版左侧边栏）：

1. **五大顶层标签页**：
   - **`总览`**：查看全球核心市场实时行情、中美主权国债收益率与利差，以及当前运行中的实时盯盘策略（上限 10 个）。
   - **`因子&策略市场`**：浏览官方因子（如 `60日均线突破因子`）与官方策略（`1..8-original` 基准版 / `1..8-newest` 每日最新版），点击 **`⭐ 收藏并使用`** 复制到本机 `user` 域。
   - **`回测`**：严格聚焦 `策略回测` 与 `因子回测` 两大子页签，内置可拖拽缩放的运行框架图画布与 **`⚡ 使用这个策略进行盯盘`** 按钮（数据分析 Skill 测试通过 `infra` 域 `rooftop-data-skill-tester` 提供）。
   - **`事件预测`**：因果事件图谱浏览、右侧常驻节点详情检视栏（`核心推演 / 聚类总览 / 全图`）、多角色情景博弈推演与历史截止日案例评测。
   - **`财经资料库`**：`Graph` 语义图谱与 `List` 列表双视图检索研报、财报公告、宏观快讯与创作者投研证据。
2. **顶栏右侧状态与入口**：
   - **`🔍 查找`**：全局快速跳转任意功能视图；
   - **`RoofTop MCP服务器：<连接状态>`**：实时指示本地插件与 RoofTop 云端行情与投研数据服务的连通状态（正常时显示 `RoofTop MCP服务器：连接正常`）；
   - **可点击 `用户名` 标签**：直达 `插件设置 → 用户信息`（仅展示 `用户名`、`注册时间`、`会员管理`）；
   - **可点击 `会员等级` 标签**：直达 `用户信息 → 会员管理`；
   - **`⚙️ 插件设置`**：纳管用户信息、Skills 目录管理、研究池与手工持仓、盯盘双向通知设置及行情更新。

---

## 1.2 `总览` 与全周期 K 线动态筹码看板操作步骤

1. 打开顶栏 **`总览`**，查看指数/ETF/个股行情卡片、国债利差及运行中的盯盘策略总市值卡片。
2. **点击任意标的行情卡片**，进入独立全页 **K 线看板**，支持切换 `分时`、`5日`、`1月`..`1年` 及多档分钟/日/周/月/季/年周期。
3. **动态筹码分布交互**：K 线右侧的 120 分箱筹码分布图与左侧 K 线价格纵轴 **100% 像素级对齐**；在 K 线上移动鼠标十字光标时，右侧筹码分布会**实时重算并更新至光标所在历史时刻**的因果筹码结构（获利盘比例、平均成本与 90%/70% 集中度，绝不混入未来数据）。

---

## 1.3 Windows 与 macOS 设备差异及跨平台 CLI 自检

- **Windows vs macOS 关键差异**：
  - **运行时与 Python 路径**：Windows 位于 `%USERPROFILE%\.rooftop-lab\runtime`（`.\.venv\Scripts\python.exe`），macOS 位于 `~/.rooftop-lab/runtime`（`~/.rooftop-lab/venv/bin/python3`）；
  - **离线安装包**：Windows 双击 `一键安装-RoofTopLab.bat`，macOS 需先 `chmod +x 一键安装-RoofTopLab.command` 后双击；
  - **Node 路径与代理**：macOS 从 Finder 启动的 GUI 客户端不读取终端 Homebrew `PATH`，安装器会自动将绝对路径（如 `/opt/homebrew/bin/node`）写入各客户端 MCP 配置；
  - **快捷键与凭据**：Skill 编辑器保存快捷键 Windows 为 `Ctrl+S`、macOS 为 `⌘S`；本地加密 SMTP 分别使用 Windows DPAPI 与 macOS Keychain。
- **四大原生工具**：`rooftop_quant_lab`（行情/K线/市场收藏/Skill 读写/回测/实时盯盘/持仓）、`rooftop_event_forecast`（因果事件图谱/多角色博弈/截止日评测）、`rooftop_finance_library`（研报/公告/宏观快讯/创作者证据检索与全文核验）、`rooftop_open_panel`（按各客户端原生侧边栏方式打开或刷新五视图工作台）。
- **命令行状态自检**：
  - **Windows PowerShell**：
    ```powershell
    npx -y --registry=https://registry.npmmirror.com rooftop-lab doctor
    .\.venv\Scripts\python.exe -m app.cli --json data status
    ```
  - **macOS zsh（`cd ~/.rooftop-lab/runtime` 后执行）**：
    ```zsh
    npx -y --registry=https://registry.npmmirror.com rooftop-lab doctor
    ~/.rooftop-lab/venv/bin/python3 -m app.cli --json data status
    ```

> 本章节检索与展示由 L2 算子 `operators/tutorial_helper.py` 提供支持。
