"""Pure-Python zero-dependency Heterogeneous Skill DAG & standalone SVG 1.1 visualizer.

Inspects either:
1. Any registered RoofTop Lab skill by ``skill_id`` / ``name`` / ``uid`` across
   ``skills/user``, ``skills/market``, ``skills/official``, ``skills/infra``,
   ``CLI/skills/*``, and ``DATA_LAKE`` user skill stores; OR
2. Any arbitrary filesystem directory or file path (automatically walking up from files
   such as ``/path/to/my-skill/SKILL.md`` or ``/path/to/my-skill/operators/calc.py``
   to the enclosing skill root containing ``SKILL.md`` or ``manifest.json``).

Strict Heterogeneity Rule:
- Single-file ``SKILL.md`` skills (no ``manifest.json``, no ``subskills/`` / ``chapters/`` /
  ``references/`` markdown modules, no ``operators/`` / ``scripts/`` / executable code files,
  and total graph nodes <= 1) return ``is_heterogeneous=False`` and ``should_render=False``
  without writing an SVG file.
- Multi-file heterogeneous skills build an ``L0 -> L1 -> L2+`` layered DAG and render a
  100% pure standalone SVG 1.1 file (zero ``<foreignObject>`` HTML) saved deterministically
  to ``<DATA_LAKE>/skill_graphs/<safe_slug>-<content_hash8>.svg`` with POSIX forward-slash
  paths so Coding Agent Markdown renderers (such as DSH ``AssistantMarkdown``) embed it
  inline with native lightbox support on both Windows and macOS.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import unquote, urlparse
from xml.sax.saxutils import escape as _xml_escape

from . import local_skills, skill_catalogue

IGNORED_NAMES = frozenset({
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

CODE_EXTENSIONS = frozenset({
    ".py",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".sh",
    ".bash",
    ".zsh",
    ".ps1",
    ".cmd",
    ".bat",
    ".sql",
    ".r",
})

SUB_DOC_DIRS = frozenset({
    "subskills",
    "chapters",
    "references",
    "docs",
    "modules",
    "rules",
    "notes",
    "prompts",
})

OPERATOR_DIRS = frozenset({
    "operators",
    "scripts",
    "tools",
    "bin",
    "src",
})

FONT_FAMILY = (
    "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', "
    "'Hiragino Sans GB', 'Microsoft YaHei UI', 'Microsoft YaHei', sans-serif"
)
MONO_FONT_FAMILY = (
    "'JetBrains Mono', 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace"
)

NODE_PALETTES: Dict[str, Dict[str, str]] = {
    "entry": {
        "accent": "#2563eb",
        "pill_bg": "#dbeafe",
        "pill_fg": "#1d4ed8",
        "border": "#93c5fd",
        "card_bg": "#ffffff",
    },
    "manifest": {
        "accent": "#7c3aed",
        "pill_bg": "#ede9fe",
        "pill_fg": "#6d28d9",
        "border": "#c4b5fd",
        "card_bg": "#ffffff",
    },
    "subskill": {
        "accent": "#059669",
        "pill_bg": "#d1fae5",
        "pill_fg": "#047857",
        "border": "#6ee7b7",
        "card_bg": "#ffffff",
    },
    "rule": {
        "accent": "#0d9488",
        "pill_bg": "#ccfbf1",
        "pill_fg": "#0f766e",
        "border": "#5eead4",
        "card_bg": "#ffffff",
    },
    "operator": {
        "accent": "#ea580c",
        "pill_bg": "#ffedd5",
        "pill_fg": "#c2410c",
        "border": "#fdba74",
        "card_bg": "#ffffff",
    },
    "verify": {
        "accent": "#0284c7",
        "pill_bg": "#e0f2fe",
        "pill_fg": "#0369a1",
        "border": "#7dd3fc",
        "card_bg": "#ffffff",
    },
    "other": {
        "accent": "#64748b",
        "pill_bg": "#f1f5f9",
        "pill_fg": "#475569",
        "border": "#cbd5e1",
        "card_bg": "#ffffff",
    },
}

EDGE_COLORS: Dict[str, str] = {
    "config": "#7c3aed",
    "hierarchy": "#2563eb",
    "ref": "#059669",
    "code": "#ea580c",
    "verify": "#0284c7",
    "flow": "#64748b",
}


def _esc(val: Any) -> str:
    return _xml_escape(str(val if val is not None else ""), {'"': "&quot;", "'": "&apos;"})


def _active_data_lake() -> Path:
    env_lake = os.environ.get("ARGUS_DATA_LAKE", "").strip()
    if env_lake:
        return Path(env_lake).resolve()
    from . import db
    return Path(db.DATA_LAKE).resolve()


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _safe_slug(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(raw or "").strip()).strip("-_").lower()
    if not cleaned:
        cleaned = "skill"
    return cleaned[:64]


def _format_size(num_bytes: int) -> str:
    n = max(0, int(num_bytes or 0))
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024.0:.1f} KB"
    return f"{n / (1024.0 * 1024.0):.2f} MB"


def _char_units(ch: str) -> float:
    cp = ord(ch)
    if (
        0x2E80 <= cp <= 0x9FFF
        or 0xAC00 <= cp <= 0xD7AF
        or 0xF900 <= cp <= 0xFAFF
        or 0xFE30 <= cp <= 0xFE4F
        or 0xFF00 <= cp <= 0xFF60
        or 0x20000 <= cp <= 0x2FA1F
    ):
        return 1.85
    if ch in "WM@%#&":
        return 1.2
    if ch in "il1.,:;|!'` ":
        return 0.65
    return 1.0


def _wrap_text_lines(text: str, max_units: float = 24.0, max_lines: int = 2) -> List[str]:
    """Split CJK + ASCII filenames/titles cleanly across at most ``max_lines`` lines."""
    s = str(text or "").strip()
    if not s:
        return [""]
    lines: List[str] = []
    cur: List[str] = []
    cur_u = 0.0
    idx = 0
    n = len(s)
    while idx < n:
        ch = s[idx]
        u = _char_units(ch)
        if cur and (cur_u + u > max_units):
            if len(lines) + 1 >= max_lines:
                # Truncate remaining into ellipsis on final line
                while cur and cur_u + 1.5 > max_units:
                    removed = cur.pop()
                    cur_u -= _char_units(removed)
                lines.append("".join(cur) + "…")
                return lines
            # Prefer breaking right after '_', '-', '.', '/' if near end of line
            split_pos = -1
            for back in range(len(cur) - 1, max(-1, len(cur) - 8), -1):
                if cur[back] in ("_", "-", ".", "/", " "):
                    split_pos = back + 1
                    break
            if split_pos > 0 and split_pos < len(cur):
                lines.append("".join(cur[:split_pos]))
                leftover = cur[split_pos:]
                cur = list(leftover) + [ch]
                cur_u = sum(_char_units(c) for c in cur)
            else:
                lines.append("".join(cur))
                cur = [ch]
                cur_u = u
        else:
            cur.append(ch)
            cur_u += u
        idx += 1
    if cur:
        lines.append("".join(cur))
    return lines[:max_lines]


def _truncate_single_line(text: str, max_units: float) -> str:
    return _wrap_text_lines(text, max_units=max_units, max_lines=1)[0]


def _is_skill_directory(d: Path) -> bool:
    if not d.is_dir():
        return False
    try:
        entries = list(d.iterdir())
    except OSError:
        return False
    names_lower = {e.name.lower() for e in entries if e.is_file()}
    if "skill.md" in names_lower:
        return True
    if "manifest.json" in names_lower:
        dir_names_lower = {e.name.lower() for e in entries if e.is_dir()}
        if dir_names_lower & (SUB_DOC_DIRS | OPERATOR_DIRS):
            return True
        try:
            mf = json.loads((d / "manifest.json").read_text(encoding="utf-8-sig", errors="replace"))
            if isinstance(mf, dict) and any(
                k in mf for k in ("skill_id", "paradigm", "subskills", "chapters", "skill_category", "operators_file")
            ):
                return True
        except Exception:
            pass
    return False


def _walk_up_to_skill_dir(raw_path: Path) -> Optional[Path]:
    try:
        resolved = raw_path.expanduser().resolve()
    except OSError:
        return None
    if not resolved.exists():
        return None
    curr = resolved if resolved.is_dir() else resolved.parent
    best: Optional[Path] = None
    for _ in range(7):
        if _is_skill_directory(curr):
            best = curr
            # If curr is inside a sub-folder like `subskills/` or `chapters/`, check parent too
            if curr.parent and curr.name.lower() in (SUB_DOC_DIRS | OPERATOR_DIRS):
                if _is_skill_directory(curr.parent):
                    best = curr.parent
            break
        if curr.parent == curr:
            break
        curr = curr.parent
    return best


def _parse_target_as_path(target: str) -> Optional[Path]:
    raw = str(target or "").strip().strip('"').strip("'")
    if not raw:
        return None
    if raw.lower().startswith("file://"):
        parsed = urlparse(raw)
        path_part = unquote(parsed.path or "")
        if re.match(r"^/[A-Za-z]:/", path_part):
            path_part = path_part[1:]
        if parsed.netloc and parsed.netloc not in ("", "localhost"):
            path_part = f"//{parsed.netloc}{path_part}"
        raw = path_part

    candidates: List[Path] = []
    try:
        p = Path(raw).expanduser()
        candidates.append(p)
        if not p.is_absolute():
            candidates.append(_repo_root() / p)
    except Exception:
        return None

    for cand in candidates:
        try:
            if cand.exists():
                return cand.resolve()
        except OSError:
            continue
    return None


def _candidate_skill_roots() -> List[Path]:
    root = _repo_root()
    lake = _active_data_lake()
    store_root = local_skills.client_skills_store_root()
    dirs: List[Path] = [
        local_skills.user_domain_root(),
        store_root / "market",
        root / "skills" / "user",
        root / "skills" / "market",
        local_skills.official_domain_root(),
        root / "skills" / "official",
        local_skills.infra_domain_root(),
        root / "skills" / "infra",
        lake / "skills",
        lake / "skills_store" / "user",
        lake / "skills_store" / "market",
        lake / "skills_store" / "official",
        lake / "skills_store" / "infra",
        root / "CLI" / "skills" / "creators",
        root / "CLI" / "skills" / "factors",
        root / "CLI" / "skills" / "data_analysis",
        root / "CLI" / "skills" / "tools",
        root / "CLI" / "skills" / "infra",
        root / "CLI" / "skills" / "private",
    ]
    seen: set[str] = set()
    unique: List[Path] = []
    for d in dirs:
        try:
            key = d.resolve().as_posix().lower()
        except OSError:
            continue
        if key not in seen and d.is_dir():
            seen.add(key)
            unique.append(d.resolve())
    return unique


def _canonical_lookup_key(raw: str) -> str:
    s = str(raw or "").strip().lower()
    for pfx in (
        "user:", "official:", "infra:", "market:", "service:", "private:", "local:",
        "skill:", "strategy:", "factor:", "data:", "tool:", "general:",
    ):
        if s.startswith(pfx):
            s = s[len(pfx):]
            break
    s = local_skills.strip_domain_suffix(s)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def _resolve_registered_skill_dir(target: str) -> Optional[Path]:
    key = str(target or "").strip()
    if not key:
        return None

    # Ensure domains are seeded if needed so official/infra lookups succeed cold
    try:
        from . import skill_graph
        if local_skills._ROOT_OVERRIDE is None and os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1":
            skill_graph._ensure_infra_domain_seeded(local_skills.infra_domain_root())
            skill_graph._ensure_official_domain_seeded(local_skills.official_domain_root())
    except Exception:
        pass

    raw_no_prefix = key.split(":", 1)[1].strip() if ":" in key and not re.match(r"^[A-Za-z]:[\\/]", key) else key
    canon = _canonical_lookup_key(key)
    roots = _candidate_skill_roots()

    # Pass 1: exact directory name match
    for r in roots:
        direct = r / raw_no_prefix
        if _is_skill_directory(direct):
            return direct.resolve()
        for suf in ("-user", "-market", "-official", "-infra"):
            cand = r / f"{raw_no_prefix}{suf}"
            if _is_skill_directory(cand):
                return cand.resolve()

    # Pass 2: stripped domain suffix or canonical slug or manifest skill_id match
    for r in roots:
        try:
            children = sorted(r.iterdir())
        except OSError:
            continue
        for child in children:
            if not child.is_dir() or child.name.startswith(".") or not _is_skill_directory(child):
                continue
            child_stripped = local_skills.strip_domain_suffix(child.name)
            child_canon = re.sub(r"[^a-z0-9]+", "-", child_stripped.lower()).strip("-")
            if canon and (child_canon == canon or re.sub(r"[^a-z0-9]+", "-", child.name.lower()).strip("-") == canon):
                return child.resolve()
            mf_path = child / "manifest.json"
            if mf_path.is_file():
                try:
                    mf = json.loads(mf_path.read_text(encoding="utf-8-sig", errors="replace"))
                    if isinstance(mf, dict):
                        for mf_k in ("skill_id", "strategy_id", "name", "id"):
                            val = str(mf.get(mf_k) or "").strip()
                            if val and (val == raw_no_prefix or _canonical_lookup_key(val) == canon):
                                return child.resolve()
                except Exception:
                    pass
    return None


def _collect_visible_skill_files(skill_dir: Path) -> List[Dict[str, Any]]:
    """Collect non-hidden files inside ``skill_dir``, excluding cache/metadata artifacts."""
    files: List[Dict[str, Any]] = []
    if not skill_dir.is_dir():
        return files
    for p in sorted(skill_dir.rglob("*")):
        if not p.is_file():
            continue
        if p.name in IGNORED_NAMES or p.name.startswith("."):
            continue
        if p.suffix.lower() in (".pyc", ".pyo", ".pyd"):
            continue
        rel = p.relative_to(skill_dir).as_posix()
        parts = rel.split("/")
        if any(part.startswith(".") or part == "__pycache__" for part in parts):
            continue
        try:
            raw_bytes = p.read_bytes()
        except OSError:
            raw_bytes = b""
        files.append({
            "path": rel,
            "size": len(raw_bytes),
            "sha1": hashlib.sha1(raw_bytes).hexdigest(),
            "abs_path": p,
        })
    return files[:160]


def _extract_skill_metadata(
    skill_dir: Optional[Path],
    file_entries: List[Dict[str, Any]],
    text_loader: Callable[[str], str],
    fallback_name: str = "skill",
) -> Tuple[str, str, Optional[Dict[str, Any]]]:
    """Return ``(skill_slug, skill_title, manifest_dict)``."""
    base_name = local_skills.strip_domain_suffix(skill_dir.name) if skill_dir else _safe_slug(fallback_name)
    manifest: Optional[Dict[str, Any]] = None
    for e in file_entries:
        if e["path"].lower() == "manifest.json":
            try:
                parsed = json.loads(text_loader(e["path"]))
                if isinstance(parsed, dict):
                    manifest = parsed
            except Exception:
                manifest = None
            break

    fm: Dict[str, str] = {}
    for e in file_entries:
        if e["path"].lower() == "skill.md":
            try:
                md_txt = text_loader(e["path"])
                fm = local_skills._frontmatter(md_txt)
            except Exception:
                fm = {}
            break

    slug = str(
        (manifest.get("skill_id") if manifest else "")
        or fm.get("name")
        or base_name
        or fallback_name
    ).strip()
    slug_clean = local_skills.strip_domain_suffix(slug) if slug else base_name
    title = str(
        (manifest.get("title") if manifest else "")
        or fm.get("title")
        or (skill_dir.name if skill_dir else slug_clean)
    ).strip()
    return (slug_clean or base_name or "skill"), (title or slug_clean or "skill"), manifest


def _is_strictly_heterogeneous(file_entries: List[Dict[str, Any]]) -> bool:
    """Enforce the Strict Heterogeneity Rule:
    Non-heterogeneous iff only a single ``SKILL.md`` exists with no ``manifest.json``,
    no ``subskills/`` / ``chapters/`` / ``references/`` markdown nodes, no ``operators/`` /
    ``scripts/`` / code files, and total visible files <= 1.
    """
    if not file_entries:
        return False
    for e in file_entries:
        rel = e["path"]
        lower = rel.lower()
        pp = PurePosixPath(rel)
        name_low = pp.name.lower()
        ext = pp.suffix.lower()
        top_dir = rel.split("/", 1)[0].lower() if "/" in rel else ""

        if name_low == "manifest.json":
            return True
        if top_dir in SUB_DOC_DIRS or top_dir in OPERATOR_DIRS:
            return True
        if ext in CODE_EXTENSIONS:
            return True
        if lower != "skill.md":
            return True
    return len(file_entries) > 1


def _classify_dag_node(rel_path: str, *, has_two_tier_subskills: bool) -> Tuple[int, str, str, str]:
    """Return ``(layer, node_kind, role_label, palette_key)``."""
    lower = rel_path.lower()
    pp = PurePosixPath(rel_path)
    name_low = pp.name.lower()
    ext = pp.suffix.lower()
    top_dir = rel_path.split("/", 1)[0].lower() if "/" in rel_path else ""

    op_layer = 3 if has_two_tier_subskills else 2

    if lower == "skill.md":
        return 0, "entry_md", "L0 入口文档", "entry"
    if name_low == "manifest.json":
        return 0, "manifest_json", "L0 结构清单", "manifest"
    if top_dir == "chapters" and ext in (".md", ".txt"):
        return 1, "chapter_md", "L1 教程章节", "subskill"
    if "/l1_" in lower or name_low.startswith("l1_"):
        return 1, "subskill_md", "L1 领域子技能", "subskill"
    if "/l2_" in lower or name_low.startswith("l2_"):
        if has_two_tier_subskills:
            return 2, "rule_md", "L2 规则子模块", "rule"
        return 1, "subskill_md", "L1 规则子技能", "subskill"
    if name_low == "code_verification.json":
        return op_layer, "verification", f"L{op_layer} 沙箱校验", "verify"
    if top_dir in OPERATOR_DIRS or ext in CODE_EXTENSIONS:
        if "operator" in lower:
            return op_layer, "operator_code", f"L{op_layer} 算子模块", "operator"
        if name_low.startswith("generated_"):
            return op_layer, "generated_code", f"L{op_layer} 生成执行脚本", "operator"
        return op_layer, "script_code", f"L{op_layer} 执行脚本", "operator"
    if ext in (".md", ".txt"):
        role = "L1 参考文档" if top_dir in ("references", "docs", "notes") else "L1 子技能文档"
        return 1, "subskill_md", role, "subskill"
    if ext in (".json", ".yaml", ".yml", ".toml"):
        if top_dir == "":
            return 0, "config_file", "L0 配置文件", "manifest"
        return op_layer, "config_file", f"L{op_layer} 数据配置", "verify"
    return op_layer, "artifact", f"L{op_layer} 附属产物", "other"


def _layer_titles(has_two_tier_subskills: bool) -> Dict[int, str]:
    if has_two_tier_subskills:
        return {
            0: "L0 · 入口与清单 Entry & Manifest",
            1: "L1 · 子技能与章节 Sub-skills & Chapters",
            2: "L2 · 细化规则模块 Rule Sub-skills",
            3: "L3 · 算子与执行脚本 Operators & Scripts",
        }
    return {
        0: "L0 · 入口与清单 Entry & Manifest",
        1: "L1 · 子技能与章节 Sub-skills & Chapters",
        2: "L2 · 算子与执行脚本 Operators & Scripts",
        3: "L3 · 校验与产物 Verification",
    }


def _extract_doc_references(text: str, all_paths: List[str]) -> List[str]:
    if not text:
        return []
    hits: List[str] = []
    low = text.lower()
    for p in all_paths:
        p_low = p.lower()
        name_low = PurePosixPath(p).name.lower()
        stem_low = PurePosixPath(p).stem.lower()
        if p_low in low or name_low in low or (len(stem_low) >= 6 and stem_low in low):
            hits.append(p)
    return hits


def build_heterogeneous_dag(
    file_entries: List[Dict[str, Any]],
    text_loader: Callable[[str], str],
    manifest: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build layered L0 / L1 / L2+ DAG nodes and directed edges."""
    if not file_entries:
        return {
            "is_heterogeneous": False,
            "has_two_tier_subskills": False,
            "node_count": 0,
            "edge_count": 0,
            "nodes": [],
            "edges": [],
        }

    is_hetero = _is_strictly_heterogeneous(file_entries)
    paths_lower = [e["path"].lower() for e in file_entries]
    has_l1_prefix = any("/l1_" in p or PurePosixPath(p).name.startswith("l1_") for p in paths_lower)
    has_l2_prefix = any("/l2_" in p or PurePosixPath(p).name.startswith("l2_") for p in paths_lower)
    has_two_tier = bool(has_l1_prefix and has_l2_prefix)

    def _entry_order(e: Dict[str, Any]) -> Tuple[int, int, str]:
        rel = e["path"]
        ly, nk, _, _ = _classify_dag_node(rel, has_two_tier_subskills=has_two_tier)
        rank_in_layer = 0 if nk == "entry_md" else (1 if nk == "manifest_json" else 2)
        return (ly, rank_in_layer, rel.lower())

    sorted_entries = sorted(file_entries, key=_entry_order)
    all_paths = [e["path"] for e in sorted_entries]

    nodes: List[Dict[str, Any]] = []
    for e in sorted_entries:
        rel = e["path"]
        pp = PurePosixPath(rel)
        ext = pp.suffix.lower()
        ly, nk, role_lbl, pal_key = _classify_dag_node(rel, has_two_tier_subskills=has_two_tier)
        nodes.append({
            "id": rel,
            "path": rel,
            "label": pp.name,
            "dir": "" if "/" not in rel else rel.rsplit("/", 1)[0],
            "ext": ext,
            "layer": 0 if not is_hetero else ly,
            "node_kind": "entry_md" if not is_hetero else nk,
            "role_label": "单节点 SKILL.md" if not is_hetero else role_lbl,
            "palette": "entry" if not is_hetero else pal_key,
            "size": int(e.get("size") or 0),
        })

    if not is_hetero:
        return {
            "is_heterogeneous": False,
            "has_two_tier_subskills": False,
            "node_count": len(nodes),
            "edge_count": 0,
            "nodes": nodes,
            "edges": [],
        }

    node_by_id = {n["id"]: n for n in nodes}
    entry_node = next((n for n in nodes if n["path"].lower() == "skill.md"), nodes[0])
    manifest_node = next((n for n in nodes if n["path"].lower() == "manifest.json"), None)
    entry_id = entry_node["id"]

    edges_map: Dict[Tuple[str, str], Dict[str, str]] = {}

    def add_edge(src: str, dst: str, label: str, kind: str = "hierarchy") -> None:
        if src == dst or src not in node_by_id or dst not in node_by_id:
            return
        if (src, dst) not in edges_map:
            edges_map[(src, dst)] = {
                "id": f"{src}->{dst}",
                "source": src,
                "target": dst,
                "label": label,
                "kind": kind,
            }

    if manifest_node and manifest_node["id"] != entry_id:
        add_edge(entry_id, manifest_node["id"], "清单", "config")

    # Manifest-declared subskills / chapters / operators
    if isinstance(manifest, dict):
        src_for_mf = manifest_node["id"] if manifest_node else entry_id
        for list_key, lbl in (("chapters", "章节"), ("subskills", "编排"), ("modules", "模块")):
            raw_list = manifest.get(list_key)
            if isinstance(raw_list, list):
                for item in raw_list:
                    rel_cand = ""
                    if isinstance(item, str):
                        rel_cand = item.strip().lstrip("./")
                    elif isinstance(item, dict):
                        rel_cand = str(item.get("path") or item.get("file") or "").strip().lstrip("./")
                    if rel_cand in node_by_id and node_by_id[rel_cand]["layer"] >= 1:
                        if node_by_id[rel_cand]["layer"] == 1:
                            add_edge(src_for_mf, rel_cand, lbl, "config" if manifest_node else "hierarchy")
        op_rel = str(manifest.get("operators_file") or "").strip().lstrip("./")
        if op_rel and op_rel in node_by_id:
            add_edge(src_for_mf, op_rel, "算子绑定", "code")

    # Explicit cross-file references inside .md / .txt documents
    for n in nodes:
        if n["ext"] in (".md", ".txt"):
            try:
                txt = text_loader(n["path"]) or ""
            except Exception:
                txt = ""
            for target_p in _extract_doc_references(txt, all_paths):
                if target_p == n["id"]:
                    continue
                t_node = node_by_id[target_p]
                if t_node["id"] == entry_id:
                    continue
                if n["layer"] < t_node["layer"]:
                    # Avoid long L0->L2/L3 bypass clutter when intermediate layer exists
                    if n["layer"] == 0 and t_node["layer"] >= 2 and any(x["layer"] == 1 for x in nodes):
                        if t_node["node_kind"] not in ("generated_code",):
                            continue
                    lbl = (
                        "算子" if t_node["palette"] == "operator"
                        else "校验" if t_node["palette"] == "verify"
                        else "规则" if t_node["palette"] == "rule"
                        else "调度"
                    )
                    kind = "code" if t_node["palette"] == "operator" else ("verify" if t_node["palette"] == "verify" else "ref")
                    add_edge(n["id"], target_p, lbl, kind)

    l1_nodes = [n for n in nodes if n["layer"] == 1]
    l2_rule_nodes = [n for n in nodes if has_two_tier and n["layer"] == 2]
    op_layer_idx = 3 if has_two_tier else 2
    op_nodes = [n for n in nodes if n["layer"] == op_layer_idx and n["palette"] == "operator"]
    verify_nodes = [n for n in nodes if n["palette"] == "verify"]

    # Ensure every L1 node has an incoming edge from L0
    for n1 in l1_nodes:
        if not any(dst == n1["id"] for _, dst in edges_map):
            lbl = "章节" if n1["node_kind"] == "chapter_md" else "路由"
            add_edge(entry_id, n1["id"], lbl, "hierarchy")

    # Ensure every L2 rule node (in 4-layer skills) connects from an L1 parent
    for idx_r, nr in enumerate(l2_rule_nodes):
        if not any(dst == nr["id"] for _, dst in edges_map):
            if l1_nodes:
                m_num = re.search(r"r0?(\d+)", nr["label"].lower())
                parent = l1_nodes[(int(m_num.group(1)) - 1) % len(l1_nodes)] if m_num else l1_nodes[idx_r % len(l1_nodes)]
                add_edge(parent["id"], nr["id"], "细化规则", "hierarchy")
            else:
                add_edge(entry_id, nr["id"], "细化规则", "hierarchy")

    # Ensure every operator/script node has clear incoming lineage
    upstream_docs = l2_rule_nodes if l2_rule_nodes else l1_nodes
    for op in op_nodes:
        if not any(dst == op["id"] for _, dst in edges_map):
            if op["node_kind"] == "generated_code":
                src = manifest_node["id"] if manifest_node else entry_id
                add_edge(src, op["id"], "代码合成", "code")
            elif upstream_docs:
                # Connect primary upstream modules (up to 3 for clean readability) to shared operator
                for up in upstream_docs[: min(3, len(upstream_docs))]:
                    add_edge(up["id"], op["id"], "调用算子", "code")
            else:
                add_edge(entry_id, op["id"], "执行脚本", "code")

    # Connect verification nodes from generated/operator scripts
    for vn in verify_nodes:
        if not any(dst == vn["id"] for _, dst in edges_map):
            gen_ops = [o for o in op_nodes if o["node_kind"] == "generated_code"]
            if gen_ops:
                for g in gen_ops:
                    add_edge(g["id"], vn["id"], "AST校验", "verify")
            elif op_nodes:
                add_edge(op_nodes[0]["id"], vn["id"], "沙箱校验", "verify")
            else:
                add_edge(entry_id, vn["id"], "校验", "verify")

    # Catch-all so no non-entry node is ever orphaned
    for n in nodes:
        if n["id"] == entry_id:
            continue
        if not any(dst == n["id"] for _, dst in edges_map):
            add_edge(entry_id, n["id"], "包含", "hierarchy")

    edges = list(edges_map.values())
    return {
        "is_heterogeneous": True,
        "has_two_tier_subskills": has_two_tier,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes": nodes,
        "edges": edges,
    }


