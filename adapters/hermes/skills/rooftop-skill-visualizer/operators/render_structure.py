#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""L2 cross-platform operator for `skills/infra/rooftop-skill-visualizer/`.

Inspects a target Skill directory or registered Skill ID on Windows & macOS,
enforces the Strict Heterogeneity Rule (single `SKILL.md` -> `should_render=False`),
renders a pure standalone SVG 1.1 L0/L1/L2 DAG for heterogeneous skills via
`app.skill_visualizer` (with a built-in zero-dependency standalone SVG fallback),
and prints JSON `{is_heterogeneous, should_render, svg_path, markdown_embed, ...}`.

Usage:
    python skills/infra/rooftop-skill-visualizer/operators/render_structure.py "<skill_dir_or_id>"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape as _xml_escape


THIS_FILE = Path(__file__).resolve()
SKILL_ROOT = THIS_FILE.parents[1]
REPO_ROOT = THIS_FILE.parents[4] if len(THIS_FILE.parents) >= 5 else SKILL_ROOT.parent

_IGNORED = frozenset({
    ".DS_Store",
    ".gitkeep",
    ".gitignore",
    "Thumbs.db",
    "desktop.ini",
    ".skill_origin.json",
    ".skill_origin.json.tmp",
    ".skill_domain.json",
    ".skill_domain.json.tmp",
})
_SUB_DIRS = frozenset({"subskills", "chapters", "references", "docs", "modules", "rules", "notes"})
_OP_DIRS = frozenset({"operators", "scripts", "tools", "bin", "src"})
_CODE_EXTS = frozenset({".py", ".js", ".ts", ".sh", ".ps1", ".sql"})


def _configure_utf8_stdio() -> None:
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _esc(text: Any) -> str:
    return _xml_escape(str(text if text is not None else ""), {'"': "&quot;", "'": "&apos;"})


def _try_app_visualizer(target: str, *, write_svg: bool = True) -> Optional[Dict[str, Any]]:
    """Prefer canonical `app.skill_visualizer.visualize_skill` when running inside repo."""
    repo_str = str(REPO_ROOT)
    if (REPO_ROOT / "app" / "skill_visualizer.py").is_file() and repo_str not in sys.path:
        sys.path.insert(0, repo_str)
    try:
        from app import skill_visualizer  # type: ignore
        return skill_visualizer.visualize_skill(target, write_svg=write_svg)
    except ImportError:
        return None


# ---------------------------------------------------------------------------
# Self-contained zero-dependency fallback (when invoked outside `app.*`)
# ---------------------------------------------------------------------------

def _resolve_fallback_dir(target: str) -> Path:
    raw = str(target or "").strip().strip('"').strip("'")
    candidates = [
        Path(raw).expanduser(),
        REPO_ROOT / raw,
        REPO_ROOT / "skills" / "infra" / raw,
        REPO_ROOT / "skills" / "infra" / f"{raw}-infra",
        REPO_ROOT / "skills" / "user" / raw,
        REPO_ROOT / "skills" / "user" / f"{raw}-user",
        REPO_ROOT / "skills" / "official" / raw,
        REPO_ROOT / "skills" / "official" / f"{raw}-official",
    ]
    for cand in candidates:
        try:
            if cand.exists():
                resolved = cand.resolve()
                return resolved if resolved.is_dir() else resolved.parent
        except OSError:
            continue
    raise FileNotFoundError(f"未找到指定 Skill 目录或标识: {target}")


def _collect_files(skill_dir: Path) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for fp in sorted(skill_dir.rglob("*")):
        if not fp.is_file() or fp.name in _IGNORED or fp.name.startswith("."):
            continue
        if fp.suffix.lower() in (".pyc", ".pyo"):
            continue
        rel = fp.relative_to(skill_dir).as_posix()
        if any(part.startswith(".") or part == "__pycache__" for part in rel.split("/")):
            continue
        raw = fp.read_bytes()
        items.append({
            "path": rel,
            "size": len(raw),
            "sha1": hashlib.sha1(raw).hexdigest(),
        })
    return items[:160]


