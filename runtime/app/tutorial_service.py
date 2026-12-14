"""Chaptered Heterogeneous Tutorial Service for RoofTop Lab.

Dynamically discovers ``skills/infra/rooftop-lab-tutorial/`` from live disk on every
call (with graceful built-in fallback metadata if tutorial files are not yet present),
exposing:
- ``list_chapters()``: overview, ``manifest.json`` metadata, ordered chapters, and
  heterogeneous graph structure info.
- ``read_chapter(chapter_key)``: flexible lookup by chapter number (``1``, ``01``),
  slug, filename, or title keyword, returning full Markdown + prev/next hints.
- ``search_tutorial(query)``: section-level ranked search across ``SKILL.md`` and
  all ``chapters/*.md`` so Coding Agents can answer user questions accurately.
"""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
import re
from typing import Any, Dict, List, Optional, Tuple

from . import local_skills

TUTORIAL_SLUG = "rooftop-lab-tutorial"

_FALLBACK_OVERVIEW_MD = """---
name: rooftop-lab-tutorial
title: RoofTop Lab 交互式异构分章教程
description: 面向 Coding Agent (DSH) 与跨平台 CLI 的 RoofTop Lab 官方分章实战指南
category: infra_skill
paradigm: heterogeneous_skill
---

# RoofTop Lab 官方交互式教程

欢迎使用 **RoofTop Lab**（支持 Windows 与 macOS 的 Coding Agent 量化投研、事件预测与财经资料库插件及 CLI）。
本教程采用**异构分章 Skill（L0 `SKILL.md` + `manifest.json` → L1 `chapters/*.md`）**架构，支持按章节渐进阅读与全文检索。

## 快速命令

- 列出全部章节：`rooftop-lab tutorial list`
- 阅读指定章节：`rooftop-lab tutorial show 01`
- 检索教程问答：`rooftop-lab tutorial search --query "异构 Skill 可视化"`
"""