def compute_graph_layout(graph: Dict[str, Any]) -> Dict[str, Any]:
    """Compute crisp coordinates for header, outer container, layer columns, and node cards."""
    nodes = list(graph.get("nodes") or [])
    edges = list(graph.get("edges") or [])
    titles_map = _layer_titles(bool(graph.get("has_two_tier_subskills")))

    by_layer: Dict[int, List[Dict[str, Any]]] = {}
    for n in nodes:
        ly = int(n.get("layer", 1))
        by_layer.setdefault(ly, []).append(n)
    used_layers = sorted(by_layer.keys())

    node_w = 224
    node_h = 78
    col_pad_x = 16
    sub_col_gap = 16
    col_gap = 68
    row_gap = 16
    layer_header_h = 40
    layer_pad_bottom = 16

    top_banner_h = 68
    outer_margin_x = 24
    outer_margin_top = top_banner_h + 16
    outer_margin_bottom = 22
    inner_pad_x = 18
    inner_pad_y = 16

    layer_specs: List[Dict[str, Any]] = []
    max_rows = 1
    for ly in used_layers:
        lnodes = by_layer[ly]
        sub_cols = 2 if len(lnodes) > 6 else 1
        rows = int(math.ceil(len(lnodes) / float(sub_cols)))
        max_rows = max(max_rows, rows)
        box_w = sub_cols * node_w + (sub_cols - 1) * sub_col_gap + col_pad_x * 2
        layer_specs.append({
            "layer": ly,
            "nodes": lnodes,
            "sub_cols": sub_cols,
            "rows": rows,
            "box_w": box_w,
            "title": titles_map.get(ly, f"L{ly} · Layer {ly}"),
        })

    col_body_h = max_rows * node_h + max(0, max_rows - 1) * row_gap
    layer_box_h = layer_header_h + col_body_h + layer_pad_bottom
    inner_w = sum(s["box_w"] for s in layer_specs) + max(0, len(layer_specs) - 1) * col_gap

    total_w = max(840, (outer_margin_x + inner_pad_x) * 2 + inner_w)
    start_x = (total_w - inner_w) / 2.0

    outer_frame = {
        "x": start_x - inner_pad_x,
        "y": outer_margin_top,
        "w": inner_w + inner_pad_x * 2,
        "h": layer_box_h + inner_pad_y * 2,
    }
    total_h = max(340, int(math.ceil(outer_frame["y"] + outer_frame["h"] + outer_margin_bottom)))

    positioned_nodes: List[Dict[str, Any]] = []
    layer_columns: List[Dict[str, Any]] = []
    cur_x = start_x
    for spec in layer_specs:
        ly = spec["layer"]
        lnodes = spec["nodes"]
        sub_cols = spec["sub_cols"]
        rows = spec["rows"]
        box_w = spec["box_w"]
        box_x = cur_x
        box_y = outer_frame["y"] + inner_pad_y

        col_content_h = rows * node_h + max(0, rows - 1) * row_gap
        first_node_y = box_y + layer_header_h + max(0.0, (col_body_h - col_content_h) / 2.0)

        layer_columns.append({
            "layer": ly,
            "title": spec["title"],
            "boxX": box_x,
            "boxY": box_y,
            "boxW": box_w,
            "boxH": layer_box_h,
            "titleX": box_x + box_w / 2.0,
            "titleY": box_y + 25.0,
        })

        for idx, n in enumerate(lnodes):
            if sub_cols == 1:
                sc = 0
                r_idx = idx
            else:
                sc = idx // rows
                r_idx = idx % rows
            nx = box_x + col_pad_x + sc * (node_w + sub_col_gap)
            ny = first_node_y + r_idx * (node_h + row_gap)
            positioned_nodes.append({
                **n,
                "x": nx,
                "y": ny,
                "w": node_w,
                "h": node_h,
            })

        cur_x += box_w + col_gap

    return {
        "width": int(math.ceil(total_w)),
        "height": total_h,
        "bannerHeight": top_banner_h,
        "outerFrame": outer_frame,
        "layerColumns": layer_columns,
        "positionedNodes": positioned_nodes,
        "edges": edges,
    }