def _classify_fallback_node(rel: str) -> Tuple[int, str, str]:
    low = rel.lower()
    pp = PurePosixPath(rel)
    ext = pp.suffix.lower()
    top = rel.split("/", 1)[0].lower() if "/" in rel else ""
    if low == "skill.md":
        return 0, "L0 入口文档", "#2563eb"
    if pp.name.lower() == "manifest.json":
        return 0, "L0 结构清单", "#7c3aed"
    if top in _OP_DIRS or ext in _CODE_EXTS:
        return 2, "L2 算子/脚本", "#ea580c"
    if pp.name.lower() == "code_verification.json":
        return 2, "L2 沙箱校验", "#0284c7"
    if top in _SUB_DIRS or ext in (".md", ".txt"):
        lbl = "L1 教程章节" if top == "chapters" else "L1 子技能模块"
        return 1, lbl, "#059669"
    return 2, "L2 附属配置", "#64748b"


def _render_fallback_svg(skill_name: str, nodes: List[Dict[str, Any]], edges: List[Dict[str, str]]) -> str:
    by_layer: Dict[int, List[Dict[str, Any]]] = {}
    for n in nodes:
        by_layer.setdefault(int(n["layer"]), []).append(n)
    layers = sorted(by_layer.keys())
    max_rows = max((len(v) for v in by_layer.values()), default=1)
    node_w, node_h, col_gap, row_gap = 220, 68, 76, 16
    pad_x, pad_top = 36, 92
    width = max(760, pad_x * 2 + len(layers) * node_w + max(0, len(layers) - 1) * col_gap)
    height = max(280, pad_top + max_rows * node_h + max(0, max_rows - 1) * row_gap + 42)

    coords: Dict[str, Dict[str, float]] = {}
    for col_idx, ly in enumerate(layers):
        col_x = pad_x + col_idx * (node_w + col_gap)
        for row_idx, n in enumerate(by_layer[ly]):
            row_y = pad_top + row_idx * (node_h + row_gap)
            coords[n["id"]] = {"x": float(col_x), "y": float(row_y), "w": float(node_w), "h": float(node_h)}

    svg: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '  <defs>',
        '    <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">',
        '      <path d="M 0 1 L 10 5 L 0 9 z" fill="#475569"/>',
        '    </marker>',
        '  </defs>',
        f'  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="16" ry="16" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.5"/>',
        f'  <rect x="1" y="1" width="{width - 2}" height="58" rx="16" ry="16" fill="#0f172a"/>',
        f'  <text x="24" y="24" fill="#93c5fd" font-family="sans-serif" font-size="11" font-weight="700">ROOFTOP LAB · HETEROGENEOUS SKILL DAG</text>',
        f'  <text x="24" y="45" fill="#f8fafc" font-family="sans-serif" font-size="15" font-weight="700">{_esc(skill_name)}</text>',
    ]

    for e in edges:
        a = coords.get(e["source"])
        b = coords.get(e["target"])
        if not a or not b:
            continue
        if abs(a["x"] - b["x"]) < 5:
            x1, y1 = a["x"] + a["w"] / 2.0, a["y"] + a["h"]
            x2, y2 = b["x"] + b["w"] / 2.0, b["y"]
            d = f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}"
        else:
            x1, y1 = a["x"] + a["w"], a["y"] + a["h"] / 2.0
            x2, y2 = b["x"], b["y"] + b["h"] / 2.0
            dx = max(24.0, abs(x2 - x1) * 0.45)
            d = f"M {x1:.1f} {y1:.1f} C {x1 + dx:.1f} {y1:.1f}, {x2 - dx:.1f} {y2:.1f}, {x2:.1f} {y2:.1f}"
        svg.append(f'  <path d="{d}" fill="none" stroke="#64748b" stroke-width="1.6" marker-end="url(#arrow)"/>')

    for n in nodes:
        c = coords[n["id"]]
        svg.extend([
            f'  <rect x="{c["x"]:.1f}" y="{c["y"]:.1f}" width="{c["w"]:.1f}" height="{c["h"]:.1f}" rx="10" ry="10" fill="#ffffff" stroke="{n["color"]}" stroke-width="1.5"/>',
            f'  <text x="{c["x"] + 12:.1f}" y="{c["y"] + 21:.1f}" fill="{n["color"]}" font-family="sans-serif" font-size="10" font-weight="700">{_esc(n["role_label"])}</text>',
            f'  <text x="{c["x"] + 12:.1f}" y="{c["y"] + 44:.1f}" fill="#0f172a" font-family="monospace" font-size="11.5" font-weight="700">{_esc(n["label"][:28])}</text>',
        ])

    svg.append("</svg>\n")
    return "\n".join(svg)