_FALLBACK_CHAPTERS: Tuple[Dict[str, Any], ...] = (
    {
        "number": 1,
        "id": "01_architecture_and_dsh_setup",
        "title": "架构总览与 DSH 插件安装配置",
        "summary": "了解 RoofTop Lab 的双平台 Sidecar 架构（Windows + macOS）、4 大主视图、插件设置与 DSH 3 大工具协同方式。",
        "rel_path": "chapters/01_architecture_and_dsh_setup.md",
        "content": (
            "# 第 01 章：架构总览与 DSH 插件安装配置\n\n"
            "## 1. RoofTop Lab 核心定位\n"
            "RoofTop Lab 是专为 Coding Agent（首发支持 DSH）打造的跨平台（Windows + macOS）本地投研 Sidecar 服务与 CLI 工具集。\n\n"
            "## 2. 四大主界面与三大 Agent 工具\n"
            "- **主视图**：总览（`overview`）、回测（`backtest`）、事件预测（`event-forecast`）、财经资料库（`finance-library`）。\n"
            "- **插件设置（Plugin Settings）**：因子&策略市场、Skills 目录、数据与模型管理、通知与系统设置。\n"
            "- **三大统一工具**：`quant-lab`（因子/策略挖掘与回测）、`event-forecast`（事件图谱与情景推演）、`finance-library`（财经资料检索与证据核验）。\n\n"
            "## 3. 启动本地 Sidecar 服务\n"
            "```bash\n"
            "python -m app.server --host 127.0.0.1 --port 18765\n"
            "```\n"
        ),
    },
    {
        "number": 2,
        "id": "02_quant_factor_strategy_backtest",
        "title": "因子、策略挖掘、沙箱回测与盯盘组合",
        "summary": "通过 quant-lab 工具完成市场目录浏览、收藏到本地 user 域、编写/修改策略或因子 Skill、因果回测与实时盯盘。",
        "rel_path": "chapters/02_quant_factor_strategy_backtest.md",
        "content": (
            "# 第 02 章：因子、策略挖掘、沙箱回测与盯盘组合\n\n"
            "## 1. 本地隔离与先收藏后回测原则\n"
            "所有官方推荐因子与策略均保存在只读 `official` 域；调用 `catalog_collect` 收藏后会在 `skills/user/<slug>-user/` 生成本地独立副本，永不被远端推送覆盖。\n\n"
            "## 2. 常用 CLI 与 API 操作\n"
            "- 查看市场目录：`rooftop-lab quant catalog_list`\n"
            "- 查看行情与 K 线：`rooftop-lab quant quotes --symbols 510300,600036`\n"
            "- 预检与运行回测：`rooftop-lab backtest check <config.json>` / `rooftop-lab backtest run <config.json> --wait`\n"
            "- 实时盯盘快照：`rooftop-lab watch snapshot --symbols 510300,CNGB.10Y`\n"
        ),
    },
    {
        "number": 3,
        "id": "03_heterogeneous_skills_and_visualizer",
        "title": "异构 Skill 编写规范与纯 SVG 结构图可视化",
        "summary": "掌握 L0 入口清单、L1 子技能/章节、L2 Python 算子的异构 Skill 目录结构，以及自动触发纯 SVG 1.1 DAG 可视化的规则。",
        "rel_path": "chapters/03_heterogeneous_skills_and_visualizer.md",
        "content": (
            "# 第 03 章：异构 Skill 编写规范与纯 SVG 结构图可视化\n\n"
            "## 1. 什么是异构 Skill（Heterogeneous Skill）\n"
            "- **单节点扁平 Skill**：目录中仅包含单个 `SKILL.md`，`is_heterogeneous == False`，**不会**生成冗余结构图。\n"
            "- **多节点异构 Skill**：包含 `manifest.json`、`subskills/*.md`、`chapters/*.md` 或 `operators/*.py` 等多层组件，`is_heterogeneous == True`。\n\n"
            "## 2. 生成并内嵌纯 SVG 1.1 拓扑图\n"
            "无论查看已注册 Skill 还是任意本地目录下的 `SKILL.md` / 算子文件，均可一键渲染纯 SVG 结构图（无 `<foreignObject>`，原生支持 DSH Chat 图片内嵌与点击放大）：\n"
            "```bash\n"
            "rooftop-lab --json skill-graph inspect <skill_id_or_path>\n"
            "```\n"
        ),
    },
    {
        "number": 4,
        "id": "04_event_forecast_and_simulation",
        "title": "因果事件图谱、多角色推演与历史案例回放",
        "summary": "使用 event-forecast 工具查询或构建事件因果图谱、运行多角色博弈推演，并在严格信息截止日下评测历史案例。",
        "rel_path": "chapters/04_event_forecast_and_simulation.md",
        "content": (
            "# 第 04 章：因果事件图谱、多角色推演与历史案例回放\n\n"
            "## 1. 因果事件图谱（Event Graphs）\n"
            "- 列出事件图谱：`rooftop-lab event-forecast graphs_list`\n"
            "- 查看图谱节点与证据边：`rooftop-lab event-forecast graph_detail --graph-id <ID>`\n\n"
            "## 2. 多角色情景推演与固定截止日历史案例\n"
            "- 历史回放案例（`ai_2026`、`iran_2026`）严格锁定 cutoff 日期之前的公开一手信源，杜绝事后视角偏差：\n"
            "```bash\n"
            "rooftop-lab cases list\n"
            "rooftop-lab cases summary ai_2026\n"
            "```\n"
        ),
    },
    {
        "number": 5,
        "id": "05_finance_library_and_evidence",
        "title": "财经资料库、语义检索与视频图文证据",
        "summary": "使用 finance-library 工具进行精确/向量语义检索、调阅研报公告与视频图文证据，区分事实、观点与假设。",
        "rel_path": "chapters/05_finance_library_and_evidence.md",
        "content": (
            "# 第 05 章：财经资料库、语义检索与视频图文证据\n\n"
            "## 1. 多源资料检索与阅读\n"
            "财经资料库整合券商研报、基金公告、宏观日历与深度视频图文解读：\n"
            "- 精确或语义检索：`rooftop-lab finance-library search --query \"半导体库存周期\" --mode exact`\n"
            "- 读取单篇资料全文与实体标签：`rooftop-lab finance-library read_document --id <DOC_ID>`\n"
            "- 聚合投研上下文：`rooftop-lab research context --query \"国债收益率利差\"`\n"
        ),
    },
)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _discover_tutorial_dir() -> Optional[Path]:
    """Locate ``rooftop-lab-tutorial`` live on disk across all infra skill paths."""
    root = _repo_root()
    candidates: List[Path] = [
        root / "skills" / "infra" / TUTORIAL_SLUG,
        root / "skills" / "infra" / f"{TUTORIAL_SLUG}-infra",
    ]
    try:
        inf_root = local_skills.infra_domain_root()
        candidates.extend([
            inf_root / TUTORIAL_SLUG,
            inf_root / f"{TUTORIAL_SLUG}-infra",
        ])
    except Exception:
        pass
    candidates.extend([
        root / "CLI" / "skills" / "infra" / TUTORIAL_SLUG,
        root / "skills" / TUTORIAL_SLUG,
    ])
    for cand in candidates:
        try:
            if cand.is_dir() and ((cand / "SKILL.md").is_file() or (cand / "manifest.json").is_file() or (cand / "chapters").is_dir()):
                return cand.resolve()
        except OSError:
            continue
    return None