def render_standalone_svg(
    graph: Dict[str, Any],
    *,
    skill_name: str,
    skill_title: str = "",
) -> str:
    """Render a 100% pure standalone SVG 1.1 document (zero ``<foreignObject>`` HTML)."""
    layout = compute_graph_layout(graph)
    w = layout["width"]
    h = layout["height"]
    banner_h = layout["bannerHeight"]
    outer = layout["outerFrame"]
    node_by_id = {n["id"]: n for n in layout["positionedNodes"]}

    display_title = skill_title if (skill_title and skill_title != skill_name) else skill_name
    subtitle_slug = f"({skill_name})" if (skill_title and skill_title != skill_name) else ""
    header_main = _truncate_single_line(f"{display_title} {subtitle_slug}".strip(), 58.0)

    n_nodes = len(layout["positionedNodes"])
    n_edges = len(layout["edges"])
    n_layers = len(layout["layerColumns"])
    stats_label = f"{n_layers} Layers · {n_nodes} Nodes · {n_edges} Edges"

    parts: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1" '
            f'width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{_esc(f"RoofTop Lab Heterogeneous Skill Structure: {skill_name}")}">'
        ),
        "  <defs>",
        '    <linearGradient id="rtlHeaderGrad" x1="0%" y1="0%" x2="100%" y2="0%">',
        '      <stop offset="0%" stop-color="#0f172a"/>',
        '      <stop offset="100%" stop-color="#1e3a8a"/>',
        "    </linearGradient>",
        '    <linearGradient id="rtlCanvasGrad" x1="0%" y1="0%" x2="0%" y2="100%">',
        '      <stop offset="0%" stop-color="#f8fafc"/>',
        '      <stop offset="100%" stop-color="#f1f5f9"/>',
        "    </linearGradient>",
    ]

    for kind, color in EDGE_COLORS.items():
        parts.extend([
            f'    <marker id="rtlArrow-{kind}" viewBox="0 0 10 10" refX="8.8" refY="5" '
            f'markerWidth="6.5" markerHeight="6.5" orient="auto">',
            f'      <path d="M 0 1.2 L 10 5 L 0 8.8 z" fill="{color}"/>',
            "    </marker>",
        ])
    parts.append("  </defs>")

    # Root opaque card background (safe in both light & dark host themes)
    parts.append(
        f'  <rect x="0.75" y="0.75" width="{w - 1.5:.1f}" height="{h - 1.5:.1f}" '
        f'rx="18" ry="18" fill="url(#rtlCanvasGrad)" stroke="#cbd5e1" stroke-width="1.5"/>'
    )

    # Top header bar
    parts.extend([
        f'  <rect x="1.5" y="1.5" width="{w - 3:.1f}" height="{banner_h}" rx="17" ry="17" fill="url(#rtlHeaderGrad)"/>',
        f'  <rect x="1.5" y="{banner_h - 14}" width="{w - 3:.1f}" height="15.5" fill="url(#rtlHeaderGrad)"/>',
        f'  <text x="26" y="27" fill="#93c5fd" font-family="{FONT_FAMILY}" font-size="11.5" font-weight="700" letter-spacing="0.6">'
        f'ROOFTOP LAB · HETEROGENEOUS SKILL STRUCTURE</text>',
        f'  <text x="26" y="51" fill="#f8fafc" font-family="{FONT_FAMILY}" font-size="16" font-weight="700">'
        f'{_esc(header_main)}</text>',
    ])

    # Right header stats badge + legend dots
    badge_w = 226
    badge_x = w - badge_w - 24
    parts.extend([
        f'  <rect x="{badge_x}" y="14" width="{badge_w}" height="24" rx="12" ry="12" '
        f'fill="#1e293b" stroke="#3b82f6" stroke-opacity="0.45" stroke-width="1"/>',
        f'  <text x="{badge_x + badge_w / 2.0:.1f}" y="30" text-anchor="middle" fill="#e2e8f0" '
        f'font-family="{MONO_FONT_FAMILY}" font-size="11" font-weight="600">{_esc(stats_label)}</text>',
    ])

    legend_items = [
        ("#3b82f6", "Entry"),
        ("#8b5cf6", "Manifest"),
        ("#10b981", "Sub-skill/Chapter"),
        ("#f97316", "Operator/Script"),
    ]
    lx_cursor = badge_x - 36
    for dot_color, dot_lbl in legend_items:
        parts.append(f'  <circle cx="{lx_cursor}" cy="53" r="4" fill="{dot_color}"/>')
        parts.append(
            f'  <text x="{lx_cursor + 8}" y="56.5" fill="#cbd5e1" font-family="{FONT_FAMILY}" font-size="10.5">'
            f'{_esc(dot_lbl)}</text>'
        )
        lx_cursor += 14 + int(len(dot_lbl) * 6.1)

    # Outer DAG container
    parts.append(
        f'  <rect x="{outer["x"]:.1f}" y="{outer["y"]:.1f}" width="{outer["w"]:.1f}" height="{outer["h"]:.1f}" '
        f'rx="16" ry="16" fill="#ffffff" fill-opacity="0.72" stroke="#cbd5e1" stroke-width="1.2"/>'
    )

    # Layer column frames
    for col in layout["layerColumns"]:
        bx, by, bw, bh = col["boxX"], col["boxY"], col["boxW"], col["boxH"]
        parts.extend([
            '  <g>',
            f'    <rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="13" ry="13" '
            f'fill="#f8fafc" stroke="#cbd5e1" stroke-dasharray="4 3" stroke-width="1.1"/>',
            f'    <rect x="{bx + 6:.1f}" y="{by + 6:.1f}" width="{bw - 12:.1f}" height="28" rx="8" ry="8" '
            f'fill="#e2e8f0" fill-opacity="0.65"/>',
            f'    <text x="{col["titleX"]:.1f}" y="{col["titleY"]:.1f}" text-anchor="middle" '
            f'fill="#1e293b" font-family="{FONT_FAMILY}" font-size="11.5" font-weight="700">'
            f'{_esc(_truncate_single_line(col["title"], 34.0))}</text>',
            '  </g>',
        ])

    # Directed cubic Bezier edges (rendered beneath node cards so cards stay crisp)
    for e in layout["edges"]:
        a = node_by_id.get(e["source"])
        b = node_by_id.get(e["target"])
        if not a or not b:
            continue
        kind = e.get("kind") if e.get("kind") in EDGE_COLORS else "flow"
        stroke_col = EDGE_COLORS[kind]
        same_col = abs(a["x"] - b["x"]) < 12.0

        if same_col:
            x1 = a["x"] + a["w"] * 0.5
            y1 = a["y"] + a["h"]
            x2 = b["x"] + b["w"] * 0.5
            y2 = b["y"]
            if y2 >= y1:
                dy = max(12.0, (y2 - y1) * 0.45)
                path_d = f"M {x1:.1f} {y1:.1f} C {x1:.1f} {y1 + dy:.1f}, {x2:.1f} {y2 - dy:.1f}, {x2:.1f} {y2:.1f}"
                lx, ly = x1 + 26.0, (y1 + y2) / 2.0 + 3.0
            else:
                rx1 = a["x"] + a["w"]
                ry1 = a["y"] + a["h"] * 0.5
                rx2 = b["x"] + b["w"]
                ry2 = b["y"] + b["h"] * 0.5
                bulge = 26.0
                path_d = (
                    f"M {rx1:.1f} {ry1:.1f} "
                    f"C {rx1 + bulge:.1f} {ry1:.1f}, {rx2 + bulge:.1f} {ry2:.1f}, {rx2:.1f} {ry2:.1f}"
                )
                lx, ly = rx1 + bulge + 4.0, (ry1 + ry2) / 2.0
        else:
            x1 = a["x"] + a["w"]
            y1 = a["y"] + a["h"] * 0.5
            x2 = b["x"]
            y2 = b["y"] + b["h"] * 0.5
            dx = max(28.0, abs(x2 - x1) * 0.46)
            path_d = f"M {x1:.1f} {y1:.1f} C {x1 + dx:.1f} {y1:.1f}, {x2 - dx:.1f} {y2:.1f}, {x2:.1f} {y2:.1f}"
            lx = (x1 + x2) / 2.0
            ly = (y1 + y2) / 2.0 - 4.0

        dash_attr = ' stroke-dasharray="4 2.5"' if kind == "config" else ""
        parts.append('  <g>')
        parts.append(
            f'    <path d="{path_d}" fill="none" stroke="{stroke_col}" stroke-opacity="0.72" '
            f'stroke-width="1.65"{dash_attr} marker-end="url(#rtlArrow-{kind})"/>'
        )
        lbl = str(e.get("label") or "").strip()
        if lbl:
            lbl_w = max(30.0, sum(_char_units(c) for c in lbl) * 6.2 + 12.0)
            parts.append(
                f'    <rect x="{lx - lbl_w / 2.0:.1f}" y="{ly - 10.5:.1f}" width="{lbl_w:.1f}" height="15" '
                f'rx="7.5" ry="7.5" fill="#ffffff" fill-opacity="0.92" stroke="{stroke_col}" stroke-opacity="0.35" stroke-width="0.8"/>'
            )
            parts.append(
                f'    <text x="{lx:.1f}" y="{ly + 0.5:.1f}" text-anchor="middle" fill="{stroke_col}" '
                f'font-family="{FONT_FAMILY}" font-size="9.5" font-weight="600">{_esc(lbl)}</text>'
            )
        parts.append('  </g>')

    # Styled node cards (100% pure SVG primitives)
    for n in layout["positionedNodes"]:
        nx, ny, nw, nh = n["x"], n["y"], n["w"], n["h"]
        pal = NODE_PALETTES.get(n.get("palette") or "other", NODE_PALETTES["other"])
        role_txt = str(n.get("role_label") or "节点")
        ext_txt = (n["ext"].lstrip(".").upper() if n.get("ext") else "FILE")
        dir_txt = _truncate_single_line(n["dir"] if n.get("dir") else "root", 16.0)
        foot_right = f"{ext_txt} · {_format_size(n.get('size', 0))}"
        name_lines = _wrap_text_lines(n["label"], max_units=27.0, max_lines=2)

        pill_w = min(nw - 28.0, max(54.0, sum(_char_units(c) for c in role_txt) * 6.0 + 14.0))

        parts.extend([
            '  <g>',
            # Subtle pure-SVG 1.1 offset shadow
            f'    <rect x="{nx + 1.5:.1f}" y="{ny + 2.5:.1f}" width="{nw:.1f}" height="{nh:.1f}" '
            f'rx="11" ry="11" fill="#0f172a" fill-opacity="0.06"/>',
            # Main card body
            f'    <rect x="{nx:.1f}" y="{ny:.1f}" width="{nw:.1f}" height="{nh:.1f}" '
            f'rx="11" ry="11" fill="{pal["card_bg"]}" stroke="{pal["border"]}" stroke-width="1.35"/>',
            # Left accent stripe
            f'    <rect x="{nx + 3.5:.1f}" y="{ny + 8:.1f}" width="4" height="{nh - 16:.1f}" '
            f'rx="2" ry="2" fill="{pal["accent"]}"/>',
            # Role pill
            f'    <rect x="{nx + 13:.1f}" y="{ny + 8:.1f}" width="{pill_w:.1f}" height="16" '
            f'rx="8" ry="8" fill="{pal["pill_bg"]}"/>',
            f'    <text x="{nx + 13 + pill_w / 2.0:.1f}" y="{ny + 19.5:.1f}" text-anchor="middle" '
            f'fill="{pal["pill_fg"]}" font-family="{FONT_FAMILY}" font-size="9.8" font-weight="700">'
            f'{_esc(role_txt)}</text>',
        ])

        if len(name_lines) == 1:
            parts.append(
                f'    <text x="{nx + 14:.1f}" y="{ny + 44:.1f}" fill="#0f172a" '
                f'font-family="{MONO_FONT_FAMILY}" font-size="11.5" font-weight="700">'
                f'{_esc(name_lines[0])}</text>'
            )
        else:
            parts.append(
                f'    <text x="{nx + 14:.1f}" y="{ny + 37.5:.1f}" fill="#0f172a" '
                f'font-family="{MONO_FONT_FAMILY}" font-size="10.8" font-weight="700">'
                f'<tspan x="{nx + 14:.1f}" dy="0">{_esc(name_lines[0])}</tspan>'
                f'<tspan x="{nx + 14:.1f}" dy="13.5">{_esc(name_lines[1])}</tspan>'
                f'</text>'
            )

        # Card footer divider + dir & size
        parts.extend([
            f'    <line x1="{nx + 13:.1f}" y1="{ny + nh - 18:.1f}" x2="{nx + nw - 11:.1f}" y2="{ny + nh - 18:.1f}" '
            f'stroke="#f1f5f9" stroke-width="1"/>',
            f'    <text x="{nx + 14:.1f}" y="{ny + nh - 6.5:.1f}" fill="#64748b" '
            f'font-family="{MONO_FONT_FAMILY}" font-size="9.5">{_esc(dir_txt)}</text>',
            f'    <text x="{nx + nw - 11:.1f}" y="{ny + nh - 6.5:.1f}" text-anchor="end" fill="#64748b" '
            f'font-family="{MONO_FONT_FAMILY}" font-size="9.5">{_esc(foot_right)}</text>',
            '  </g>',
        ])

    parts.append("</svg>\n")
    return "\n".join(parts)


