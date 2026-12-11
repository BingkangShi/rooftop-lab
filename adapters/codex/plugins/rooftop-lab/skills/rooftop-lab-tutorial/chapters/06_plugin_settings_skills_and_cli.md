# 第 6 章：插件设置、异构 Skill 开发规范与 `rooftop-lab` CLI 速查手册

本章汇总 **DSH 插件设置** 的各项配置职责、RoofTop Lab 独创的 **L0/L1/L2 异构 Skill 开发与可视化契约**，以及 **Windows PowerShell** 与 **macOS zsh** 双平台 CLI 常用命令速查表。

---

## 6.1 统一 DSH 插件设置（Plugin Settings）全景

RoofTop Lab 将所有系统级配置收纳进统一的 **DSH 插件设置** 面板，保持四大业务视图（`总览`、`回测`、`事件预测`、`财经资料库`）纯粹清爽：

| 设置分组 | 核心配置项 | 说明与数据归属 |
| :--- | :--- | :--- |
| **数据后端与 P2P 连接** | 数据后端 URL（默认 `http://127.0.0.1:8770`）、EasyTier P2P 节点状态、联网更新开关 | 支持本机直连或跨网 P2P 组网访问；代理工具须对 `:8770` 与虚拟网段配置 `DIRECT`。 |
| **因子&策略市场** | 官方基线策略（`original`）、每日最新策略（`newest`）与官方因子浏览、`收藏并使用` | 点击 `收藏并使用` 即一键复制到本机 `skills/user/*-user/`，与官方推送完全隔离。 |
| **本机持仓与自选池** | 持仓标的代码、数量、持仓均价、硬止损/目标止盈比例、自选跟踪池 | 100% 存储在用户本机 SQLite，联动 `总览` 纪律线与盘中盯盘告警。 |
| **通知渠道与盯盘规则** | SMTP 邮箱、微信/企业微信、飞书绑定，异动阈值、30 分钟重发与回复确认状态 | 凭据本机加密保存；严格遵循标的交易时段发信与收盘过期规则。 |
| **本机行情与缓存维护** | 国内/海外行情覆盖率检查、自选池增量同步、缺失交易日修复（`repair`） | 仅在用户显式触发或授权时执行增量同步。 |

---

## 6.2 异构 Skill 三域隔离与 L0/L1/L2 开发规范

### 1. 三域目录隔离（`<install_root>/skills/`）
- `skills/official/<slug>-official/`：**官方推荐域**（单向接收数据后端推送与官方基线，只读保护）。
- `skills/user/<slug>-user/`：**用户域**（你在 DSH 中自建、导入、从市场 `收藏并使用` 或基于官方修改保存的所有 Skill，100% 本地私有）。
- `skills/infra/`：**基础设施域**（内置平台入口、章节化教程 `rooftop-lab-tutorial`、异构结构可视化 `rooftop-skill-visualizer` 等底层能力）。

### 2. L0 → L1 → L2 异构 Skill 标准目录结构
当一个投研方法包含多模块决策树、按章节知识库或确定性 Python 量化算子时，推荐构建为 **异构 Skill（Heterogeneous Skill）**：

```text
my-alpha-strategy-user/
├── SKILL.md                        # [L0 入口] 含 YAML frontmatter (name, description, category) 与总控路由
├── manifest.json                   # [L0 清单] 声明 skill_id, paradigm, subskills/chapters, operators 与有向 edges
├── subskills/                      # [L1 子技能层] (教程类可用 chapters/) 拆分宏观/量价/风控模块化 Markdown
│   ├── L1_01_Regime_Filter.md
│   └── L1_02_Position_Sizing.md
├── operators/                      # [L2 算子层] 确定性无未来函数 Python 指标与信号计算算子
│   └── strategy_operators.py
├── generated_strategy.py           # [L2 回测入口] 绑定回测沙箱的标准策略/因子/分析主函数
└── code_verification.json          # [校验层] AST 安全与防未来函数沙箱校验结果
```