def _extract_md_title_and_summary(md_text: str, fallback_title: str) -> Tuple[str, str]:
    fm = local_skills._frontmatter(md_text)
    title = str(fm.get("title") or "").strip()
    summary = str(fm.get("description") or fm.get("summary") or "").strip()

    body = re.sub(r"^---\s*\n.*?\n---\s*\n", "", md_text or "", count=1, flags=re.S)
    if not title:
        m_h1 = re.search(r"(?m)^#\s+(.+?)\s*$", body)
        if m_h1:
            title = m_h1.group(1).strip()
    if not summary:
        for line in body.splitlines():
            s = line.strip()
            if not s or s.startswith(("#", "```", "---", "|", "![", ">")):
                continue
            s_clean = re.sub(r"^[-*+]\s+", "", s)
            s_clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s_clean)
            s_clean = re.sub(r"[`*_]+", "", s_clean).strip()
            if len(s_clean) >= 8:
                summary = s_clean[:220]
                break
    return (title or fallback_title), summary


def _parse_chapter_number(raw_num: Any, slug_or_name: str, default_idx: int) -> int:
    if isinstance(raw_num, int) and raw_num > 0:
        return raw_num
    if isinstance(raw_num, str) and raw_num.strip().isdigit():
        return int(raw_num.strip())
    m = re.match(r"^(?:ch(?:apter)?[-_]?)?0*(\d+)", slug_or_name.strip(), flags=re.IGNORECASE)
    if m:
        return int(m.group(1))
    return default_idx