def _fallback_visualize(target: str, *, out_dir: Optional[Path] = None, write_svg: bool = True) -> Dict[str, Any]:
    skill_dir = _resolve_fallback_dir(target)
    entries = _collect_files(skill_dir)
    is_hetero = False
    for e in entries:
        rel = e["path"]
        top = rel.split("/", 1)[0].lower() if "/" in rel else ""
        if (
            PurePosixPath(rel).name.lower() == "manifest.json"
            or top in _SUB_DIRS
            or top in _OP_DIRS
            or PurePosixPath(rel).suffix.lower() in _CODE_EXTS
            or rel.lower() != "skill.md"
        ):
            is_hetero = True
            break
    if len(entries) > 1:
        is_hetero = True

    skill_name = skill_dir.name
    skill_title = skill_name
    manifest_fp = skill_dir / "manifest.json"
    manifest: Dict[str, Any] = {}
    if manifest_fp.is_file():
        try:
            manifest = json.loads(manifest_fp.read_text(encoding="utf-8"))
            skill_name = str(manifest.get("skill_id") or manifest.get("id") or skill_name)
            skill_title = str(manifest.get("title") or manifest.get("name") or skill_name)
        except Exception:
            manifest = {}

    if not is_hetero:
        return {
            "ok": True,
            "is_skill": True,
            "is_heterogeneous": False,
            "should_render": False,
            "skill_name": skill_name,
            "skill_title": skill_title,
            "skill_dir": skill_dir.as_posix(),
            "node_count": len(entries),
            "edge_count": 0,
            "svg_path": None,
            "topology_summary": f"- 单文件 Skill (`{skill_name}`)：仅包含 `SKILL.md`，不渲染异构结构图。",
            "markdown_embed": "",
        }

    nodes: List[Dict[str, Any]] = []
    for e in entries:
        ly, role_lbl, col = _classify_fallback_node(e["path"])
        nodes.append({
            "id": e["path"],
            "path": e["path"],
            "label": PurePosixPath(e["path"]).name,
            "layer": ly,
            "role_label": role_lbl,
            "color": col,
            "size": e["size"],
        })
    nodes.sort(key=lambda x: (x["layer"], 0 if x["path"].lower() == "skill.md" else 1, x["path"].lower()))
    node_ids = {n["id"] for n in nodes}

    edges: List[Dict[str, str]] = []
    seen_edges: set[Tuple[str, str]] = set()

    def _add(s: str, t: str, lbl: str) -> None:
        if s != t and s in node_ids and t in node_ids and (s, t) not in seen_edges:
            seen_edges.add((s, t))
            edges.append({"source": s, "target": t, "label": lbl})

    for raw_e in manifest.get("edges") or []:
        if isinstance(raw_e, dict):
            s = str(raw_e.get("source") or raw_e.get("from") or "")
            t = str(raw_e.get("target") or raw_e.get("to") or "")
            _add(s, t, str(raw_e.get("label") or "依赖"))

    root_id = "SKILL.md" if "SKILL.md" in node_ids else nodes[0]["id"]
    if "manifest.json" in node_ids:
        _add(root_id, "manifest.json", "清单")
    l1_ids = [n["id"] for n in nodes if n["layer"] == 1]
    l2_ids = [n["id"] for n in nodes if n["layer"] >= 2]
    for n1 in l1_ids:
        if not any(e["target"] == n1 for e in edges):
            _add(root_id, n1, "路由")
    for n2 in l2_ids:
        if not any(e["target"] == n2 for e in edges):
            _add(l1_ids[0] if l1_ids else root_id, n2, "算子")

    svg_xml = _render_fallback_svg(skill_title, nodes, edges)
    digest = hashlib.sha256(
        "".join(f"{e['path']}:{e['sha1']}" for e in entries).encode("utf-8")
    ).hexdigest()[:8]
    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", skill_name).strip("-").lower() or "skill"
    target_out_dir = (
        out_dir.resolve()
        if out_dir is not None
        else (
            (REPO_ROOT / "data_lake" / "skill_graphs").resolve()
            if (REPO_ROOT / "skills").is_dir()
            else (Path(tempfile.gettempdir()) / "rooftop_skill_graphs").resolve()
        )
    )
    svg_fp = (target_out_dir / f"{safe_slug}-{digest}.svg").resolve()
    if write_svg:
        target_out_dir.mkdir(parents=True, exist_ok=True)
        svg_fp.write_text(svg_xml, encoding="utf-8")

    svg_posix = svg_fp.as_posix() if write_svg else None
    summary = f"- **拓扑规模**：共 **{len(nodes)}** 个节点、**{len(edges)}** 条有向依赖边。"
    md_embed = f"![{skill_title} 异构 Skill 结构图]({svg_posix})\n\n{summary}" if svg_posix else ""
    return {
        "ok": True,
        "is_skill": True,
        "is_heterogeneous": True,
        "should_render": True,
        "skill_name": skill_name,
        "skill_title": skill_title,
        "skill_dir": skill_dir.as_posix(),
        "node_count": len(nodes),
        "edge_count": len(edges),
        "svg_path": svg_posix,
        "topology_summary": summary,
        "markdown_embed": md_embed,
    }


