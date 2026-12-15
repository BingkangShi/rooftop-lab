# 第 6 章：`⚙️ 插件设置`、隐私边界、异构 Skill 规范与 CLI 速查

---

## 6.1 `⚙️ 插件设置` 与免翻墙一键更新

点击顶栏右侧 **`用户名`**、**`会员等级`** 或 **`⚙️ 插件设置`** 进入设置页：

| 设置分组 | 入口与核心功能 |
| :--- | :--- |
| **`用户信息`** | 极简三项布局：仅展示 **`用户名`**、**`注册时间`** 与 **`会员管理`**（新用户 14 天免费体验，正式会员 `¥20/月`）。 |
| **`版本与更新`** | 检测并点击 **「立即更新插件」**（免翻墙优先走国内 `npmmirror`，异常自动回退数据后端直连通道；也可在任意 5 款 Agent App 对话中说「检查并更新 RoofTop Lab 插件」由 `plugin_update_check` / `plugin_update_apply` 执行，或在终端运行 `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update`）。 |
| **`Skills 目录管理`** | 浏览、新建、导入本地文件夹与全屏编辑 `.md` / `.txt` 节点；修改官方 Skill 保存时自动 **Copy-on-Write** 派生至本机 `skills/user/<slug>-user/`。 |
| **`研究池与持仓管理`** | 维护自选与回测标的池、查看盯盘策略持仓及登记手工实盘持仓。 |
| **`盯盘通知设置`** | 绑定官方微信、官方邮箱、本机加密 SMTP（Windows DPAPI / macOS Keychain）或飞书通知。 |
| **`连接、外观与行情维护`** | 查看 `RoofTop MCP服务器：<连接状态>`、设置轮询频率、切换主题/语言/红绿涨跌色及增量更新研究池行情。 |

---

## 6.2 账号云端同步 vs 100% 本机隐私边界

- **随账号跨设备 / 跨 5 款 Agent App 自动云端同步（3 类）**：
  1. 正在盯盘的策略配置与调仓日志；
  2. 从官方市场收藏的策略与因子（`origin == market_collected`）；
  3. 用户自建的事件预测图谱与预测曲线微调。
- **100% 仅存本机，绝不上传（4 类）**：
  1. 用户自创策略（用户域策略）；
  2. 用户自创因子（用户域因子）；
  3. 手动录入的账户持仓明细；
  4. 本地加密存储的邮箱 SMTP 授权码（Windows DPAPI / macOS Keychain）。

---

## 6.3 三域 Skill 隔离与异构 SVG 自动可视化规范

1. **三域物理隔离（`<install_root>/skills/`）**：
   - `skills/official/<slug>-official/`：官方推荐域（只读保护，编辑保存自动写时复制至 `user` 域）。
   - `skills/user/<slug>-user/`：用户本地私有域（自创策略/因子 100% 本机私有，绝不上传；官方市场收藏副本独立存放，不被官方更新覆盖）。
   - `skills/infra/`：只读基础设施域（含 `rooftop-lab-tutorial`、`rooftop-skill-visualizer`、`rooftop-kline-board`、`rooftop-data-skill-tester` 等）。
2. **L0 → L1 → L2 异构 Skill 目录结构**：
   ```text
   my-alpha-strategy-user/
   ├── SKILL.md                  # [L0 入口] YAML frontmatter 与总控路由
   ├── manifest.json             # [L0 清单] 声明 subskills/chapters、operators 与有向边
   ├── subskills/                # [L1 子技能层] 模块化规则 Markdown
   ├── operators/                # [L2 算子层] 确定性无未来函数 Python 算子
   ├── generated_strategy.py     # [L2 回测入口] 策略/因子/数据分析主函数
   └── code_verification.json    # [L3 校验层] 静态语法与防未来函数校验记录
   ```
3. **强制异构 SVG 可视化契约（`rooftop-skill-visualizer`）**：
   - **异构多文件 Skill（`is_heterogeneous == true`）**：查看、创建或修改时，Agent **必须**在回复中单独成段嵌入正斜杠路径 Markdown 图片（`![<Skill 名称> 异构 Skill 结构图](<svg_path>)`）并附简明 L0/L1/L2 拓扑摘要。
   - **单文件 Skill（仅含单个 `SKILL.md`）**：**严禁**输出任何 SVG 结构图。

---

## 6.4 Windows vs macOS 与五大 Agent App 完整差异速查

