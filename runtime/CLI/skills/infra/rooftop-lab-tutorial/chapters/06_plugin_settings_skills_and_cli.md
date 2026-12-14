# 第 6 章：`⚙️ 插件设置`、`用户信息`、异构 Skill 编辑与 `rooftop-lab` CLI 速查

本章说明顶栏 **`⚙️ 插件设置`** 各模块职责、极简 **`用户信息`** 视图、三域 Skill 写时复制与异构 SVG 自动可视化规范，以及双平台 CLI 常用命令速查表。

---

## 6.1 顶栏状态与 `⚙️ 插件设置` 全景

点击顶栏右侧的 **`用户名`** 标签、**`会员等级`** 标签或 **`⚙️ 插件设置`** 按钮进入对应设置页：

| 设置分组 | 入口与核心展示项 | 数据归属与说明 |
| :--- | :--- | :--- |
| **`用户信息`** | 顶栏点击 `用户名` / `会员等级` 或 `⚙️ 插件设置 → 用户信息` | **极简三项布局**：仅展示 **`用户名`**、**`注册时间`** 与 **`会员管理`**（新用户 14 天免费体验，正式会员 `¥20/月`）。 |
| **`Skills 目录管理`** | `⚙️ 插件设置 → Skills 目录管理` | 浏览、新建、导入本地文件夹与全屏编辑 `.md` / `.txt` 节点；修改官方 Skill 保存时自动 **Copy-on-Write** 派生至本机 `skills/user/<slug>-user/`。 |
| **`研究池与持仓管理`** | `⚙️ 插件设置 → 研究池管理 / 持仓管理` | 维护自选与回测标的池、查看自动盯盘策略持仓及登记手工实盘持仓，100% 存储于本机 SQLite。 |
| **`盯盘通知设置`** | `⚙️ 插件设置 → 盯盘通知设置` | 绑定官方微信、官方邮箱、本机加密 SMTP（Windows DPAPI / macOS Keychain）或飞书通知，遵循交易时段发信与 30 分钟重发规则。 |
| **`连接、外观与行情维护`** | `⚙️ 插件设置` 对应设置组 | 查看 `RoofTop MCP服务器：<连接状态>`、设置轮询频率、切换深浅主题/中英文/红绿涨跌色及执行研究池增量更新。 |

---

## 6.2 Skill 查看与编辑规范（写时复制 + 异构 SVG 自动可视化）

1. **三域物理隔离（`<install_root>/skills/`）**：
   - `skills/official/<slug>-official/`：官方推荐域（只读保护；在面板或通过 `rooftop_quant_lab(action="skill_save")` 修改保存时自动写时复制到 `skills/user/<slug>-user/`）。
   - `skills/user/<slug>-user/`：用户本地私有域（包括从顶栏 `因子&策略市场` 点击 **`⭐ 收藏并使用`** 复制的副本、自建与修改派生副本，100% 本地私有，永不上传云端）。
   - `skills/infra/`：只读基础设施域（含 `rooftop-lab-tutorial`、`rooftop-skill-visualizer`、`rooftop-kline-board`、`rooftop-data-skill-tester-infra` 等）。
2. **L0 → L1 → L2 异构 Skill 目录结构**：
   ```text
   my-alpha-strategy-user/
   ├── SKILL.md                        # [L0 入口] 含 YAML frontmatter 与总控路由
   ├── manifest.json                   # [L0 清单] 声明 skill_id, subskills/chapters, operators 与有向边
   ├── subskills/                      # [L1 子技能层] 模块化领域规则 Markdown
   │   ├── L1_01_Regime_Filter.md
   │   └── L1_02_Position_Sizing.md
   ├── operators/                      # [L2 算子层] 确定性无未来函数 Python 计算算子
   │   └── strategy_operators.py
   ├── generated_strategy.py           # [L2 回测入口] 标准策略/因子/数据分析主函数
   └── code_verification.json          # [L3 校验层] 静态语法与防未来函数校验记录
   ```
3. **强制异构 SVG 可视化契约（`rooftop-skill-visualizer`）**：
   - **异构多文件 Skill（`is_heterogeneous == true`）**：每次查看、创建或修改时，Agent **必须**在回复中单独成段嵌入正斜杠路径 Markdown 图片（`![<Skill 名称> 异构 Skill 结构图]` 紧接 `(<svg_path>)`）并附简明 L0/L1/L2 拓扑摘要。
   - **单文件 Skill（仅含单个 `SKILL.md`）**：**严禁**输出任何 SVG 结构图。

---

## 6.3 `rooftop-lab` 跨平台 CLI 速查表（Win PowerShell vs macOS zsh）

| 功能场景 | Windows PowerShell 命令 | macOS zsh 命令 |
| :--- | :--- | :--- |
| **查看平台与连接状态** | `.\.venv\Scripts\python.exe -m app.cli --json data status` | `rooftop-lab --json data status` |
| **列出 / 阅读教程章节** | `.\.venv\Scripts\python.exe -m app.cli --json tutorial show 02` | `rooftop-lab --json tutorial show 02` |
| **浏览并收藏市场策略** | `.\.venv\Scripts\python.exe -m app.cli --json quant catalog_collect --item-id rooftop-official-strategy-skill-1-original` | `rooftop-lab --json quant catalog_collect --item-id rooftop-official-strategy-skill-1-original` |
| **检视并渲染异构 Skill 图** | `.\.venv\Scripts\python.exe -m app.cli --json quant skill_inspect --target rooftop-lab-tutorial` | `rooftop-lab --json quant skill_inspect --target rooftop-lab-tutorial` |
| **查看多周期 K 线与筹码** | `.\.venv\Scripts\python.exe -m app.cli --json kline-board chip --symbol 510300 --period 1d` | `rooftop-lab --json kline-board chip --symbol 510300 --period 1d` |
| **执行回测验证** | `.\.venv\Scripts\python.exe -m app.cli --json backtest run data_lake/user_configs/run.json --wait` | `rooftop-lab --json backtest run data_lake/user_configs/run.json --wait` |
| **测试数据分析 Skill** | `.\.venv\Scripts\python.exe skills/infra/rooftop-data-skill-tester-infra/operators/data_skill_tester_cli.py --skill-id da-ma60-pinbar-vs-breakdown --json` | `python3 skills/infra/rooftop-data-skill-tester-infra/operators/data_skill_tester_cli.py --skill-id da-ma60-pinbar-vs-breakdown --json` |
| **查询事件图与预览推演** | `.\.venv\Scripts\python.exe -m app.cli --json event-forecast graphs_list` | `rooftop-lab --json event-forecast graphs_list` |
| **检索财经资料并读全文** | `.\.venv\Scripts\python.exe -m app.cli --json finance-library search --query "半导体" --mode semantic` | `rooftop-lab --json finance-library search --query "半导体" --mode semantic` |
| **查看盯盘列表与通知状态** | `.\.venv\Scripts\python.exe -m app.cli --json quant watch_list` | `rooftop-lab --json quant watch_list` |

> 本章节检索与展示由 L2 算子 `operators/tutorial_helper.py` 提供支持。