def render_skill_structure(
    target: str,
    *,
    out_dir: Optional[Path] = None,
    write_svg: bool = True,
) -> Dict[str, Any]:
    if out_dir is None:
        via_app = _try_app_visualizer(target, write_svg=write_svg)
        if via_app is not None:
            return via_app
    return _fallback_visualize(target, out_dir=out_dir, write_svg=write_svg)


def main(argv: Optional[List[str]] = None) -> int:
    _configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="render_structure",
        description="Detect whether a Skill is heterogeneous and render its L0/L1/L2 SVG DAG for DSH.",
    )
    parser.add_argument("target", help="Skill directory/file path or registered Skill ID.")
    parser.add_argument("--out-dir", default=None, help="Optional custom output directory for SVG.")
    parser.add_argument("--no-write", action="store_true", help="Inspect DAG without writing SVG to disk.")
    parser.add_argument("--markdown-only", action="store_true", help="Print only markdown_embed text (empty if single SKILL.md).")
    parser.add_argument("--json", action="store_true", default=True, help="Output JSON (default).")
    args = parser.parse_args(argv)

    try:
        out_p = Path(args.out_dir) if args.out_dir else None
        result = render_skill_structure(args.target, out_dir=out_p, write_svg=not args.no_write)
        if args.markdown_only:
            if result.get("should_render") and result.get("markdown_embed"):
                print(result["markdown_embed"])
            return 0
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok", True) else 1
    except Exception as exc:
        err_payload = {
            "ok": False,
            "is_heterogeneous": False,
            "should_render": False,
            "svg_path": None,
            "markdown_embed": "",
            "error": str(exc),
        }
        print(json.dumps(err_payload, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