def _load_live_tutorial() -> Dict[str, Any]:
    """Load tutorial manifest, overview SKILL.md, and ordered chapters live from disk (or fallback)."""
    tdir = _discover_tutorial_dir()
    if tdir is None:
        chapters_out = []
        for ch in _FALLBACK_CHAPTERS:
            chapters_out.append({
                "id": ch["id"],
                "number": ch["number"],
                "number_label": f"{ch['number']:02d}",
                "title": ch["title"],
                "summary": ch["summary"],
                "rel_path": ch["rel_path"],
                "path": ch["rel_path"],
                "cli_command": f"rooftop-lab tutorial show {ch['number']:02d}",
                "_content": ch["content"],
            })
        return {
            "source": "fallback",
            "skill_dir": None,
            "title": "RoofTop Lab 交互式异构分章教程",
            "description": "面向 Coding Agent (DSH) 与跨平台 CLI 的 RoofTop Lab 官方分章实战指南",
            "overview_markdown": _FALLBACK_OVERVIEW_MD,
            "manifest": {
                "skill_id": TUTORIAL_SLUG,
                "title": "RoofTop Lab 交互式异构分章教程",
                "paradigm": "heterogeneous_skill",
                "chapters": [c["rel_path"] for c in chapters_out],
            },
            "chapters": chapters_out,
        }

    skill_md_path = tdir / "SKILL.md"
    overview_md = (
        skill_md_path.read_text(encoding="utf-8-sig", errors="replace")
        if skill_md_path.is_file()
        else _FALLBACK_OVERVIEW_MD
    )
    ov_title, ov_summary = _extract_md_title_and_summary(overview_md, "RoofTop Lab 交互式异构分章教程")

    manifest: Dict[str, Any] = {}
    mf_path = tdir / "manifest.json"
    if mf_path.is_file():
        try:
            loaded = json.loads(mf_path.read_text(encoding="utf-8-sig", errors="replace"))
            if isinstance(loaded, dict):
                manifest = loaded
        except Exception:
            manifest = {}

    title = str(manifest.get("title") or ov_title).strip()
    description = str(manifest.get("description") or manifest.get("summary") or ov_summary).strip()

    # Discover chapter files from manifest `chapters` (if present) + any `.md` files in `chapters/` (or `subskills/`)
    manifest_entries: List[Dict[str, Any]] = []
    raw_mf_chapters = manifest.get("chapters")
    if isinstance(raw_mf_chapters, list):
        for item in raw_mf_chapters:
            if isinstance(item, str) and item.strip():
                manifest_entries.append({"file": item.strip()})
            elif isinstance(item, dict):
                manifest_entries.append(item)

    seen_rel: set[str] = set()
    chapters_raw: List[Dict[str, Any]] = []

    def _register_chapter_file(fp: Path, meta_hint: Optional[Dict[str, Any]] = None) -> None:
        if not fp.is_file() or fp.name.startswith("."):
            return
        try:
            rel = fp.resolve().relative_to(tdir).as_posix()
        except ValueError:
            return
        if rel.lower() == "skill.md" or rel in seen_rel:
            return
        seen_rel.add(rel)
        try:
            md_txt = fp.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            md_txt = ""
        hint = meta_hint or {}
        stem = PurePosixPath(rel).stem
        ch_id = str(hint.get("id") or hint.get("slug") or stem).strip()
        ext_title, ext_sum = _extract_md_title_and_summary(md_txt, ch_id)
        ch_title = str(hint.get("title") or ext_title).strip()
        ch_sum = str(hint.get("summary") or hint.get("description") or ext_sum).strip()
        num = _parse_chapter_number(
            hint.get("number") or hint.get("order") or hint.get("index"),
            stem,
            len(chapters_raw) + 1,
        )
        cli_cmd = str(hint.get("cli_command") or f"rooftop-lab tutorial show {ch_id}").strip()
        chapters_raw.append({
            "id": ch_id,
            "number": num,
            "number_label": f"{num:02d}",
            "title": ch_title,
            "summary": ch_sum,
            "rel_path": rel,
            "path": fp.resolve().as_posix(),
            "cli_command": cli_cmd,
            "_content": md_txt,
        })

    for m_item in manifest_entries:
        rel_cand = str(m_item.get("path") or m_item.get("file") or "").strip().lstrip("./")
        if not rel_cand and m_item.get("id"):
            cid = str(m_item["id"]).strip()
            rel_cand = f"chapters/{cid}.md" if not cid.endswith(".md") else f"chapters/{cid}"
        if rel_cand:
            cand_fp = (tdir / rel_cand).resolve()
            if cand_fp.is_relative_to(tdir) and cand_fp.is_file():
                _register_chapter_file(cand_fp, m_item)

    for folder_name in ("chapters", "subskills"):
        cdir = tdir / folder_name
        if cdir.is_dir():
            for fp in sorted(cdir.glob("*.md")):
                _register_chapter_file(fp)

    if not chapters_raw:
        # Directory exists on disk, but chapter files are still being written; expose fallback chapters gracefully
        for ch in _FALLBACK_CHAPTERS:
            chapters_raw.append({
                "id": ch["id"],
                "number": ch["number"],
                "number_label": f"{ch['number']:02d}",
                "title": ch["title"],
                "summary": ch["summary"],
                "rel_path": ch["rel_path"],
                "path": (tdir / ch["rel_path"]).resolve().as_posix(),
                "cli_command": f"rooftop-lab tutorial show {ch['number']:02d}",
                "_content": ch["content"],
            })

    chapters_raw.sort(key=lambda c: (int(c["number"]), c["rel_path"]))
    return {
        "source": "disk",
        "skill_dir": tdir.as_posix(),
        "title": title,
        "description": description,
        "overview_markdown": overview_md,
        "manifest": manifest or {"skill_id": TUTORIAL_SLUG, "title": title, "paradigm": "heterogeneous_skill"},
        "chapters": chapters_raw,
    }


