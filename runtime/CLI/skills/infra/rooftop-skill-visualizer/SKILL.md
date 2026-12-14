---
name: rooftop-skill-visualizer
title: "异构 Skill 可视化结构渲染器"
description: "Infra skill for DSH: whenever viewing, inspecting, creating, or modifying any Skill, automatically detect whether it is a heterogeneous skill (more than a single SKILL.md) and embed its rendered L0/L1/L2 visual DAG SVG structure directly in the Agent reply to the user."
domain: infra
---

# RoofTop Lab 异构 Skill 结构可视化器（DSH 强制输出契约）

本 Skill 是 **RoofTop Lab** 面向 **DSH**（Coding Agent App）的基础设施域（`infra`）异构 Skill，将原 Skills 页面展示异构 Skill 分层拓扑的能力沉淀为 Agent 对话原生能力：让用户在 DSH 上**每次查看、创建或修改非单一 `SKILL.md` 的异构 Skill 时**，都能在 Agent 回复正文中直接看到高清、可点击放大的 **L0 / L1 / L2 有向无环图（DAG）可视化结构**。

分层视觉规范与跨平台路径规则详见 L1 子技能文档 [subskills/heterogeneous_dag_spec.md](subskills/heterogeneous_dag_spec.md)，组件编排清单见 [manifest.json](manifest.json)。

---

## Mandatory DSH Output Contract（DSH Agent 强制执行与输出契约）

### 1. 触发条件（Trigger Condition）
**每一次（Every time）** 用户在 DSH 中请求对任意 Skill（无论位于 `skills/user/*`、`skills/official/*`、`skills/infra/*` 还是本地任意目录）执行以下任一操作时，**必须**触发本 Skill：
- **查看类（View / Inspect）**：查看、检查、读取、分析、讲解某个 Skill 的内容、模块或架构；
- **修改与构建类（Modify / Create）**：新建、修改、编辑、重构、迁移某个 Skill，或为其增删 `subskills/*`、`chapters/*`、`operators/*`、`manifest.json`、`.py` 脚本。

### 2. 检测与 SVG 渲染执行方式（Execution Step）
按优先级使用以下任一等价入口获取结构检测与 SVG 渲染结果：

1. **统一跨平台 CLI（推荐，Windows & macOS 通用）**：
   ```bash
   python -m app.cli --json skill-graph inspect "<skill_dir_or_id>"
   ```
   *(或已配置全局命令时执行 `rooftop-lab --json skill-graph inspect "<skill_dir_or_id>"`)*
2. **直调本 Skill 的 L2 独立渲染算子**：
   ```bash
   python skills/infra/rooftop-skill-visualizer/operators/render_structure.py "<skill_dir_or_id>"
   ```
3. **复用工具/Hook 返回字段**：直接读取 `rooftop_quant_lab` 返回体或 DSH Post-Tool Hook 已注入的 `visualization` 字段（含 `is_heterogeneous`、`should_render`、`svg_path`、`markdown_embed`）。

> **修改后重绘铁律（Post-Edit Re-render Rule）**：当创建或修改异构 Skill 时，**必须在所有文件写入/保存完成之后**重新运行一次可视化器，以确保生成的带内容哈希 SVG（`<slug>-<hash8>.svg`）与节点统计 100% 反映修改后的最新结构！

### 3. 严格异构过滤规则（Strict Filter Rule）

根据返回的 `is_heterogeneous`（及 `should_render`）布尔值严格分支处理：

- **情况 A：`is_heterogeneous == false`（单文件扁平 Skill）**
  - 该 Skill 仅由**单个 `SKILL.md` 文件**组成（不含 `manifest.json`、不含 `subskills/*` 或 `chapters/*`、不含 `operators/*` 或任何 `.py` 脚本，可见文件节点数 `<= 1`）。
  - **严禁**输出任何可视化结构图、占位图片链接或多余的单节点拓扑框，直接简洁回答 `SKILL.md` 的业务内容即可。

- **情况 B：`is_heterogeneous == true`（多节点异构 Skill）**
  - 该 Skill 包含 `manifest.json`、`subskills/*`、`chapters/*`、`references/*`、`operators/*`、`.py` 代码算子或多个模块节点。
  - **必须（MUST）** 在最终回复给用户的 Markdown 正文中，**单独成段**嵌入以下标准 Markdown 本地图片语法（严禁包裹在代码块 ```` ``` ```` 内，且路径必须使用正斜杠 `/`、不加 `file://` 前缀）：

    ```markdown
    ![<Skill Name> 异构 Skill 结构图](<svg_path>)
    ```

  - DSH 对话渲染器（`AssistantMarkdown`）会自动将该本地 SVG 内联渲染为带圆角卡片与点击灯箱放大（Lightbox）的交互式架构预览图。
  - 在图片下方紧跟一段精炼的 **L0 → L1 → L2（→ L3）分层节点与有向依赖边摘要**，向用户清晰说明入口清单、子模块/章节与底层 Python 算子之间的调用链路。