| 差异维度 | Windows | macOS (Apple Silicon / Intel) |
| :--- | :--- | :--- |
| **终端与快捷键** | PowerShell；编辑器保存 `Ctrl+S` | Terminal (zsh)；编辑器保存 `⌘S` |
| **运行时与 Python 虚拟环境** | `%USERPROFILE%\.rooftop-lab\runtime` + `%USERPROFILE%\.rooftop-lab\venv\Scripts\python.exe` | `~/.rooftop-lab/runtime` + `~/.rooftop-lab/venv/bin/python3` |
| **本地服务 `:18765` 与代理** | 自动绕过系统代理，端口冲突时自动顺延至可用本地端口 | 同左；安装器自动将 `node` 绝对路径（如 `/opt/homebrew/bin/node`）写入各客户端 MCP 配置，避免 Finder 启动的 GUI 客户端缺失 Homebrew `PATH` |
| **离线包一键安装** | 双击 `一键安装-RoofTopLab.bat` | 若首次双击 `.command` 遇 Gatekeeper 拦截，先执行 `xattr -dr com.apple.quarantine .` 与 `chmod +x 一键安装-RoofTopLab.command` 后双击 |
| **SMTP 凭据加密** | Windows DPAPI | macOS Keychain（钥匙串） |
| **Hermes 配置目录** | `%LOCALAPPDATA%\hermes`（或 `%USERPROFILE%\.hermes`） | `~/.hermes` |
| **WorkBuddy 隐藏插件页** | PowerShell 执行 `Start-Process "workbuddy://plugins"` | 终端执行 `open "workbuddy://plugins"`；切勿手动向 `~/.workbuddy/mcp.json` 重复添加 `rooftop-lab` |
| **Codex 界面打开方式** | 先选中本地工作区，调用 `rooftop_open_panel` 在右侧 In-App Browser 侧边栏打开 | 同左（未选工作区时切勿点「立即试用」） |

---

## 6.5 `rooftop-lab` 跨平台 CLI 速查表

> Windows PowerShell 预设 `$py = "$env:USERPROFILE\.rooftop-lab\venv\Scripts\python.exe"`（位于 `%USERPROFILE%\.rooftop-lab\runtime`）；macOS 预设 `PY=~/.rooftop-lab/venv/bin/python3`（位于 `~/.rooftop-lab/runtime`）。

| 功能场景 | Windows PowerShell | macOS Terminal (zsh) |
| :--- | :--- | :--- |
| **五端环境自检** | `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest doctor` | `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest doctor` |
| **免翻墙一键更新** | `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update` | `npx -y --registry=https://registry.npmmirror.com rooftop-lab@latest update` |
| **查看平台与连接状态** | `& $py -m app.cli --json data status` | `$PY -m app.cli --json data status` |
| **阅读教程章节** | `& $py -m app.cli --json tutorial show 02` | `$PY -m app.cli --json tutorial show 02` |
| **收藏市场策略** | `& $py -m app.cli --json quant catalog_collect --item-id rooftop-official-strategy-skill-1-original` | `$PY -m app.cli --json quant catalog_collect --item-id rooftop-official-strategy-skill-1-original` |
| **渲染异构 Skill 图** | `& $py -m app.cli --json quant skill_inspect --target rooftop-lab-tutorial` | `$PY -m app.cli --json quant skill_inspect --target rooftop-lab-tutorial` |
| **查询 K 线与动态筹码** | `& $py -m app.cli --json kline-board chip --symbol 510300 --period 1d` | `$PY -m app.cli --json kline-board chip --symbol 510300 --period 1d` |
| **执行回测验证** | `& $py -m app.cli --json backtest run data_lake/user_configs/run.json --wait` | `$PY -m app.cli --json backtest run data_lake/user_configs/run.json --wait` |
| **测试数据分析 Skill** | `& $py -m app.cli --json quant backtest_run --sandbox data_analysis_skill --params "{\"skill_id\":\"da-ma60-pinbar-vs-breakdown\",\"symbols\":[\"510300\",\"600036\"]}"`（或调用 `rooftop-data-skill-tester` 算子） | `$PY -m app.cli --json quant backtest_run --sandbox data_analysis_skill --params '{"skill_id":"da-ma60-pinbar-vs-breakdown","symbols":["510300","600036"]}'`（或调用 `rooftop-data-skill-tester` 算子） |
| **查询事件图谱** | `& $py -m app.cli --json event-forecast graphs_list` | `$PY -m app.cli --json event-forecast graphs_list` |
| **语义检索财经资料** | `& $py -m app.cli --json finance-library search --query "半导体" --mode semantic` | `$PY -m app.cli --json finance-library search --query "半导体" --mode semantic` |
| **查看盯盘与通知状态** | `& $py -m app.cli --json quant watch_list` | `$PY -m app.cli --json quant watch_list` |