### 3. DSH 异构 Skill 自动可视化契约（`rooftop-skill-visualizer`）
- **多节点异构 Skill**：每次你在 DSH 中让 Agent **查看、检查、创建或修改** 任何非单一 `SKILL.md` 的异构 Skill 时，Agent 会自动调用 `rooftop-skill-visualizer` 生成最新 L0/L1/L2 DAG 的 SVG 结构图，并以 Markdown 图片 `![<Skill 名称> 异构 Skill 结构图](<svg_path>)` 直接嵌入回复中供你直观审阅架构拓扑。
- **单文件 Skill**：若某 Skill 仅由单个 `SKILL.md` 组成（`is_heterogeneous == false`），Agent 会保持回复简洁，**不渲染**多余的单节点结构图。

---

## 6.3 `rooftop-lab` 跨平台 CLI 速查手册（Win PowerShell vs macOS zsh）

> 说明：在虚拟环境已激活或插件已全局链接 `rooftop-lab` 时，双平台均可直接使用 `rooftop-lab --json ...`；未激活环境时可直接调用虚拟环境解释器执行 `-m app.cli`。

| 功能场景 | Windows PowerShell 命令 | macOS zsh 命令 |
| :--- | :--- | :--- |
| **查看平台能力** | `.\.venv\Scripts\python.exe -m app.cli --json platform capabilities` | `rooftop-lab --json platform capabilities` |
| **列出教程章节** | `.\.venv\Scripts\python.exe -m app.cli --json tutorial list` | `rooftop-lab --json tutorial list` |
| **阅读指定章节** | `.\.venv\Scripts\python.exe -m app.cli --json tutorial show 02` | `rooftop-lab --json tutorial show 02` |
| **全文搜索教程** | `.\.venv\Scripts\python.exe -m app.cli --json tutorial search --query "调仓"` | `rooftop-lab --json tutorial search --query "调仓"` |
| **渲染异构 Skill 图** | `.\.venv\Scripts\python.exe -m app.cli --json skill-graph inspect "skills/infra/rooftop-lab-tutorial"` | `rooftop-lab --json skill-graph inspect "skills/infra/rooftop-lab-tutorial"` |
| **查看本地 Skills** | `.\.venv\Scripts\python.exe -m app.cli --json skills list` | `rooftop-lab --json skills list` |
| **检查行情覆盖度** | `.\.venv\Scripts\python.exe -m app.cli --json data coverage` | `rooftop-lab --json data coverage` |
| **自选池增量更新** | `.\.venv\Scripts\python.exe -m app.cli --json data update --scope watchlist --region domestic --yes` | `rooftop-lab --json data update --scope watchlist --region domestic --yes` |
| **执行策略回测** | `.\.venv\Scripts\python.exe -m app.cli --json backtest run data_lake/user_configs/run.json --wait` | `rooftop-lab --json backtest run data_lake/user_configs/run.json --wait` |
| **检索财经资料库** | `.\.venv\Scripts\python.exe -m app.cli --json research context --query "半导体"` | `rooftop-lab --json research context --query "半导体"` |
| **预览事件图推演** | `.\.venv\Scripts\python.exe -m app.cli --json events preview data_lake/user_configs/event.json` | `rooftop-lab --json events preview data_lake/user_configs/event.json` |
| **盘中盯盘快照** | `.\.venv\Scripts\python.exe -m app.cli --json watch snapshot --symbols 510300,600036 --threshold 1.5` | `rooftop-lab --json watch snapshot --symbols 510300,600036 --threshold 1.5` |
| **查看通知通道状态** | `.\.venv\Scripts\python.exe -m app.cli --json mail status` | `rooftop-lab --json mail status` |

> 本章节检索与展示由 L2 算子 `operators/tutorial_helper.py` 提供支持。