def _build_topology_summary(graph: Dict[str, Any]) -> Tuple[str, str]:
    """Return ``(detailed_topology_markdown, concise_embed_lines)``."""
    nodes = list(graph.get("nodes") or [])
    edges = list(graph.get("edges") or [])
    titles_map = _layer_titles(bool(graph.get("has_two_tier_subskills")))

    by_layer: Dict[int, List[Dict[str, Any]]] = {}
    for n in nodes:
        by_layer.setdefault(int(n.get("layer", 0)), []).append(n)

    bullets: List[str] = []
    concise_parts: List[str] = []
    for ly in sorted(by_layer.keys()):
        lnodes = by_layer[ly]
        ltitle = titles_map.get(ly, f"L{ly}")
        preview_names = ", ".join(f"`{n['path']}`" for n in lnodes[:5])
        if len(lnodes) > 5:
            preview_names += f" 等 {len(lnodes)} 个节点"
        bullets.append(f"- **{ltitle}**（{len(lnodes)} 节点）：{preview_names}")
        short_lbl = ltitle.split(" ")[0]
        short_files = " / ".join(f"`{n['label']}`" for n in lnodes[:3])
        if len(lnodes) > 3:
            short_files += f" (+{len(lnodes) - 3})"
        concise_parts.append(f"**{short_lbl}** {short_files}")

    if edges:
        edge_samples = [f"`{e['source']}` → `{e['target']}` ({e['label']})" for e in edges[:6]]
        more = f" 等共 {len(edges)} 条有向依赖边" if len(edges) > 6 else f"（共 {len(edges)} 条有向依赖边）"
        bullets.append(f"- **有向调度与依赖边**：{'; '.join(edge_samples)}{more}")

    concise_lines = (
        f"- **拓扑规模**：共 **{len(by_layer)}** 层、**{len(nodes)}** 个文件节点、**{len(edges)}** 条有向调度/算子依赖边。\n"
        f"- **分层链路**：{' → '.join(concise_parts)}"
    )
    return "\n".join(bullets), concise_lines