def _public_chapter(ch: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in ch.items() if not k.startswith("_")}


def list_chapters(*, render_svg: bool = True) -> Dict[str, Any]:
    """Return tutorial overview, ``manifest.json`` metadata, ordered chapters, and heterogeneous graph info."""
    bundle = _load_live_tutorial()
    chapters_pub = [_public_chapter(c) for c in bundle["chapters"]]

    graph_info: Dict[str, Any] = {
        "is_heterogeneous": True,
        "node_count": len(chapters_pub) + 2,
        "edge_count": len(chapters_pub) + 1,
        "svg_path": None,
        "markdown_embed": "",
    }
    if bundle["skill_dir"]:
        try:
            from . import skill_visualizer
            vis = skill_visualizer.visualize_skill(bundle["skill_dir"], write_svg=render_svg)
            graph_info = {
                "is_heterogeneous": bool(vis.get("is_heterogeneous")),
                "should_render": bool(vis.get("should_render")),
                "node_count": int(vis.get("node_count") or 0),
                "edge_count": int(vis.get("edge_count") or 0),
                "svg_path": vis.get("svg_path"),
                "topology_summary": vis.get("topology_summary", ""),
                "markdown_embed": vis.get("markdown_embed", ""),
            }
        except Exception:
            pass

    return {
        "ok": True,
        "tutorial_id": TUTORIAL_SLUG,
        "source": bundle["source"],
        "skill_dir": bundle["skill_dir"],
        "title": bundle["title"],
        "description": bundle["description"],
        "manifest": bundle["manifest"],
        "chapter_count": len(chapters_pub),
        "chapters": chapters_pub,
        "overview_preview": "\n".join(bundle["overview_markdown"].splitlines()[:30]),
        "graph": graph_info,
    }


