# L1 子技能规范：异构 Skill 分层 DAG 拓扑与 DSH 跨平台 SVG 渲染标准

本规范定义 **RoofTop Lab** 异构 Skill 的严格判定逻辑、`L0 → L1 → L2（→ L3）` 视觉层级映射，以及面向 **DSH**（Windows 与 macOS）Markdown 消息流的内联纯 SVG 1.1 渲染要求，由底层算子 `operators/render_structure.py`（及内核模块 `app.skill_visualizer`）执行。

---

## 1. 异构 Skill 严格判定准则（Heterogeneity Detection Rules）

在扫描目标 Skill 目录时，首先剔除系统隐藏元数据与缓存产物（`.skill_domain.json`、`.skill_origin.json`、`.DS_Store`、`Thumbs.db`、`__pycache__/`、`*.pyc`）：

1. **非异构（单节点扁平 Skill，`is_heterogeneous = false`）**：
   - 过滤后目录内**仅存在唯一文件 `SKILL.md`**，没有任何 `manifest.json`、没有任何子目录文档（`subskills/`、`chapters/`、`references/`、`docs/`、`rules/`），也没有任何代码脚本（`operators/`、`scripts/`、`*.py`、`*.sh`、`*.ps1`、`*.ts`）。
   - 此时 `should_render = false`、`svg_path = null`、`markdown_embed = ""`，**不落盘任何 SVG 文件，也不在 DSH 回复中渲染结构图**。

2. **异构（多节点分层 Skill，`is_heterogeneous = true`）**：
   - 只要满足以下任一条件，即判定为异构 Skill：
     - 含有 `manifest.json` 结构编排清单；
     - 含有 `subskills/*`、`chapters/*`、`references/*`、`docs/*`、`modules/*` 或 `rules/*` 子文档；
     - 含有 `operators/*`、`scripts/*` 或 `generated_strategy.py` / `generated_factor.py` / `generated_analysis.py` 等可执行算子与代码文件；
     - 目录内可见有效文件节点总数 `> 1`。
   - 此时 `should_render = true`，自动构建有向无环图（DAG）并生成内容寻址的纯 SVG 1.1 结构图。

---

## 2. L0 → L1 → L2（→ L3）视觉分层体系

| 拓扑层级 | 包含节点类型 | 角色徽章与主题色 | 有向边连接语义 |
| :--- | :--- | :--- | :--- |
| **L0 · 入口与清单** | `SKILL.md`、`manifest.json`（及根目录配置） | `L0 入口文档`（皇家蓝 `#2563eb`）<br>`L0 结构清单`（紫罗兰 `#7c3aed`） | `SKILL.md` 指向 `manifest.json`（清单边），并向下游 L1 模块发出路由/章节调度边。 |
| **L1 · 子技能与章节** | `subskills/L1_*.md`、`subskills/*.md`、`chapters/*.md`、`references/*.md` | `L1 领域子技能` / `L1 教程章节`（翡翠绿 `#059669`） | 承接 L0 路由，按领域模块或教学章节拆分知识，并指向细化规则或底层 Python 算子。 |
| **L2 · 细化规则模块**<br>*(仅双层子技能策略启用)* | `subskills/L2_*.md`（当同时存在 `L1_*` 与 `L2_*` 时独立成列） | `L2 规则子模块`（青碧色 `#0d9488`） | 承接对应 L1 领域模块（`L1 -> L2` 细化规则），向下绑定确定性量化算子。 |
| **L2 / L3 · 算子与校验** | `operators/*.py`、`generated_*.py`、`scripts/*`、`code_verification.json` | `算子模块 / 生成执行脚本`（琥珀橙 `#ea580c`）<br>`静态语法校验`（天青蓝 `#0284c7`） | 由上游 L1/L2 文档或清单指向 `.py` 算子（调用算子 / 代码合成），再由代码指向 `code_verification.json`（静态语法与无未来函数校验）。 |

---

## 3. DSH Markdown 跨平台本地 SVG 渲染规范（Windows & macOS）

为了保证生成的结构图在 **DSH** 聊天窗口中 100% 稳定加载、无字体丢失、无 HTML 沙箱裁剪并支持点击灯箱放大：

1. **纯 SVG 1.1 原生图元（Zero `<foreignObject>`）**：
   - 浏览器与 Electron/WebView 的 `<img>` 标签会出于安全策略屏蔽 `<foreignObject>` 内的 HTML DOM。因此结构图必须 100% 采用原生 SVG `<rect>`、`<path>` 三次贝塞尔有向曲线、`<marker>` 箭头与 CJK 安全的 `<text>/<tspan>` 折行排版，并自带浅色不透明画布底板，在 DSH 深色与浅色主题下均清晰可读。

2. **内容指纹防缓存文件名**：
   - 输出文件统一写入 `<DATA_LAKE>/skill_graphs/<safe_slug>-<content_hash8>.svg`。
   - 一旦修改了异构 Skill 的任何节点或增删了子模块，`<content_hash8>` 会立即变化，确保 DSH 聊天流不会命中旧图缓存，甚至支持修改前后双图直观对比。

3. **Windows 与 macOS 本地路径正斜杠规范**：
   - Markdown 图片括号内必须使用 **POSIX 正斜杠（`/`）绝对路径**，**不加 `file://` 前缀**，且严禁出现反斜杠 `\`（避免 `\s`、`\t`、`\u` 被 Markdown 转义破坏路径）：
     - **Windows 示例**：`![RoofTop Lab 章节化交互教程 异构 Skill 结构图](K:/rooftop-investment-harness/data_lake/skill_graphs/rooftop-lab-tutorial-8f3c1a2b.svg)` 或 `C:/Users/Alice/.../skill_graphs/...svg`
     - **macOS 示例**：`![RoofTop Lab 章节化交互教程 异构 Skill 结构图](/Users/alice/Library/Application Support/RoofTopInvestment/data_lake/skill_graphs/rooftop-lab-tutorial-8f3c1a2b.svg)`
   - 图片语句必须独立占一行段落，不得放入代码块或行内反引号中。

---

## 4. L2 渲染算子调用约定

由 `operators/render_structure.py` 提供命令行与模块化 JSON 输出：

```bash
python skills/infra/rooftop-skill-visualizer/operators/render_structure.py "rooftop-lab-tutorial"
```

标准 JSON 输出字段：
- `is_heterogeneous` (`bool`)：是否为多节点异构 Skill；
- `should_render` (`bool`)：是否需要在 DSH 回复中嵌入可视化结构图；
- `svg_path` (`str | null`)：POSIX 正斜杠绝对路径（单节点 Skill 为 `null`）；
- `markdown_embed` (`str`)：可直接粘贴进 Agent 回复正文的完整 Markdown 图片 + 拓扑摘要段落。