def _content_fingerprint(skill_slug: str, file_entries: List[Dict[str, Any]]) -> str:
    h = hashlib.sha256()
    h.update(f"rooftop-lab-svg-v1::{skill_slug}\n".encode("utf-8"))
    for e in sorted(file_entries, key=lambda x: x["path"]):
        h.update(f"{e['path']}:{e.get('size', 0)}:{e.get('sha1', '')}\n".encode("utf-8"))
    return h.hexdigest()[:8]


def visualize_skill(target: str, *, write_svg: bool = True) -> Dict[str, Any]:
    """Inspect a skill by filesystem path or registered skill ID and render pure SVG when heterogeneous."""
    raw_target = str(target or "").strip()
    if not raw_target:
        raise ValueError("缺少 target 参数（请传入 Skill 名称/ID 或本地目录/文件路径）")

    skill_dir: Optional[Path] = None
    file_entries: List[Dict[str, Any]] = []
    text_loader: Optional[Callable[[str], str]] = None
    fallback_title = ""

    # 1. Check if target resolves to an existing filesystem path (file or directory)
    as_path = _parse_target_as_path(raw_target)
    if as_path is not None:
        skill_dir = _walk_up_to_skill_dir(as_path)
        if skill_dir is None:
            return {
                "ok": False,
                "is_skill": False,
                "is_heterogeneous": False,
                "should_render": False,
                "skill_name": as_path.name,
                "skill_dir": as_path.as_posix(),
                "svg_path": None,
                "markdown_embed": "",
                "error": f"目标路径不是包含 SKILL.md 或 manifest.json 的有效 Skill 目录：{as_path.as_posix()}",
            }

    # 2. Otherwise search registered RoofTop Lab skill stores by ID / slug / UID
    if skill_dir is None:
        skill_dir = _resolve_registered_skill_dir(raw_target)

    if skill_dir is not None:
        file_entries = _collect_visible_skill_files(skill_dir)

        def _disk_loader(rel_p: str) -> str:
            assert skill_dir is not None
            fp = (skill_dir / rel_p).resolve()
            if not fp.is_relative_to(skill_dir.resolve()) or not fp.is_file():
                return ""
            return fp.read_text(encoding="utf-8-sig", errors="replace")[:200_000]

        text_loader = _disk_loader
    else:
        # 3. Fallback to virtual/cached skill_graph entry if available
        try:
            from . import skill_graph
            entry = skill_graph._find_entry(raw_target)
            fallback_title = str(entry.get("title") or "")
            if entry.get("_dir") and Path(entry["_dir"]).is_dir():
                skill_dir = Path(entry["_dir"]).resolve()
                file_entries = _collect_visible_skill_files(skill_dir)
                text_loader = lambda rel_p: (skill_dir / rel_p).read_text(encoding="utf-8-sig", errors="replace")[:200_000]
            elif isinstance(entry.get("_virtual_files"), dict):
                vfiles: Dict[str, str] = entry["_virtual_files"]
                for rel_k, txt_v in sorted(vfiles.items()):
                    if PurePosixPath(rel_k).name in IGNORED_NAMES or PurePosixPath(rel_k).name.startswith("."):
                        continue
                    raw_b = str(txt_v).encode("utf-8")
                    file_entries.append({
                        "path": rel_k,
                        "size": len(raw_b),
                        "sha1": hashlib.sha1(raw_b).hexdigest(),
                    })
                text_loader = lambda rel_p: str(vfiles.get(rel_p, ""))[:200_000]
        except Exception:
            pass

    if not file_entries or text_loader is None:
        raise ValueError(f"未找到指定 Skill 或本地路径：{raw_target}")

    skill_slug, skill_title, manifest = _extract_skill_metadata(
        skill_dir,
        file_entries,
        text_loader,
        fallback_name=raw_target,
    )
    if fallback_title and (not skill_title or skill_title == skill_slug):
        skill_title = fallback_title

    skill_dir_posix = skill_dir.resolve().as_posix() if skill_dir is not None else ""
    dag = build_heterogeneous_dag(file_entries, text_loader, manifest=manifest)

    if not dag["is_heterogeneous"]:
        return {
            "ok": True,
            "is_skill": True,
            "is_heterogeneous": False,
            "should_render": False,
            "skill_name": skill_slug,
            "skill_title": skill_title,
            "skill_dir": skill_dir_posix,
            "node_count": dag["node_count"],
            "edge_count": 0,
            "svg_path": None,
            "topology_summary": f"- **单节点扁平 Skill (`SKILL.md`)**：`{skill_slug}` 仅包含单个 `SKILL.md` 入口文档，不生成异构结构图。",
            "markdown_embed": "",
            "graph": dag,
        }

    svg_xml = render_standalone_svg(dag, skill_name=skill_slug, skill_title=skill_title)
    hash8 = _content_fingerprint(skill_slug, file_entries)
    safe_slug = _safe_slug(skill_slug)
    out_dir = (_active_data_lake() / "skill_graphs").resolve()
    svg_file = (out_dir / f"{safe_slug}-{hash8}.svg").resolve()

    if write_svg:
        out_dir.mkdir(parents=True, exist_ok=True)
        tmp_file = out_dir / f".{safe_slug}-{hash8}.{os.getpid()}.svg.tmp"
        tmp_file.write_text(svg_xml, encoding="utf-8")
        tmp_file.replace(svg_file)

    svg_path_posix = svg_file.as_posix() if write_svg else None
    topology_summary, concise_lines = _build_topology_summary(dag)
    display_name = skill_title if (skill_title and skill_title != skill_slug) else skill_slug
    embed_target = svg_path_posix or ""
    markdown_embed = (
        f"### 异构 Skill 可视化结构：`{skill_slug}`\n"
        f"![{display_name} 异构 Skill 结构图]({embed_target})\n"
        f"{concise_lines}"
    )

    return {
        "ok": True,
        "is_skill": True,
        "is_heterogeneous": True,
        "should_render": True,
        "skill_name": skill_slug,
        "skill_title": skill_title,
        "skill_dir": skill_dir_posix,
        "node_count": dag["node_count"],
        "edge_count": dag["edge_count"],
        "svg_path": svg_path_posix,
        "topology_summary": topology_summary,
        "markdown_embed": markdown_embed,
        "graph": dag,
        **({"svg_xml": svg_xml} if not write_svg else {}),
    }


def render_skill_svg_bytes(target: str) -> Tuple[Optional[bytes], Dict[str, Any]]:
    """Return ``(svg_utf8_bytes_or_None, visualization_meta)`` for ``GET /api/skills/graph.svg``."""
    info = visualize_skill(target, write_svg=True)
    if not info.get("ok") or not info.get("is_heterogeneous") or not info.get("svg_path"):
        return None, info
    svg_fp = Path(info["svg_path"])
    return svg_fp.read_bytes(), info