def read_chapter(chapter_key: Any) -> Dict[str, Any]:
    """Match a tutorial chapter by number (``1``, ``01``), slug, path, or title keyword."""
    raw = str(chapter_key if chapter_key is not None else "").strip()
    bundle = _load_live_tutorial()
    chapters = bundle["chapters"]

    if not raw or raw.lower() in ("0", "00", "overview", "index", "intro", "skill", "skill.md"):
        first_hint = _public_chapter(chapters[0]) if chapters else None
        return {
            "ok": True,
            "tutorial_id": TUTORIAL_SLUG,
            "source": bundle["source"],
            "is_overview": True,
            "chapter": {
                "id": "overview",
                "number": 0,
                "number_label": "00",
                "title": bundle["title"],
                "summary": bundle["description"],
                "rel_path": "SKILL.md",
                "path": f"{bundle['skill_dir']}/SKILL.md" if bundle["skill_dir"] else "SKILL.md",
                "cli_command": "rooftop-lab tutorial list",
            },
            "content": bundle["overview_markdown"],
            "prev_chapter": None,
            "next_chapter": (
                {k: first_hint[k] for k in ("id", "number", "number_label", "title", "cli_command")}
                if first_hint
                else None
            ),
        }

    key_low = raw.lower()
    if key_low.endswith(".md"):
        key_low = PurePosixPath(key_low).stem.lower()
    num_match = re.fullmatch(r"(?:ch(?:apter)?[-_\s]*)?0*([1-9]\d*)", key_low)
    wanted_num = int(num_match.group(1)) if num_match else None

    matched_idx: Optional[int] = None

    # 1. Exact number match
    if wanted_num is not None:
        for idx, ch in enumerate(chapters):
            if int(ch["number"]) == wanted_num:
                matched_idx = idx
                break

    # 2. Exact id / filename stem match
    if matched_idx is None:
        for idx, ch in enumerate(chapters):
            stem = PurePosixPath(ch["rel_path"]).stem.lower()
            if key_low in (ch["id"].lower(), stem, ch["rel_path"].lower()):
                matched_idx = idx
                break

    # 3. Slug prefix / substring match
    if matched_idx is None:
        key_norm = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "-", key_low).strip("-")
        for idx, ch in enumerate(chapters):
            cid_norm = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "-", ch["id"].lower()).strip("-")
            if key_norm and (key_norm in cid_norm or cid_norm.endswith(key_norm)):
                matched_idx = idx
                break

    # 4. Title or summary keyword match
    if matched_idx is None:
        best_score = 0
        for idx, ch in enumerate(chapters):
            title_l = ch["title"].lower()
            sum_l = ch["summary"].lower()
            sc = (4 if key_low in title_l else 0) + (2 if key_low in sum_l else 0)
            if sc > best_score:
                best_score = sc
                matched_idx = idx

    if matched_idx is None:
        avail = ", ".join(f"{c['number_label']} ({c['id']})" for c in chapters)
        raise ValueError(f"未找到匹配的教程章节：{raw}。可用章节：{avail}")

    target = chapters[matched_idx]
    prev_ch = chapters[matched_idx - 1] if matched_idx > 0 else None
    next_ch = chapters[matched_idx + 1] if matched_idx + 1 < len(chapters) else None

    def _adj_hint(c: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if c is None:
            return None
        return {
            "id": c["id"],
            "number": c["number"],
            "number_label": c["number_label"],
            "title": c["title"],
            "cli_command": c["cli_command"],
        }

    return {
        "ok": True,
        "tutorial_id": TUTORIAL_SLUG,
        "source": bundle["source"],
        "is_overview": False,
        "chapter": _public_chapter(target),
        "content": target["_content"],
        "prev_chapter": _adj_hint(prev_ch),
        "next_chapter": _adj_hint(next_ch),
    }


def _tokenize_query(q: str) -> List[str]:
    clean = str(q or "").strip().lower()
    if not clean:
        return []
    tokens: List[str] = []
    # ASCII / number words
    for w in re.findall(r"[a-z0-9_.\-]+", clean):
        if len(w) >= 2 and w not in tokens:
            tokens.append(w)
    # Contiguous CJK chunks + 2-char bigrams for flexible Chinese recall
    for cjk in re.findall(r"[\u4e00-\u9fff]+", clean):
        if cjk not in tokens:
            tokens.append(cjk)
        if len(cjk) > 2:
            for i in range(len(cjk) - 1):
                bg = cjk[i : i + 2]
                if bg not in tokens:
                    tokens.append(bg)
    return tokens[:24]


def _split_md_sections(md_text: str, default_heading: str) -> List[Tuple[str, str]]:
    body = re.sub(r"^---\s*\n.*?\n---\s*\n", "", md_text or "", count=1, flags=re.S).strip()
    if not body:
        return []
    matches = list(re.finditer(r"(?m)^(#{1,3})\s+(.+?)\s*$", body))
    if not matches:
        return [(default_heading, body)]
    sections: List[Tuple[str, str]] = []
    if matches[0].start() > 0:
        preamble = body[: matches[0].start()].strip()
        if preamble:
            sections.append((default_heading, preamble))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        sec_title = m.group(2).strip()
        sec_body = body[m.start() : end].strip()
        sections.append((sec_title, sec_body))
    return sections


def search_tutorial(query: str, *, limit: int = 8) -> Dict[str, Any]:
    """Search across ``SKILL.md`` and all ``chapters/*.md`` and return ranked sections/snippets."""
    q_raw = str(query or "").strip()
    if not q_raw:
        raise ValueError("缺少检索关键词 query")
    q_low = q_raw.lower()
    tokens = _tokenize_query(q_raw)
    max_items = max(1, min(int(limit or 8), 25))

    bundle = _load_live_tutorial()
    docs_to_scan: List[Dict[str, Any]] = [
        {
            "id": "overview",
            "number": 0,
            "number_label": "00",
            "title": bundle["title"],
            "path": f"{bundle['skill_dir']}/SKILL.md" if bundle["skill_dir"] else "SKILL.md",
            "cli_command": "rooftop-lab tutorial show overview",
            "content": bundle["overview_markdown"],
        }
    ]
    for ch in bundle["chapters"]:
        docs_to_scan.append({
            "id": ch["id"],
            "number": ch["number"],
            "number_label": ch["number_label"],
            "title": ch["title"],
            "path": ch["path"],
            "cli_command": ch["cli_command"],
            "content": ch["_content"],
        })

    scored_hits: List[Dict[str, Any]] = []
    for doc in docs_to_scan:
        ch_title_low = doc["title"].lower()
        for sec_heading, sec_text in _split_md_sections(doc["content"], doc["title"]):
            sec_h_low = sec_heading.lower()
            sec_t_low = sec_text.lower()
            score = 0.0
            if q_low in sec_h_low:
                score += 12.0
            if q_low in ch_title_low:
                score += 8.0
            if q_low in sec_t_low:
                score += 10.0 + min(6.0, sec_t_low.count(q_low) * 1.5)
            for tok in tokens:
                weight = 2.5 if len(tok) >= 3 else 1.2
                if tok in sec_h_low:
                    score += weight * 2.2
                if tok in ch_title_low:
                    score += weight * 1.4
                cnt = sec_t_low.count(tok)
                if cnt:
                    score += weight * min(3, cnt)
            if score <= 0:
                continue

            # Extract best matching snippet around first query/token occurrence
            pos = sec_t_low.find(q_low)
            if pos < 0:
                for tok in tokens:
                    pos = sec_t_low.find(tok)
                    if pos >= 0:
                        break
            start = max(0, (pos if pos >= 0 else 0) - 80)
            snippet = sec_text[start : start + 360].strip()
            if start > 0:
                snippet = "…" + snippet
            if start + 360 < len(sec_text):
                snippet = snippet + "…"

            scored_hits.append({
                "chapter_id": doc["id"],
                "chapter_number": doc["number"],
                "chapter_number_label": doc["number_label"],
                "chapter_title": doc["title"],
                "section_heading": sec_heading,
                "score": round(score, 2),
                "snippet": snippet,
                "path": doc["path"],
                "cli_command": doc["cli_command"],
            })

    scored_hits.sort(key=lambda x: (-x["score"], x["chapter_number"]))
    return {
        "ok": True,
        "tutorial_id": TUTORIAL_SLUG,
        "source": bundle["source"],
        "query": q_raw,
        "total_matches": len(scored_hits),
        "results": scored_hits[:max_items],
    }


def dispatch_tutorial_action(
    action: str = "list",
    *,
    chapter: str = "",
    query: str = "",
    limit: int = 8,
) -> Dict[str, Any]:
    act = str(action or "list").strip().lower()
    if act in ("list", "chapters", "index"):
        return list_chapters(render_svg=True)
    if act in ("show", "read", "chapter", "get"):
        return read_chapter(chapter or "overview")
    if act in ("search", "find", "query"):
        return search_tutorial(query, limit=limit)
    raise ValueError(f"未知 tutorial 操作：{action}（支持 list | show | search）")
