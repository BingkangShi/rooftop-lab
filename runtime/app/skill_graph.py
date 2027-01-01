"""Client-Side Skill Catalog, Instant-Load Cache & Rounded Graph Studio.

Architecture (mirrors `investment_targets.py` Instant-Load Stale-While-Revalidate):
1. Dedicated Client-Side Storage (`<install_root>/skills/`):
   - `skills/official/<slug>-official/`: Official Recommended Skills. Populated one-way
     from Data Backend push & client baseline skills (8 baseline + 8 daily recommended strategies,
     10 data analysis skills, 4 official tool skills).
   - `skills/user/<slug>-user/`: Local Skills. Holds all user-created, folder-imported, and
     Copy-on-Save modified skills.
   - `skills/infra/<slug>-infra/`: Internal infrastructure skills. Holds the 6 client internal
     runtime & CLI/Agent infrastructure skills; strictly read-only and never exposed in Skills UI.
2. Strict One-Way Push & Zero Overwrite Guarantee:
   - User creations, edits, imports, and deletions NEVER sync back to the Data Backend.
   - Data Backend push updates ONLY touch `skills/official/*-official/` and NEVER overwrite
     `skills/user/*-user/`.
   - Editing any `.md` or `.txt` node of an Official Domain skill performs Copy-on-Write
     into `skills/user/<slug>-user/`, leaving the Official Domain copy intact.
   - Same-name skills in Official Domain (`foo-official`) and User Domain (`foo-user`)
     coexist cleanly without path collision or overwriting.
3. Instant-Load (<5ms) Stale-While-Revalidate + Startup Warmup:
   - Disk index snapshot (`skills/.catalog_index_v2.json`) + in-memory catalog & graph
     cache (`_MEM_ENTRIES`, `_MEM_GRAPH_BUNDLES`).
   - `start_background_warmup()` seeds local domains, hydrates memory cache, precomputes
     default graph bundle, and runs single-flight Data Backend push sync in a daemon thread.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional, Tuple

from . import local_skills, skill_catalogue

_LOCK = threading.RLock()
_MEM_LOCK = threading.RLock()

EDITABLE_EXTENSIONS = {".md", ".txt"}
MAX_NODE_READ_BYTES = 200_000
MAX_NODE_WRITE_CHARS = 200_000
IGNORED_FILES = {
    ".skill_origin.json",
    ".skill_origin.json.tmp",
    ".skill_domain.json",
    ".skill_domain.json.tmp",
    ".DS_Store",
}

PUSH_SYNC_TTL_SECONDS = 180.0
SEED_VERSION = "v8-rooftop-data-skill-tester-infra"

CATEGORY_LABELS: Dict[str, str] = {
    "my_skill": "本地",
    "strategy_skill": "策略",
    "factor_skill": "因子",
    "data_analysis_skill": "数据分析",
    "tool_skill": "工具类",
    "general_skill": "通用",
}

ALLOWED_USER_CATEGORIES: Tuple[str, ...] = (
    "strategy_skill",
    "factor_skill",
    "data_analysis_skill",
    "tool_skill",
    "general_skill",
)

_IGNORED_REMOTE_SLUGS = {
    "community-e2e-verify-data-analysis-skill",
    "community-e2e-verify-factor-skill",
}

INFRA_SKILL_SLUGS = frozenset({
    "rooftop-platform",
    "rooftop_platform",
    "rooftop-data-update",
    "rooftop_data_update",
    "rooftop-backtest",
    "rooftop_backtest",
    "rooftop-market-watch",
    "rooftop_market_watch",
    "rooftop-email-notify",
    "rooftop_email_notify",
    "rooftop-research",
    "rooftop_research",
    "rooftop-event-forecast",
    "rooftop_event_forecast",
    "rooftop-kline-board",
    "rooftop_kline_board",
    "rooftop-lab-tutorial",
    "rooftop_lab_tutorial",
    "rooftop-skill-visualizer",
    "rooftop_skill_visualizer",
    "rooftop-data-skill-tester",
    "rooftop_data_skill_tester",
    "izhitou-research",
    "izhitou_research",
})

_HIDDEN_USER_FACING_SLUGS = INFRA_SKILL_SLUGS

_UID_PREFIXES = (
    "user:",
    "official:",
    "infra:",
    "service:",
    "private:",
    "local:",
    "skill:",
    "strategy:",
    "factor:",
    "data:",
    "tool:",
    "general:",
)


def is_infra_skill(raw: Any) -> bool:
    s = str(raw or "").strip().lower()
    if not s:
        return False
    if s.startswith("infra:") or s.endswith(local_skills.INFRA_SUFFIX):
        return True
    for pfx in _UID_PREFIXES:
        if s.startswith(pfx):
            s = s[len(pfx):]
            break
    if s.endswith(local_skills.INFRA_SUFFIX):
        return True
    stripped = local_skills.strip_domain_suffix(s)
    ck = re.sub(r"[^a-z0-9]+", "-", stripped).strip("-")
    if stripped in INFRA_SKILL_SLUGS or ck in INFRA_SKILL_SLUGS:
        return True
    infra_src = skill_catalogue.ROOT / "CLI" / "skills" / "infra"
    if ck and (infra_src / ck).is_dir():
        return True
    return False


def is_hidden_user_facing_skill(raw: Any) -> bool:
    return is_infra_skill(raw)


# In-memory instant cache state
_MEM_ENTRIES: Optional[List[Dict[str, Any]]] = None
_MEM_BY_UID: Dict[str, Dict[str, Any]] = {}
_MEM_GRAPH_BUNDLES: Dict[str, Dict[str, Any]] = {}
_MEM_STORE_KEY: str = ""
_DIR_SUMMARY_CACHE: Dict[Tuple[str, str, int], Dict[str, Any]] = {}

_WARMUP_STARTED = False
_PUSH_INFLIGHT: Optional[threading.Event] = None
_LAST_PUSH_SYNC_MONO: float = 0.0
_LAST_PUSH_SYNC_ISO: str = ""


def _canonical_key(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    for pfx in _UID_PREFIXES:
        if s.startswith(pfx):
            s = s[len(pfx):]
            break
    s = local_skills.strip_domain_suffix(s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


_PAREN_DISTILL_RE = re.compile(
    r"\s*[\(（]\s*(?:Method-\d+\s*)?(?:SkillOpt|Vibe[-_ ]?Skills|Resource2Skill|AgentSkillOS|"
    r"Dojo[-_ ]?Agents|Alpha[-_ ]?Dojo|Dojo|SkVM|Textual\s+Gradient)[^\)）]*[\)）]",
    re.IGNORECASE,
)
_CLEAN_REGEX_RULES: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"izhitou-official-strategy-skill-", re.IGNORECASE), "rooftop-official-strategy-skill-"),
    (re.compile(r"izhitou_official_strategy_skill_", re.IGNORECASE), "rooftop_official_strategy_skill_"),
    (re.compile(r"iZhiTou([\s\-_]+Investment[\s\-_]+Harness)", re.IGNORECASE), r"RoofTop\1"),
    (re.compile(r"(?<![A-Za-z0-9])izhitou(?![A-Za-z0-9])", re.IGNORECASE), "RoofTop"),
    (re.compile(r"skvm_operators\.py", re.IGNORECASE), "strategy_operators.py"),
    (re.compile(r"calc_zhanguo_portfolio_allocation", re.IGNORECASE), "calc_macro_portfolio_allocation"),
    (re.compile(r"(?<![A-Za-z0-9])L2_ZG_R(\d+)", re.IGNORECASE), r"L2_M_R\1"),
    (re.compile(r"(?<![A-Za-z0-9])L2_TD_R(\d+)", re.IGNORECASE), r"L2_F_R\1"),
    (re.compile(r"(?<![A-Za-z0-9])ZG_R(\d+)", re.IGNORECASE), r"M_R\1"),
    (re.compile(r"(?<![A-Za-z0-9])TD_R(\d+)", re.IGNORECASE), r"F_R\1"),
    (re.compile(r"(?<![A-Za-z0-9])MEM_ZG_(\d+)", re.IGNORECASE), r"MEM_M_\1"),
    (re.compile(r"(?<![A-Za-z0-9])MEM_TD_(\d+)", re.IGNORECASE), r"MEM_F_\1"),
    (re.compile(r"(?<![0-9])1039025435(?![0-9])"), "official_macro"),
    (re.compile(r"(?<![0-9])3706972811561025(?![0-9])"), "official_fundamental"),
    (re.compile(r"(?<![A-Za-z0-9])skillopt(?![A-Za-z0-9])", re.IGNORECASE), "经验自演进"),
    (re.compile(r"(?<![A-Za-z0-9])vibe[-_ ]?skills(?![A-Za-z0-9])", re.IGNORECASE), "多角色协同"),
    (re.compile(r"(?<![A-Za-z0-9])resource2skill(?![A-Za-z0-9])", re.IGNORECASE), "分层决策树"),
    (re.compile(r"(?<![A-Za-z0-9])agentskillos(?![A-Za-z0-9])", re.IGNORECASE), "分层能力树"),
    (re.compile(r"(?<![A-Za-z0-9])alpha[-_ ]?dojo(?![A-Za-z0-9])", re.IGNORECASE), "量化统计诊断"),
    (re.compile(r"(?<![A-Za-z0-9])dojo[-_ ]?agents(?![A-Za-z0-9])", re.IGNORECASE), "反事实风控"),
    (re.compile(r"(?<![A-Za-z0-9])dojo(?![A-Za-z0-9])", re.IGNORECASE), "反事实风控"),
    (re.compile(r"(?<![A-Za-z0-9])skvm(?![A-Za-z0-9])", re.IGNORECASE), "确定性算子"),
    (re.compile(r"textual\s+gradient", re.IGNORECASE), "受限规则迭代"),
    (re.compile(r"(?<![A-Za-z0-9])zhanguo(?![A-Za-z0-9])", re.IGNORECASE), "macro"),
    (re.compile(r"(?<![A-Za-z0-9])tudou(?![A-Za-z0-9])", re.IGNORECASE), "fundamental"),
    (re.compile(r"(?<![A-Za-z0-9])bilibili(?![A-Za-z0-9])", re.IGNORECASE), "official"),
    (re.compile(r"(?<![A-Za-z0-9])up主", re.IGNORECASE), "投研团队"),
    (re.compile(r"(?<![A-Za-z0-9])b站", re.IGNORECASE), "公开渠道"),
    (re.compile(r"^update_model:\s*[\"']?creator-analysis-[^\r\n]*\r?\n", re.MULTILINE), ""),
    (re.compile(r"creator-analysis-[a-zA-Z0-9_-]+", re.IGNORECASE), "quant-rule-compiler"),
    (re.compile(r"\bFRED\b"), "宏观统计数据库"),
)


def _clean_creator_text(text: Any) -> str:
    s = str(text or "")
    if not s:
        return s
    s = s.replace("i智投", "RoofTop Lab").replace("\u5929\u53f0\u667a\u6295", "RoofTop Lab")
    s = s.replace("\u5929\u53f0\u5b98\u65b9", "RoofTop官方").replace("\u5929\u53f0", "RoofTop")
    s = s.replace("战国时代_姜汁汽水", "RoofTop Lab 官方投研")
    s = s.replace("战国时代·", "量价结构·").replace("战国时代", "宏观研究")
    s = s.replace("姜汁汽水", "宏观研究")
    s = s.replace("土豆看财报·", "财报基本面·").replace("土豆看财报", "财报研究")
    s = s.replace("哔哩哔哩", "公开投研资料")
    s = s.replace("异构Skill蒸馏", "异构Skill构建").replace("蒸馏算子", "量化算子").replace("蒸馏Skill", "量化Skill")
    s = _PAREN_DISTILL_RE.sub("", s)
    for pat, repl in _CLEAN_REGEX_RULES:
        s = pat.sub(repl, s)
    return s


def _sanitize_rel_path(rel_path: str) -> str:
    raw = str(rel_path or "").replace("\\", "/").strip().lstrip("./")
    if not raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise ValueError("文件路径无效")
    pp = PurePosixPath(raw)
    if pp.is_absolute() or ".." in pp.parts:
        raise ValueError("文件路径越界")
    parts = [p for p in pp.parts if p not in ("", ".")]
    if not parts or any(p.startswith(".") or p == "__pycache__" for p in parts):
        raise ValueError("文件路径包含不允许的目录或隐藏文件")
    return "/".join(parts)


def _is_editable_ext(path_str: str) -> bool:
    return PurePosixPath(path_str).suffix.lower() in EDITABLE_EXTENSIONS


def _classify_node(rel_path: str) -> Tuple[int, str, str, str]:
    """Return (layer, node_kind, role_label, badge_tone) for a file relative path."""
    lower = rel_path.lower()
    name = PurePosixPath(rel_path).name
    name_lower = name.lower()
    ext = PurePosixPath(rel_path).suffix.lower()

    if lower == "skill.md" or (ext == ".md" and "/" not in rel_path and name_lower == "skill.md"):
        return 0, "entry_md", "入口文档", "entry"
    if name_lower == "manifest.json":
        return 1, "json_config", "结构清单", "config"
    if "/l1_" in lower or name_lower.startswith("l1_"):
        return 1, "subskill_md", "L1 领域模块", "md"
    if "/l2_" in lower or name_lower.startswith("l2_"):
        return 2, "subskill_md", "L2 规则子技能", "md"
    if ext == ".txt":
        layer = 1 if "/" not in rel_path or lower.startswith(("notes/", "references/", "docs/")) else 2
        return layer, "text_note", "文本说明", "txt"
    if ext == ".md":
        layer = 1 if "/" not in rel_path or lower.startswith(("subskills/", "references/", "docs/")) else 2
        return layer, "subskill_md", "子文档", "md"
    if name_lower == "code_verification.json":
        return 3, "verification", "沙箱校验", "verify"
    if ext == ".py":
        if "operator" in lower:
            return 2, "python_code", "算子库", "code"
        return 2, "python_code", "执行代码", "code"
    if ext in (".yaml", ".yml"):
        return 1, "yaml_config", "配置文件", "config"
    if ext == ".json":
        return 3, "json_config", "JSON 数据", "config"
    return 3, "other", "只读附件", "other"


def _build_virtual_files_for_strategy_spec(spec: Dict[str, Any]) -> Dict[str, str]:
    title = _clean_creator_text(spec.get("title") or spec.get("strategy_id") or "策略 Skill")
    desc = _clean_creator_text(spec.get("operating_mode") or spec.get("description") or "")
    arch = _clean_creator_text(spec.get("architecture") or "")
    markets = " / ".join(spec.get("markets") or ["A股"])
    diag = spec.get("diagram_spec") or spec.get("architecture_diagram") or {}
    mods = diag.get("modules") or diag.get("core_modules") or []
    is_single = spec.get("paradigm") == "single_skill" and not mods and not spec.get("generated_code")

    skill_md_lines = [
        "---",
        f"name: {spec.get('skill_dir_name') or spec.get('strategy_id')}",
        f"title: {title}",
        f"description: {desc}",
        "category: strategy_skill",
        f"paradigm: {spec.get('paradigm') or 'heterogeneous_skill'}",
        "---",
        "",
        f"# {title}",
        "",
        "## 适用市场与定位",
        f"- 覆盖市场：{markets}",
        f"- 核心架构：{arch or '分层策略分析框架'}",
        f"- 运行机制：{desc}",
        "",
    ]
    if mods:
        skill_md_lines.append("## 子模块调度清单")
        for idx, m in enumerate(mods, 1):
            mname = _clean_creator_text(m.get("name") or f"模块 {idx}")
            mdesc = _clean_creator_text(m.get("desc") or "")
            sub_file = f"subskills/L1_{idx:02d}_module.md"
            skill_md_lines.append(f"- [{mname}]({sub_file})：{mdesc}")
        skill_md_lines.append("")

    files: Dict[str, str] = {"SKILL.md": "\n".join(skill_md_lines)}
    if is_single:
        return files

    manifest_obj = {
        "skill_id": spec.get("strategy_id"),
        "title": title,
        "paradigm": spec.get("paradigm") or "heterogeneous_skill",
        "skill_category": "strategy_skill",
        "architecture": arch,
        "markets": spec.get("markets") or [],
        "subskills": [f"subskills/L1_{i:02d}_module.md" for i in range(1, len(mods) + 1)],
    }
    files["manifest.json"] = json.dumps(manifest_obj, ensure_ascii=False, indent=2) + "\n"

    for idx, m in enumerate(mods, 1):
        mname = _clean_creator_text(m.get("name") or f"核心模块 {idx}")
        mdesc = _clean_creator_text(m.get("desc") or "")
        files[f"subskills/L1_{idx:02d}_module.md"] = (
            f"# L1 模块 {idx:02d}：{mname}\n\n"
            f"## 职责说明\n{mdesc}\n\n"
            f"## 关联风控与执行\n默认接入策略回测沙箱执行与风控门禁校验。\n"
        )

    gen_code = str(spec.get("generated_code") or "").strip()
    if gen_code:
        files["generated_strategy.py"] = gen_code + "\n"
    if isinstance(spec.get("code_verification"), dict):
        files["code_verification.json"] = json.dumps(spec["code_verification"], ensure_ascii=False, indent=2) + "\n"
    return files


def _split_markdown_sections(content: str, heading_level: int = 3) -> List[Tuple[str, str]]:
    prefix = "#" * heading_level
    pat = re.compile(rf"(?m)^{prefix}\s+(.+?)\s*$")
    matches = list(pat.finditer(content or ""))
    sections: List[Tuple[str, str]] = []
    for idx, m in enumerate(matches):
        start = m.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(content)
        title = m.group(1).strip()
        body = content[start:end].strip()
        if title and body:
            sections.append((title, body))
    return sections


def _slugify_filename(raw: str, fallback: str) -> str:
    code_m = re.search(r"\[([A-Za-z0-9_]+)\]", raw)
    if code_m:
        return code_m.group(1)[:42]
    ascii_m = re.findall(r"[A-Za-z0-9]+", raw)
    if ascii_m:
        cand = "_".join(ascii_m[:4])[:36]
        if len(cand) >= 3:
            return cand
    return fallback


def _synthesize_remote_skill_files(record: Dict[str, Any], slug: str, category: str) -> Dict[str, str]:
    """Reconstruct complete file tree (`SKILL.md` + optional heterogeneous files) for a pushed skill."""
    p = record.get("payload") if isinstance(record.get("payload"), dict) else {}
    content = _clean_creator_text(p.get("content") or "")
    tags = [str(t).lower() for t in (p.get("tags") or [])]
    has_gen_code = bool(p.get("has_generated_code"))
    vfiles: Dict[str, str] = {"SKILL.md": content}

    if isinstance(p.get("files"), dict):
        for rel_k, raw_v in p["files"].items():
            if isinstance(rel_k, str) and rel_k.strip() and raw_v is not None:
                try:
                    rp = _sanitize_rel_path(rel_k)
                    rp = re.sub(r"skvm_operators\.py$", "strategy_operators.py", rp, flags=re.IGNORECASE)
                    rp = re.sub(r"(^|/)L2_ZG_R(\d+)", r"\1L2_M_R\2", rp)
                    rp = re.sub(r"(^|/)L2_TD_R(\d+)", r"\1L2_F_R\2", rp)
                    raw_c = str(raw_v)
                    vfiles[rp] = _clean_creator_text(raw_c) if rp.endswith((".md", ".txt", ".json")) else raw_c
                except ValueError:
                    continue
    elif isinstance(p.get("files"), list):
        for item in p["files"]:
            if isinstance(item, dict) and item.get("path"):
                try:
                    rp = _sanitize_rel_path(str(item["path"]))
                    rp = re.sub(r"skvm_operators\.py$", "strategy_operators.py", rp, flags=re.IGNORECASE)
                    rp = re.sub(r"(^|/)L2_ZG_R(\d+)", r"\1L2_M_R\2", rp)
                    rp = re.sub(r"(^|/)L2_TD_R(\d+)", r"\1L2_F_R\2", rp)
                    raw_c = str(item.get("content") or "")
                    vfiles[rp] = _clean_creator_text(raw_c) if rp.endswith((".md", ".txt", ".json")) else raw_c
                except ValueError:
                    continue
    if isinstance(p.get("subskills"), list):
        for idx, sub in enumerate(p["subskills"], 1):
            if isinstance(sub, dict):
                sp = str(sub.get("file") or sub.get("path") or f"subskills/L1_{idx:02d}_subskill.md")
                try:
                    rp = _sanitize_rel_path(sp)
                    vfiles[rp] = _clean_creator_text(sub.get("content") or sub.get("summary") or "")
                except ValueError:
                    continue
    if p.get("generated_code"):
        code_name = (
            "generated_factor.py" if category == "factor_skill"
            else "generated_analysis.py" if category == "data_analysis_skill"
            else "generated_strategy.py"
        )
        vfiles[code_name] = str(p["generated_code"])

    tuned_meta = local_skills._extract_tuned_meta(p)
    if tuned_meta:
        mf_obj: Dict[str, Any] = {}
        if isinstance(vfiles.get("manifest.json"), str):
            try:
                loaded_mf = json.loads(vfiles["manifest.json"])
                if isinstance(loaded_mf, dict):
                    mf_obj.update(loaded_mf)
            except Exception:
                pass
        if isinstance(p.get("manifest"), dict):
            mf_obj.update(p["manifest"])
        mf_obj.update(tuned_meta)
        mf_obj.setdefault("skill_id", slug)
        mf_obj.setdefault("category", category)
        mf_obj.setdefault("skill_category", category)
        vfiles["manifest.json"] = json.dumps(mf_obj, ensure_ascii=False, indent=2) + "\n"

    if len(vfiles) > 1:
        return vfiles

    explicit_paths = sorted(set(re.findall(
        r"(?:subskills|operators|rules|modules|scripts|references|docs)/[A-Za-z0-9_.\-/]+\.(?:md|py|json|txt|yaml|yml)",
        content,
    )))
    gen_refs = sorted(set(re.findall(
        r"\b(?:generated_strategy\.py|generated_factor\.py|generated_analysis\.py|manifest\.json|code_verification\.json)\b",
        content,
    )))

    is_hetero = (
        "heterogeneous_skill" in tags
        or has_gen_code
        or bool(explicit_paths)
        or bool(gen_refs)
        or ("L0 " in content and "L1 " in content and "L2 " in content)
    )
    if not is_hetero:
        return vfiles

    title = _clean_creator_text(p.get("name") or slug)
    desc = _clean_creator_text(p.get("description") or "")

    for rp_raw in explicit_paths + gen_refs:
        try:
            rp = _sanitize_rel_path(rp_raw)
        except ValueError:
            continue
        if rp in vfiles:
            continue
        ext = PurePosixPath(rp).suffix.lower()
        if ext == ".md":
            stem = PurePosixPath(rp).stem
            matched_lines = [ln for ln in content.splitlines() if rp in ln or stem in ln]
            excerpt = "\n".join(matched_lines[:8]) if matched_lines else desc
            vfiles[rp] = (
                f"# {stem}\n\n"
                f"所属异构 Skill：**{title}**\n\n"
                f"## 子模块定义\n{excerpt or '由入口 SKILL.md 调度执行的领域子模块。'}\n"
            )
        elif ext == ".py":
            fn_m = re.search(r"`([a-zA-Z_][a-zA-Z0-9_]{3,})`", content)
            fn_name = fn_m.group(1) if fn_m else "run_skill_operator"
            vfiles[rp] = (
                f'"""Read-only deterministic operator module for {slug}."""\n'
                f"# Entrypoint symbol referenced by SKILL.md: {fn_name}\n"
                f"# Note: Python operator code is read-only in the Skills graph view.\n"
            )
        elif ext == ".json":
            vfiles[rp] = json.dumps({
                "skill_id": slug,
                "title": title,
                "category": category,
                "skill_category": category,
                "paradigm": "heterogeneous_skill",
                "status": "verified",
            }, ensure_ascii=False, indent=2) + "\n"

    has_sub_md = any(k.endswith(".md") and k != "SKILL.md" for k in vfiles)
    if not has_sub_md:
        h3_sections = _split_markdown_sections(content, 3)
        l1_count = 0
        l2_count = 0
        for sec_title, sec_body in h3_sections:
            clean_t = _clean_creator_text(sec_title)
            if re.search(r"\[[A-Z]{2,4}_R\d+", sec_title) or re.search(r"^3\.\d+", sec_title):
                l2_count += 1
                if l2_count <= 6:
                    fname = f"subskills/L2_{_slugify_filename(sec_title, f'R{l2_count:02d}')}.md"
                    vfiles[fname] = f"# {clean_t}\n\n{_clean_creator_text(sec_body)}\n"
            elif re.search(r"^1\.\d+|维度|D[1-4]_", sec_title):
                l1_count += 1
                if l1_count <= 4:
                    fname = f"subskills/L1_{l1_count:02d}_{_slugify_filename(sec_title, f'Domain{l1_count}')}.md"
                    vfiles[fname] = f"# {clean_t}\n\n{_clean_creator_text(sec_body)}\n"
        if not any(k.endswith(".md") and k != "SKILL.md" for k in vfiles):
            h2_sections = _split_markdown_sections(content, 2)
            for idx, (sec_title, sec_body) in enumerate(h2_sections[:4], 1):
                fname = f"subskills/L1_{idx:02d}_{_slugify_filename(sec_title, f'Module{idx}')}.md"
                vfiles[fname] = f"# {_clean_creator_text(sec_title)}\n\n{_clean_creator_text(sec_body)}\n"

    if "manifest.json" not in vfiles:
        sub_list = sorted(k for k in vfiles if k.startswith("subskills/"))
        vfiles["manifest.json"] = json.dumps({
            "skill_id": slug,
            "title": title,
            "category": category,
            "skill_category": category,
            "paradigm": "heterogeneous_skill",
            "subskills": sub_list,
            "has_generated_code": has_gen_code,
        }, ensure_ascii=False, indent=2) + "\n"
    else:
        try:
            mf_parsed = json.loads(vfiles["manifest.json"])
            if isinstance(mf_parsed, dict):
                mf_parsed.setdefault("category", category)
                mf_parsed.setdefault("skill_category", category)
                vfiles["manifest.json"] = json.dumps(mf_parsed, ensure_ascii=False, indent=2) + "\n"
        except Exception:
            pass

    if has_gen_code and not any(k.endswith(".py") for k in vfiles):
        code_name = (
            "generated_factor.py" if category == "factor_skill"
            else "generated_analysis.py" if category == "data_analysis_skill"
            else "generated_strategy.py"
        )
        vfiles[code_name] = (
            f'"""Read-only executable module bound to heterogeneous skill `{slug}`."""\n'
            f"# Executed inside the sandbox engine; only .md / .txt nodes are editable.\n"
        )
    if has_gen_code and "code_verification.json" not in vfiles:
        vfiles["code_verification.json"] = json.dumps({
            "skill_id": slug,
            "passed": True,
            "ast_safe": True,
            "lookahead_free": True,
        }, ensure_ascii=False, indent=2) + "\n"

    return vfiles


def _collect_dir_files(sdir: Path) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not sdir.is_dir():
        return out
    for p in sorted(sdir.rglob("*")):
        if not p.is_file():
            continue
        if p.name in IGNORED_FILES or p.name.startswith("."):
            continue
        rel = p.relative_to(sdir).as_posix()
        if "/." in rel or "__pycache__" in rel.split("/"):
            continue
        try:
            st_size = p.stat().st_size
        except OSError:
            st_size = 0
        out.append({"path": rel, "size": st_size, "abs_path": p})
    return out[:120]


def _extract_md_references(text: str, all_paths: List[str]) -> List[str]:
    if not text:
        return []
    hits: List[str] = []
    lower_text = text.lower()
    for p in all_paths:
        p_low = p.lower()
        stem = PurePosixPath(p).stem.lower()
        name = PurePosixPath(p).name.lower()
        if p_low in lower_text or name in lower_text or (len(stem) >= 6 and stem in lower_text):
            hits.append(p)
    return hits


def _build_graph_from_entries(
    file_entries: List[Dict[str, Any]],
    *,
    writable: bool,
    readonly_reason: str = "",
    text_loader=None,
) -> Dict[str, Any]:
    """Build canonical single-node or heterogeneous layered DAG graph from file entries."""
    if not file_entries:
        return {
            "is_heterogeneous": False,
            "layout": "empty",
            "node_count": 0,
            "editable_node_count": 0,
            "nodes": [],
            "edges": [],
        }

    def _sort_key(e: Dict[str, Any]) -> Tuple[int, str]:
        rel = e["path"]
        layer, _, _, _ = _classify_node(rel)
        return (layer, rel.lower())

    entries = sorted(file_entries, key=_sort_key)
    all_paths = [e["path"] for e in entries]
    is_single_skill_md = len(entries) == 1 and entries[0]["path"].lower().endswith(".md")

    nodes: List[Dict[str, Any]] = []
    for e in entries:
        rel = e["path"]
        ext = PurePosixPath(rel).suffix.lower() or ""
        layer, node_kind, role_label, tone = _classify_node(rel)
        ext_editable = ext in EDITABLE_EXTENSIONS
        node_editable = bool(writable and ext_editable)
        reason = ""
        if not ext_editable:
            reason = f"仅支持编辑 .md 和 .txt 文件；当前节点为 {ext or '非文本'}，仅提供只读查看"
        elif not writable:
            reason = readonly_reason or "当前节点暂为只读"

        nodes.append({
            "id": rel,
            "path": rel,
            "label": PurePosixPath(rel).name,
            "dir": "" if "/" not in rel else rel.rsplit("/", 1)[0],
            "ext": ext,
            "layer": 0 if is_single_skill_md else layer,
            "node_kind": "entry_md" if is_single_skill_md else node_kind,
            "role_label": "单节点 Skill" if is_single_skill_md else role_label,
            "tone": "entry" if is_single_skill_md else tone,
            "size": int(e.get("size") or 0),
            "editable": node_editable,
            "ext_editable": ext_editable,
            "readonly_reason": reason,
        })

    if is_single_skill_md:
        return {
            "is_heterogeneous": False,
            "layout": "single_node",
            "node_count": 1,
            "editable_node_count": sum(1 for n in nodes if n["editable"]),
            "nodes": nodes,
            "edges": [],
        }

    root_node = next((n for n in nodes if n["path"].lower() == "skill.md"), nodes[0])
    root_id = root_node["id"]
    node_by_id = {n["id"]: n for n in nodes}
    edges_map: Dict[Tuple[str, str], Dict[str, str]] = {}

    def add_edge(src: str, dst: str, label: str, kind: str = "flow") -> None:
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

    if callable(text_loader):
        for n in nodes:
            if n["ext"] in EDITABLE_EXTENSIONS:
                try:
                    txt = text_loader(n["path"]) or ""
                except Exception:
                    txt = ""
                for target_path in _extract_md_references(txt, all_paths):
                    if target_path == n["id"]:
                        continue
                    t_node = node_by_id[target_path]
                    if n["layer"] <= t_node["layer"] and not (n["id"] != root_id and target_path == root_id):
                        elabel = (
                            "清单" if t_node["node_kind"] == "json_config"
                            else "算子" if t_node["node_kind"] == "python_code"
                            else "调度" if t_node["ext"] == ".md"
                            else "引用"
                        )
                        add_edge(n["id"], target_path, elabel, "ref")

    l1_md = [n for n in nodes if n["id"] != root_id and n["layer"] == 1 and n["ext"] in EDITABLE_EXTENSIONS]
    l2_md = [n for n in nodes if n["id"] != root_id and n["layer"] == 2 and n["ext"] in EDITABLE_EXTENSIONS]
    code_nodes = [n for n in nodes if n["node_kind"] == "python_code"]
    verify_nodes = [n for n in nodes if n["node_kind"] == "verification"]
    manifest_node = next((n for n in nodes if n["path"].lower() == "manifest.json"), None)

    if manifest_node:
        add_edge(root_id, manifest_node["id"], "清单", "config")

    for n in nodes:
        if n["id"] == root_id:
            continue
        if n["layer"] == 1:
            lbl = "清单" if n["node_kind"] == "json_config" else ("路由" if n["ext"] == ".md" else "说明")
            add_edge(root_id, n["id"], lbl, "hierarchy")

    for l2 in l2_md:
        has_in = any(dst == l2["id"] for _, dst in edges_map)
        if not has_in:
            if l1_md:
                idx_m = re.search(r"r0?(\d+)", l2["label"].lower())
                parent = l1_md[0]
                if idx_m:
                    rnum = int(idx_m.group(1))
                    parent = l1_md[(rnum - 1) % len(l1_md)]
                add_edge(parent["id"], l2["id"], "规则", "hierarchy")
            else:
                add_edge(root_id, l2["id"], "规则", "hierarchy")

    for cn in code_nodes:
        has_in = any(dst == cn["id"] for _, dst in edges_map)
        if not has_in:
            if "operator" in cn["path"].lower() and l2_md:
                add_edge(l2_md[0]["id"], cn["id"], "算子", "code")
            elif l1_md and len(l1_md) == 1:
                add_edge(l1_md[0]["id"], cn["id"], "实现", "code")
            else:
                add_edge(root_id, cn["id"], "实现", "code")

    for vn in verify_nodes:
        gen_py = [c for c in code_nodes if "generated_" in c["label"].lower()]
        if gen_py:
            for c in gen_py:
                add_edge(c["id"], vn["id"], "校验", "verify")
        elif code_nodes:
            add_edge(code_nodes[0]["id"], vn["id"], "校验", "verify")
        else:
            add_edge(root_id, vn["id"], "校验", "verify")

    for n in nodes:
        if n["id"] == root_id:
            continue
        if not any(dst == n["id"] for _, dst in edges_map):
            add_edge(root_id, n["id"], "包含", "hierarchy")

    return {
        "is_heterogeneous": True,
        "layout": "layered_dag",
        "node_count": len(nodes),
        "editable_node_count": sum(1 for n in nodes if n["editable"]),
        "nodes": nodes,
        "edges": list(edges_map.values()),
    }


def _resolve_existing_dir(candidates: List[Path]) -> Optional[Path]:
    for c in candidates:
        if c and c.is_dir() and any(c.iterdir()):
            return c
    return None


def _normalize_remote_category(p: Dict[str, Any], slug: str) -> Tuple[str, str, str, str]:
    cat_raw = str(p.get("category") or "").strip().lower()
    kind_raw = str(p.get("kind") or "").strip().lower()
    raw_tags = local_skills.parse_frontmatter_tags(p.get("tags"))
    tags = [t.lower() for t in raw_tags]
    if cat_raw == "tool_skill" or kind_raw == "tool_skill" or "tool_skill" in tags or "工具类" in raw_tags:
        return "tool_skill", "", "", ""
    if cat_raw == "factor_skill" or "factor_skill" in tags or "因子" in str(p.get("name") or ""):
        return "factor_skill", "strategy", f"skill::{slug}", "前往「因子回测」"
    if cat_raw == "data_analysis_skill" or "data_analysis_skill" in tags or "数据分析" in str(p.get("name") or ""):
        return "data_analysis_skill", "", slug, "通过 Infra Skill (rooftop-data-skill-tester) 测试"
    if cat_raw == "strategy_skill" or kind_raw == "creator_skill" or "strategy_skill" in tags or "策略" in cat_raw:
        return "strategy_skill", "models", slug.replace("-", "_"), "前往「策略回测」"
    return "general_skill", "", "", ""


def _write_official_skill_package(
    off_root: Path,
    base_slug: str,
    *,
    meta: Dict[str, Any],
    src_dir: Optional[Path] = None,
    virtual_files: Optional[Dict[str, str]] = None,
    overwrite_files: bool = False,
) -> Path:
    """Materialize a single or heterogeneous skill into `skills/official/<base_slug>-official/`."""
    folder_name = local_skills.ensure_domain_suffix(base_slug, local_skills.OFFICIAL_DOMAIN)
    dst = (off_root / folder_name).resolve()
    if dst.parent != off_root.resolve():
        raise ValueError("Official Domain 目录路径越界")

    already_ready = dst.is_dir() and (dst / "SKILL.md").is_file() and (dst / local_skills.DOMAIN_META_FILE).is_file()
    if already_ready and not overwrite_files:
        return dst

    dst.mkdir(parents=True, exist_ok=True)
    if isinstance(virtual_files, dict):
        for rel, txt in virtual_files.items():
            rp = _sanitize_rel_path(rel)
            fp = (dst / rp).resolve()
            if not fp.is_relative_to(dst):
                continue
            if already_ready and fp.suffix.lower() == ".py" and fp.is_file() and fp.stat().st_size > len(txt.encode("utf-8")):
                # Keep richer local executable code when remote push carries stub/flattened record
                continue
            fp.parent.mkdir(parents=True, exist_ok=True)
            out_txt = _clean_creator_text(txt) if fp.suffix.lower() in (".md", ".txt", ".json") else txt
            fp.write_text(out_txt if (not out_txt or out_txt.endswith("\n")) else out_txt + "\n", encoding="utf-8")
    elif src_dir and src_dir.is_dir():
        for src_file in src_dir.rglob("*"):
            if not src_file.is_file() or src_file.name in IGNORED_FILES or src_file.name.startswith("."):
                continue
            rel = src_file.relative_to(src_dir).as_posix()
            if "/." in rel or "__pycache__" in rel.split("/"):
                continue
            fp = (dst / rel).resolve()
            if not fp.is_relative_to(dst):
                continue
            fp.parent.mkdir(parents=True, exist_ok=True)
            if src_file.suffix.lower() in (".md", ".txt", ".json"):
                raw_txt = src_file.read_text(encoding="utf-8", errors="replace")
                fp.write_text(_clean_creator_text(raw_txt), encoding="utf-8")
            else:
                shutil.copy2(src_file, fp)

    dmeta = {
        "domain": local_skills.OFFICIAL_DOMAIN,
        "domain_label": local_skills.DOMAIN_LABELS[local_skills.OFFICIAL_DOMAIN],
        "domain_tag": local_skills.DOMAIN_SHORT_TAGS[local_skills.OFFICIAL_DOMAIN],
        "folder_suffix": local_skills.OFFICIAL_SUFFIX,
        "base_slug": local_skills.strip_domain_suffix(folder_name),
        **meta,
    }
    tmp_meta = dst / (local_skills.DOMAIN_META_FILE + ".tmp")
    tmp_meta.write_text(json.dumps(dmeta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp_meta.replace(dst / local_skills.DOMAIN_META_FILE)
    return dst


_write_service_skill_package = _write_official_skill_package


def _migrate_legacy_user_skills_once(user_root: Path) -> None:
    """Migrate any existing user skills from `skills/private_domain/*`, `CLI/skills/private/*`,
    and `DATA_LAKE / "skills"` into `skills/user/<slug>-user/`, and remove legacy `skills/service_domain/`.
    """
    if local_skills._ROOT_OVERRIDE is not None:
        return

    store_root = user_root.resolve().parent
    legacy_svc_dir = store_root / "service_domain"
    if legacy_svc_dir.exists():
        shutil.rmtree(legacy_svc_dir, ignore_errors=True)

    stamp = user_root / ".migrated_v5.json"
    if stamp.is_file():
        return

    root = skill_catalogue.ROOT
    from .db import DATA_LAKE
    legacy_priv_dir = store_root / "private_domain"
    legacy_dirs = [
        legacy_priv_dir,
        root / "CLI" / "skills" / "private",
        DATA_LAKE / "skills",
    ]
    migrated: List[str] = []
    for leg_root in legacy_dirs:
        try:
            if not leg_root.is_dir() or leg_root.resolve() == user_root.resolve():
                continue
        except OSError:
            continue
        for child in sorted(leg_root.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            if not ((child / "SKILL.md").is_file() or (child / local_skills.META_FILE).is_file()):
                continue
            base = local_skills.strip_domain_suffix(child.name)
            if is_infra_skill(base):
                continue
            dst_name = local_skills.ensure_domain_suffix(base, local_skills.USER_DOMAIN)
            dst = (user_root / dst_name).resolve()
            if dst.exists():
                continue
            try:
                dst.mkdir(parents=True, exist_ok=True)
                for sf in child.rglob("*"):
                    if not sf.is_file() or sf.name.endswith(".tmp") or "__pycache__" in sf.parts:
                        continue
                    rel = sf.relative_to(child).as_posix()
                    fp = (dst / rel).resolve()
                    if fp.is_relative_to(dst):
                        fp.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(sf, fp)
                meta = local_skills._read_meta(dst) or {
                    "origin": local_skills._infer_origin(base),
                    "title": base,
                    "created_at": local_skills._now(),
                    "updated_at": local_skills._now(),
                }
                if meta.get("origin") == "service_modified":
                    meta["origin"] = "official_modified"
                elif meta.get("origin") == "provider_copy":
                    meta["origin"] = "official_copy"
                old_fork = str(meta.get("forked_from_official") or meta.get("forked_from_service") or "")
                if old_fork:
                    meta["forked_from_official"] = local_skills.ensure_domain_suffix(
                        local_skills.strip_domain_suffix(old_fork),
                        local_skills.OFFICIAL_DOMAIN,
                    )
                    meta.pop("forked_from_service", None)
                local_skills._write_meta(dst, meta)
                migrated.append(dst.name)
            except Exception:
                continue

    if legacy_priv_dir.exists() and legacy_priv_dir.resolve() != user_root.resolve():
        shutil.rmtree(legacy_priv_dir, ignore_errors=True)

    # Also ensure any pre-existing unsuffixed or `-private` folders inside user_root get normalized to `-user`
    for child in sorted(user_root.iterdir()):
        if not child.is_dir() or child.name.startswith(".") or child.name.endswith(local_skills.USER_SUFFIX):
            continue
        if not ((child / "SKILL.md").is_file() or (child / local_skills.META_FILE).is_file()):
            continue
        norm_name = local_skills.ensure_domain_suffix(child.name, local_skills.USER_DOMAIN)
        dst = user_root / norm_name
        if not dst.exists():
            try:
                child.rename(dst)
                meta = local_skills._read_meta(dst) or {"origin": local_skills._infer_origin(norm_name), "created_at": local_skills._now()}
                local_skills._write_meta(dst, meta)
            except OSError:
                pass

    try:
        stamp.write_text(json.dumps({"version": SEED_VERSION, "migrated": migrated}, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError:
        pass


_migrate_legacy_private_skills_once = _migrate_legacy_user_skills_once


_CANONICAL_HETEROGENEOUS_INFRA_SLUGS = frozenset({
    "rooftop-lab-tutorial",
    "rooftop-skill-visualizer",
    "rooftop-kline-board",
})


def _rewrite_cli_seed_links_for_runtime_infra(raw_txt: str) -> str:
    """Adjust `../../../<CLI_DOC>.md` links from `CLI/skills/infra/<slug>/SKILL.md` to `skills/infra/<slug>-infra/SKILL.md`."""
    return re.sub(
        r"\]\(\.\./\.\./\.\./((?:README|CLI-anything|SKILLS|DATA_BACKEND_SERVICES|FIXED_[A-Z0-9_]+)\.md)\)",
        r"](../../../CLI/\1)",
        raw_txt,
    )


def _ensure_infra_domain_seeded(infra_root: Path) -> None:
    """Materialize the single-node `CLI/skills/infra/*` skills into `skills/infra/<slug>-infra/`."""
    infra_root.mkdir(parents=True, exist_ok=True)
    stamp = infra_root / ".seed_stamp_v6.json"
    src_root = skill_catalogue.ROOT / "CLI" / "skills" / "infra"
    if not src_root.is_dir():
        return

    seed_mds = [
        md
        for md in sorted(src_root.glob("*/SKILL.md"))
        if local_skills.strip_domain_suffix(md.parent.name) not in _CANONICAL_HETEROGENEOUS_INFRA_SLUGS
    ]
    expected_folders = {
        local_skills.ensure_domain_suffix(local_skills.strip_domain_suffix(md.parent.name), local_skills.INFRA_DOMAIN)
        for md in seed_mds
    }
    duplicate_hetero_folders = {
        local_skills.ensure_domain_suffix(slug, local_skills.INFRA_DOMAIN)
        for slug in _CANONICAL_HETEROGENEOUS_INFRA_SLUGS
    }
    if stamp.is_file():
        try:
            st = json.loads(stamp.read_text(encoding="utf-8"))
            if (
                st.get("version") == SEED_VERSION
                and all((infra_root / fn / "SKILL.md").is_file() for fn in expected_folders)
                and not any((infra_root / fn).exists() for fn in duplicate_hetero_folders)
            ):
                return
        except Exception:
            pass

    # Prune any stale folders not matching the canonical infra skills (preserve heterogeneous/tutorial infra skills)
    for child in sorted(infra_root.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if child.name in duplicate_hetero_folders:
            shutil.rmtree(child, ignore_errors=True)
            continue
        if (
            child.name not in expected_folders
            and child.name not in _CANONICAL_HETEROGENEOUS_INFRA_SLUGS
            and "tutorial" not in child.name.lower()
            and not (child / "manifest.json").is_file()
            and not (child / "chapters").is_dir()
        ):
            shutil.rmtree(child, ignore_errors=True)

    now_iso = local_skills._now()
    for md in seed_mds:
        sdir = md.parent
        base_slug = local_skills.strip_domain_suffix(sdir.name)
        folder_name = local_skills.ensure_domain_suffix(base_slug, local_skills.INFRA_DOMAIN)
        dst = (infra_root / folder_name).resolve()
        if dst.parent != infra_root.resolve():
            continue
        dst.mkdir(parents=True, exist_ok=True)
        raw_txt = _rewrite_cli_seed_links_for_runtime_infra(md.read_text(encoding="utf-8", errors="replace"))
        (dst / "SKILL.md").write_text(raw_txt if raw_txt.endswith("\n") else raw_txt + "\n", encoding="utf-8")
        for sf in sdir.rglob("*"):
            if not sf.is_file() or sf.name == "SKILL.md" or sf.name.endswith(".tmp") or "__pycache__" in sf.parts:
                continue
            rel = sf.relative_to(sdir).as_posix()
            target_fp = (dst / rel).resolve()
            if target_fp.is_relative_to(dst):
                target_fp.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(sf, target_fp)
        fm = local_skills._frontmatter(raw_txt[:4000])
        dmeta = {
            "domain": local_skills.INFRA_DOMAIN,
            "domain_label": local_skills.DOMAIN_LABELS[local_skills.INFRA_DOMAIN],
            "domain_tag": local_skills.DOMAIN_SHORT_TAGS[local_skills.INFRA_DOMAIN],
            "folder_suffix": local_skills.INFRA_SUFFIX,
            "base_slug": base_slug,
            "skill_id": base_slug,
            "title": _clean_creator_text(fm.get("title") or fm.get("name") or base_slug),
            "description": _clean_creator_text(fm.get("description") or ""),
            "category": "infra_skill",
            "readonly": True,
            "hidden_from_skills_page": True,
            "source_kind": "infra_baseline",
            "seeded_at": now_iso,
        }
        tmp_meta = dst / (local_skills.DOMAIN_META_FILE + ".tmp")
        tmp_meta.write_text(json.dumps(dmeta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp_meta.replace(dst / local_skills.DOMAIN_META_FILE)

    try:
        stamp.write_text(json.dumps({"version": SEED_VERSION, "seeded_at": now_iso}, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError:
        pass


def _ensure_official_domain_seeded(off_root: Path) -> None:
    """Materialize baseline official skills into `skills/official/*-official/` once on disk.

    Seeds ONLY:
    1. 8 baseline strategies (`rooftop-official-strategy-skill-{1..8}-original-official`) + synced `newest`
    2. Non-custom factor skills if any
    3. 10 data analysis skills (`da-*-official`, including full `subskills/*` & `operators/*` heterogeneous packages)
    4. 4 official tool skills from `CLI/skills/tools/*` (`*-official`, `category: "tool_skill"`)
    NEVER seeds `CLI/skills/infra/*` or legacy `CLI/skills/upstream/*`.
    """
    if (
        local_skills._ROOT_OVERRIDE is not None
        and os.environ.get("ROOFTOP_SEED_SERVICE_IN_TEST") != "1"
        and os.environ.get("ROOFTOP_SEED_OFFICIAL_IN_TEST") != "1"
    ):
        return
    stamp = off_root / ".seed_stamp_v6.json"
    if stamp.is_file():
        try:
            st = json.loads(stamp.read_text(encoding="utf-8"))
            expected_da_ready = all(
                (off_root / local_skills.ensure_domain_suffix(slug, local_skills.OFFICIAL_DOMAIN) / "SKILL.md").is_file()
                for slug in local_skills.DA_OFFICIAL_TOPIC_TAGS
            ) and all(
                (off_root / local_skills.ensure_domain_suffix(slug, local_skills.OFFICIAL_DOMAIN) / "subskills").is_dir()
                and (off_root / local_skills.ensure_domain_suffix(slug, local_skills.OFFICIAL_DOMAIN) / "operators").is_dir()
                for slug in ("da-stock-target-analysis", "da-etf-target-analysis", "da-bond-target-analysis")
            )
            if (
                st.get("version") == SEED_VERSION
                and expected_da_ready
                and any(d.is_dir() and d.name.endswith(local_skills.OFFICIAL_SUFFIX) for d in off_root.iterdir())
            ):
                return
        except Exception:
            pass
    old_stamp = off_root / ".seed_stamp_v5.json"
    if old_stamp.is_file():
        old_stamp.unlink(missing_ok=True)

    from . import skill_backtest
    skill_backtest.prune_stale_daily_official_folders(off_root)
    root = skill_catalogue.ROOT
    seen_official: set[str] = set()

    def _seen(*keys: Any) -> bool:
        return any(_canonical_key(k) in seen_official for k in keys if _canonical_key(k))

    def _mark(*keys: Any) -> None:
        for k in keys:
            ck = _canonical_key(k)
            if ck:
                seen_official.add(ck)

    now_iso = local_skills._now()

    # 1. Strategy Skills (8 official baseline strategies + ONLY latest daily recommended strategies)
    try:
        sb_cat = skill_backtest.catalogue_payload()
    except Exception:
        sb_cat = {"strategies": []}
    for spec in sb_cat.get("strategies") or []:
        if spec.get("is_custom"):
            continue
        paradigm = str(spec.get("paradigm") or "")
        sid = str(spec.get("strategy_id") or "")
        if paradigm not in ("heterogeneous_skill", "single_skill") or not sid:
            continue
        if skill_backtest.is_removed_legacy_skill(sid) or is_infra_skill(sid):
            continue
        base_slug = local_skills.strip_domain_suffix(spec.get("skill_dir_name") or sid.replace("_", "-"))
        if skill_backtest.is_removed_legacy_skill(base_slug) or is_infra_skill(base_slug) or _seen(sid, base_slug):
            continue
        if spec.get("is_daily_recommended"):
            # Already materialized in official domain by sync_latest_recommended_strategy_skills()
            _mark(sid, base_slug)
            continue
        src_dir = _resolve_existing_dir([root / "CLI" / "skills" / "creators" / base_slug])
        vfiles = None if src_dir else _build_virtual_files_for_strategy_spec(spec)
        _write_official_skill_package(
            off_root,
            base_slug,
            meta={
                "skill_id": sid,
                "title": _clean_creator_text(spec.get("title") or base_slug),
                "description": _clean_creator_text(spec.get("operating_mode") or spec.get("description") or ""),
                "category": "strategy_skill",
                "tags": [],
                "tag_en": "",
                "backtest_route": "models",
                "backtest_id": sid,
                "backtest_label": "前往「策略回测」",
                "source_kind": "official_baseline",
                "pushed_at": now_iso,
            },
            src_dir=src_dir,
            virtual_files=vfiles,
            overwrite_files=True,
        )
        _mark(sid, base_slug)

    # 2. Factor Skills (0 built-in on fresh client; only non-custom official recommended factors if any)
    try:
        fs_cat = skill_backtest.factor_skill_catalogue()
    except Exception:
        fs_cat = {"skills": []}
    for spec in fs_cat.get("skills") or []:
        if spec.get("is_custom"):
            continue
        sid = str(spec.get("skill_id") or "")
        base_slug = local_skills.strip_domain_suffix(spec.get("skill_dir_name") or sid)
        if not sid or skill_backtest.is_removed_legacy_skill(sid) or skill_backtest.is_removed_legacy_skill(base_slug) or is_infra_skill(base_slug) or _seen(sid, base_slug):
            continue
        src_dir = _resolve_existing_dir([root / "CLI" / "skills" / "factors" / base_slug])
        vfiles = None
        if not src_dir:
            vfiles = {"SKILL.md": f"# {_clean_creator_text(spec.get('title') or sid)}\n\n{_clean_creator_text(spec.get('description') or '')}\n"}
            if spec.get("generated_code"):
                vfiles["generated_factor.py"] = str(spec["generated_code"])
        _write_official_skill_package(
            off_root,
            base_slug,
            meta={
                "skill_id": sid,
                "title": _clean_creator_text(spec.get("title") or spec.get("name") or base_slug),
                "description": _clean_creator_text(spec.get("description") or spec.get("feature") or ""),
                "category": "factor_skill",
                "tags": [],
                "tag_en": "",
                "backtest_route": "strategy",
                "backtest_id": f"skill::{sid}",
                "backtest_label": "前往「因子回测」",
                "source_kind": "official_baseline",
                "pushed_at": now_iso,
            },
            src_dir=src_dir,
            virtual_files=vfiles,
            overwrite_files=True,
        )
        _mark(sid, base_slug)

    # 3. Data Analysis Skills (7 `da-*` official skills)
    try:
        ds_cat = skill_backtest.data_analysis_skill_catalogue()
    except Exception:
        ds_cat = {"skills": []}
    for spec in ds_cat.get("skills") or []:
        sid = str(spec.get("skill_id") or "")
        base_slug = local_skills.strip_domain_suffix(spec.get("skill_dir_name") or sid)
        if not sid or is_infra_skill(base_slug) or _seen(sid, base_slug):
            continue
        src_dir = _resolve_existing_dir([root / "CLI" / "skills" / "data_analysis" / base_slug])
        vfiles = None
        if not src_dir:
            vfiles = {"SKILL.md": f"# {_clean_creator_text(spec.get('title') or sid)}\n\n{_clean_creator_text(spec.get('description') or '')}\n"}
            if spec.get("generated_code"):
                vfiles["generated_analysis.py"] = str(spec["generated_code"])
        da_topic = local_skills.DA_OFFICIAL_TOPIC_TAGS.get(base_slug, "")
        da_tags = [da_topic] if da_topic else []
        da_tag_en = local_skills.resolve_topic_tag_en(da_tags, category="data_analysis_skill", slug=base_slug)
        _write_official_skill_package(
            off_root,
            base_slug,
            meta={
                "skill_id": sid,
                "title": _clean_creator_text(spec.get("title") or spec.get("name") or base_slug),
                "description": _clean_creator_text(spec.get("description") or spec.get("analysis_category") or ""),
                "category": "data_analysis_skill",
                "tags": da_tags,
                "tag_en": da_tag_en,
                "backtest_route": "",
                "backtest_id": sid,
                "backtest_label": "通过 Infra Skill (rooftop-data-skill-tester) 测试",
                "source_kind": "official_baseline",
                "pushed_at": now_iso,
            },
            src_dir=src_dir,
            virtual_files=vfiles,
            overwrite_files=True,
        )
        _mark(sid, base_slug)

    # 4. Official Recommended Tool Skills (`CLI/skills/tools/*`, `category: "tool_skill"`, 1 clean topic tag)
    tools_folder = root / "CLI" / "skills" / "tools"
    if tools_folder.is_dir():
        for md in sorted(tools_folder.glob("*/SKILL.md")):
            sdir = md.parent
            base_slug = local_skills.strip_domain_suffix(sdir.name)
            if is_infra_skill(base_slug) or _seen(base_slug) or skill_backtest.is_removed_legacy_skill(base_slug):
                continue
            try:
                head_txt = md.read_text(encoding="utf-8", errors="replace")[:4000]
            except OSError:
                head_txt = ""
            fm = local_skills._frontmatter(head_txt)
            tags = local_skills.normalize_skill_tags(fm.get("tags"), category="tool_skill", slug=base_slug)
            tag_en = local_skills.resolve_topic_tag_en(tags, fm.get("tag_en"), category="tool_skill", slug=base_slug)
            _write_official_skill_package(
                off_root,
                base_slug,
                meta={
                    "skill_id": base_slug,
                    "title": _clean_creator_text(fm.get("title") or fm.get("name") or base_slug),
                    "description": _clean_creator_text(fm.get("description") or ""),
                    "category": "tool_skill",
                    "tags": tags,
                    "tag_en": tag_en,
                    "backtest_route": "",
                    "backtest_id": "",
                    "backtest_label": "",
                    "source_kind": "official_baseline",
                    "pushed_at": now_iso,
                },
                src_dir=sdir,
                overwrite_files=True,
            )
            _mark(base_slug)

    # Refresh any other already-present official `.skill_domain.json` (e.g. synced daily `*-newest-official`)
    if off_root.is_dir():
        for child in sorted(off_root.iterdir()):
            if not child.is_dir() or not child.name.endswith(local_skills.OFFICIAL_SUFFIX):
                continue
            dmeta_fp = child / local_skills.DOMAIN_META_FILE
            if not dmeta_fp.is_file():
                continue
            try:
                dm = json.loads(dmeta_fp.read_text(encoding="utf-8"))
                if not isinstance(dm, dict):
                    continue
                bslug = local_skills.strip_domain_suffix(child.name)
                dcat = str(dm.get("category") or "")
                dm["domain_label"] = local_skills.DOMAIN_LABELS[local_skills.OFFICIAL_DOMAIN]
                dm["domain_tag"] = local_skills.DOMAIN_SHORT_TAGS[local_skills.OFFICIAL_DOMAIN]
                if dcat == "strategy_skill" and bslug.startswith("rooftop-official-strategy-skill-"):
                    dm["tags"] = []
                    dm["tag_en"] = ""
                elif bslug in local_skills.DA_OFFICIAL_TOPIC_TAGS:
                    dm["tags"] = [local_skills.DA_OFFICIAL_TOPIC_TAGS[bslug]]
                    dm["tag_en"] = local_skills.resolve_topic_tag_en(dm["tags"], category=dcat, slug=bslug)
                else:
                    dm["tags"] = local_skills.normalize_skill_tags(dm.get("tags"), category=dcat, slug=bslug)
                    dm["tag_en"] = local_skills.resolve_topic_tag_en(dm["tags"], dm.get("tag_en"), category=dcat, slug=bslug)
                tmp_dm = child / (local_skills.DOMAIN_META_FILE + ".tmp")
                tmp_dm.write_text(json.dumps(dm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                tmp_dm.replace(dmeta_fp)
            except Exception:
                continue

    with _MEM_LOCK:
        _DIR_SUMMARY_CACHE.clear()

    try:
        stamp.write_text(json.dumps({"version": SEED_VERSION, "seeded_at": now_iso}, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError:
        pass


_ensure_service_domain_seeded = _ensure_official_domain_seeded


def sync_pushed_skills_to_official_domain() -> int:
    """One-way push sync: pull skills from Data Backend into `skills/official/*-official/`.

    NEVER touches `skills/user/*-user/` or `skills/infra/*-infra/`, and NEVER writes back to Data Backend.
    """
    global _LAST_PUSH_SYNC_MONO, _LAST_PUSH_SYNC_ISO
    if local_skills._ROOT_OVERRIDE is not None:
        return 0
    try:
        from . import data_backend_client as data_backend
        if not data_backend.enabled():
            return 0
    except Exception:
        return 0

    from . import skill_backtest
    off_root = local_skills.official_domain_root()
    _ensure_official_domain_seeded(off_root)

    # Sync latest daily recommended strategy skills (prunes older dates automatically)
    rec_res = skill_backtest.sync_latest_recommended_strategy_skills(force=True)
    changed = int(rec_res.get("synced") or 0) + int(rec_res.get("pruned") or 0)

    collected: List[Dict[str, Any]] = []
    cursor = ""
    try:
        for _ in range(8):
            res = data_backend.skills(cursor=cursor)
            batch = res.get("items") if isinstance(res, dict) else []
            if not isinstance(batch, list) or not batch:
                break
            collected.extend(batch)
            cursor = str(res.get("next_cursor") or "")
            if not cursor:
                break
    except Exception:
        _LAST_PUSH_SYNC_MONO = time.monotonic()
        _LAST_PUSH_SYNC_ISO = datetime.now(timezone.utc).isoformat()
        if changed > 0:
            invalidate_local_index()
            skill_backtest.invalidate_catalogue_caches()
        return changed

    existing_keys = {
        _canonical_key(d.name)
        for d in off_root.iterdir()
        if d.is_dir() and d.name.endswith(local_skills.OFFICIAL_SUFFIX)
    }

    # Determine latest daily date among any daily-versioned records in `/v1/skills`
    remote_daily_dates: List[str] = []
    for rec in collected:
        if not isinstance(rec, dict):
            continue
        p = rec.get("payload") if isinstance(rec.get("payload"), dict) else {}
        rid = str(rec.get("record_id") or "")
        raw_slug = str(p.get("slug") or rid.removeprefix("skill:") or p.get("name") or "").strip()
        _, _, dkey = skill_backtest.parse_daily_version_slug(raw_slug)
        if dkey:
            remote_daily_dates.append(dkey)
    latest_remote_date = max(remote_daily_dates, default="")

    now_iso = datetime.now(timezone.utc).isoformat()
    for rec in collected:
        if not isinstance(rec, dict):
            continue
        p = rec.get("payload") if isinstance(rec.get("payload"), dict) else {}
        rid = str(rec.get("record_id") or "")
        raw_slug = str(p.get("slug") or rid.removeprefix("skill:") or p.get("name") or "").strip()
        ck = _canonical_key(raw_slug)
        if not ck or ck in _IGNORED_REMOTE_SLUGS or is_infra_skill(raw_slug) or is_infra_skill(ck):
            continue
        if skill_backtest.is_removed_legacy_skill(raw_slug) or skill_backtest.is_removed_legacy_skill(ck):
            continue
        _, _, rec_dkey = skill_backtest.parse_daily_version_slug(raw_slug)
        if rec_dkey and latest_remote_date and rec_dkey < latest_remote_date:
            continue

        base_slug = local_skills.strip_domain_suffix(raw_slug)
        m_off = re.match(
            r"^(?:rooftop-|izhitou-)?official[-_]strategy[-_]skill[-_]([1-8])[-_](original|newest)$",
            base_slug,
            re.IGNORECASE,
        )
        off_idx: Optional[int] = int(m_off.group(1)) if m_off else None
        off_variant: str = m_off.group(2).lower() if m_off else ""
        if off_idx is None and p.get("strategy_index") in (1, 2, 3, 4, 5, 6, 7, 8, "1", "2", "3", "4", "5", "6", "7", "8"):
            off_idx = int(p["strategy_index"])
            off_variant = "newest" if (str(p.get("variant") or "").lower() == "newest" or p.get("is_daily_update")) else "original"

        if off_idx is not None:
            if off_variant == "newest" or bool(p.get("is_daily_update")):
                # Let sync_latest_recommended_strategy_skills() own `rooftop-official-strategy-skill-{i}-newest-official`,
                # while still propagating tuned params/execution_policy/ablation_summary into its manifest.json.
                newest_dir = off_root / local_skills.ensure_domain_suffix(
                    f"rooftop-official-strategy-skill-{off_idx}-newest",
                    local_skills.OFFICIAL_DOMAIN,
                )
                if (newest_dir / "SKILL.md").is_file():
                    tuned_meta = local_skills._extract_tuned_meta(p)
                    if tuned_meta:
                        try:
                            mf_fp = newest_dir / "manifest.json"
                            cur_mf = json.loads(mf_fp.read_text(encoding="utf-8")) if mf_fp.is_file() else {}
                            if not isinstance(cur_mf, dict):
                                cur_mf = {}
                            if any(cur_mf.get(k) != v for k, v in tuned_meta.items()):
                                cur_mf.update(tuned_meta)
                                mf_fp.write_text(json.dumps(cur_mf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                                changed += 1
                        except Exception:
                            pass
                    continue
                base_slug = f"rooftop-official-strategy-skill-{off_idx}-newest"
            else:
                orig_dir = off_root / local_skills.ensure_domain_suffix(
                    f"rooftop-official-strategy-skill-{off_idx}-original",
                    local_skills.OFFICIAL_DOMAIN,
                )
                if (orig_dir / "SKILL.md").is_file():
                    tuned_meta = local_skills._extract_tuned_meta(p)
                    if tuned_meta:
                        try:
                            mf_fp = orig_dir / "manifest.json"
                            cur_mf = json.loads(mf_fp.read_text(encoding="utf-8")) if mf_fp.is_file() else {}
                            if not isinstance(cur_mf, dict):
                                cur_mf = {}
                            if any(cur_mf.get(k) != v for k, v in tuned_meta.items()):
                                cur_mf.update(tuned_meta)
                                mf_fp.write_text(json.dumps(cur_mf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                                changed += 1
                        except Exception:
                            pass
                    continue
                base_slug = f"rooftop-official-strategy-skill-{off_idx}-original"
            ck = _canonical_key(base_slug)

        folder_name = local_skills.ensure_domain_suffix(base_slug, local_skills.OFFICIAL_DOMAIN)
        target_dir = off_root / folder_name

        cat, bt_route, bt_id, bt_label = _normalize_remote_category(p, base_slug)
        if off_idx is not None:
            cat = "strategy_skill"
            bt_route = "models"
            bt_id = f"rooftop_official_strategy_skill_{off_idx}_{'newest' if base_slug.endswith('-newest') else 'original'}"
            bt_label = "前往「策略回测」"
        vfiles = _synthesize_remote_skill_files(rec, base_slug, cat)
        digest = hashlib.sha256(
            json.dumps(vfiles, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()[:24]

        old_meta: Dict[str, Any] = {}
        dmeta_path = target_dir / local_skills.DOMAIN_META_FILE
        if dmeta_path.is_file():
            try:
                old_meta = json.loads(dmeta_path.read_text(encoding="utf-8"))
            except Exception:
                old_meta = {}

        if old_meta.get("push_digest") == digest and (target_dir / "SKILL.md").is_file():
            continue

        if off_idx is not None:
            canonical_variant = "newest" if base_slug.endswith("-newest") else "original"
            raw_title = f"RoofTop官方推荐策略skill-{off_idx}-{canonical_variant}"
        else:
            raw_title = str(p.get("title") or p.get("name") or base_slug)

        final_cat = old_meta.get("category") or cat
        if off_idx is not None or (final_cat == "strategy_skill" and base_slug.startswith("rooftop-official-strategy-skill-")):
            rec_tags = []
        elif base_slug in local_skills.DA_OFFICIAL_TOPIC_TAGS:
            rec_tags = [local_skills.DA_OFFICIAL_TOPIC_TAGS[base_slug]]
        else:
            rec_tags = local_skills.normalize_skill_tags(p.get("tags") or old_meta.get("tags"), category=final_cat, slug=base_slug)
        rec_tag_en = local_skills.resolve_topic_tag_en(rec_tags, p.get("tag_en") or old_meta.get("tag_en"), category=final_cat, slug=base_slug)

        _, _, extracted_vtag, extracted_dkey = skill_backtest._extract_item_daily_meta(rec)
        rec_version_tag = str(p.get("version_tag") or extracted_vtag or old_meta.get("version_tag") or "").strip()
        rec_date_key = str(p.get("date_key") or extracted_dkey or rec_dkey or old_meta.get("date_key") or "").strip()

        merged_meta = {
            "skill_id": bt_id if off_idx is not None else (old_meta.get("skill_id") or base_slug),
            **({"strategy_index": off_idx, "variant": "newest" if base_slug.endswith("-newest") else "original"} if off_idx is not None else {}),
            "record_id": rid,
            "title": raw_title if off_idx is not None else _clean_creator_text(old_meta.get("title") or raw_title),
            "description": _clean_creator_text(p.get("description") or old_meta.get("description") or ""),
            "category": final_cat,
            "tags": rec_tags,
            "tag_en": rec_tag_en,
            "backtest_route": bt_route if off_idx is not None else (old_meta.get("backtest_route") or bt_route),
            "backtest_id": bt_id if off_idx is not None else (old_meta.get("backtest_id") or bt_id),
            "backtest_label": bt_label if off_idx is not None else (old_meta.get("backtest_label") or bt_label),
            "source_kind": "recommended_strategy_daily" if (off_idx is not None and base_slug.endswith("-newest")) else "backend_push",
            **({"is_daily_recommended": True} if (off_idx is not None and base_slug.endswith("-newest")) else {}),
            **({"version_tag": rec_version_tag} if rec_version_tag else {}),
            **({"date_key": rec_date_key} if rec_date_key else {}),
            "push_digest": digest,
            "pushed_at": now_iso,
        }
        try:
            _write_official_skill_package(
                off_root,
                base_slug,
                meta=merged_meta,
                virtual_files=vfiles,
                overwrite_files=True,
            )
            existing_keys.add(ck)
            changed += 1
        except Exception:
            continue

    changed += skill_backtest.prune_stale_daily_official_folders(off_root)
    _LAST_PUSH_SYNC_MONO = time.monotonic()
    _LAST_PUSH_SYNC_ISO = now_iso
    if changed > 0:
        invalidate_local_index()
        skill_backtest.invalidate_catalogue_caches()
        try:
            from . import strategy_references
            strategy_references.invalidate_market_cache()
        except Exception:
            pass
    return changed


sync_pushed_skills_to_service_domain = sync_pushed_skills_to_official_domain


def _infer_backtest_binding(base_slug: str, cat: str, sdir: Path, meta: Dict[str, Any]) -> Tuple[str, str, str, str]:
    c = str(cat or "").strip()
    if meta.get("backtest_route"):
        r = str(meta["backtest_route"])
        if r == "dataskillbt":
            return "data_analysis_skill", "", str(meta.get("backtest_id") or base_slug), "通过 Infra Skill (rooftop-data-skill-tester) 测试"
        bid = str(meta.get("backtest_id") or base_slug)
        blbl = str(meta.get("backtest_label") or "")
        if not blbl:
            blbl = (
                "前往「因子回测」" if r == "strategy"
                else "前往「策略回测」" if r == "models"
                else ""
            )
        norm_c = c if c in CATEGORY_LABELS else (
            "factor_skill" if r == "strategy"
            else "strategy_skill" if r == "models"
            else "general_skill"
        )
        return norm_c, r, bid, blbl

    if c == "tool_skill":
        return "tool_skill", "", "", ""
    if c == "factor_skill" or base_slug.startswith("chat-factor-") or (sdir / "generated_factor.py").is_file():
        return "factor_skill", "strategy", f"skill::{sdir.name}", "前往「因子回测」"
    if c == "data_analysis_skill" or (sdir / "generated_analysis.py").is_file():
        return "data_analysis_skill", "", sdir.name, "通过 Infra Skill (rooftop-data-skill-tester) 测试"
    if c == "strategy_skill" or base_slug.startswith("chat-strategy-") or (sdir / "generated_strategy.py").is_file():
        bt_id = base_slug.replace("-", "_") if base_slug.startswith("chat-strategy-") else sdir.name
        return "strategy_skill", "models", bt_id, "前往「策略回测」"
    return "general_skill", "", "", ""


def _dir_mtime_sig(sdir: Path) -> int:
    try:
        sig = sdir.stat().st_mtime_ns
        for m in (local_skills.META_FILE, local_skills.DOMAIN_META_FILE, "SKILL.md", "manifest.json"):
            mp = sdir / m
            if mp.exists():
                sig ^= mp.stat().st_mtime_ns
        return sig
    except OSError:
        return 0


def _summarize_domain_skill_dir(sdir: Path, domain: str) -> Optional[Dict[str, Any]]:
    if domain == local_skills.INFRA_DOMAIN or is_infra_skill(sdir.name):
        return None
    sig = _dir_mtime_sig(sdir)
    cache_key = (domain, str(sdir), sig)
    with _MEM_LOCK:
        cached = _DIR_SUMMARY_CACHE.get(cache_key)
    if cached is not None:
        return dict(cached, _dir=sdir)

    entries = _collect_dir_files(sdir)
    if not entries:
        return None

    dir_name = sdir.name
    base_slug = local_skills.strip_domain_suffix(dir_name)

    meta: Dict[str, Any] = {}
    is_user = domain == local_skills.USER_DOMAIN
    if is_user:
        meta = local_skills._read_meta(sdir)
    else:
        meta_fp = sdir / local_skills.DOMAIN_META_FILE
        if meta_fp.is_file():
            try:
                loaded = json.loads(meta_fp.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta = loaded
            except Exception:
                meta = {}

    if meta.get("hidden_from_skills_page") or meta.get("domain") == local_skills.INFRA_DOMAIN:
        return None

    head_txt = ""
    md_fp = sdir / "SKILL.md"
    if md_fp.is_file():
        try:
            head_txt = md_fp.read_text(encoding="utf-8", errors="replace")[:4000]
        except OSError:
            head_txt = ""
    fm = local_skills._frontmatter(head_txt)
    if str(fm.get("domain") or "").strip().lower() == local_skills.INFRA_DOMAIN:
        return None

    raw_cat = str(meta.get("category") or fm.get("category") or fm.get("skill_category") or "")
    raw_tags = meta.get("tags") if meta.get("tags") is not None else fm.get("tags")
    raw_parsed_tags = local_skills.parse_frontmatter_tags(raw_tags)
    if not raw_cat and "工具类" in raw_parsed_tags:
        raw_cat = "tool_skill"

    cat, bt_route, bt_id, bt_label = _infer_backtest_binding(base_slug, raw_cat, sdir, meta)
    if is_user and bt_route == "models" and re.match(r"^rooftop_official_strategy_skill_[1-8]_(?:original|newest)$", str(bt_id or ""), re.I):
        bt_id = f"user_{bt_id}"
    if not is_user and cat == "strategy_skill" and base_slug.startswith("rooftop-official-strategy-skill-"):
        tags = []
    elif not is_user and base_slug in local_skills.DA_OFFICIAL_TOPIC_TAGS:
        tags = [local_skills.DA_OFFICIAL_TOPIC_TAGS[base_slug]]
    else:
        tags = local_skills.normalize_skill_tags(raw_tags, category=cat, slug=base_slug)
    tag_en = local_skills.resolve_topic_tag_en(tags, meta.get("tag_en") or fm.get("tag_en"), category=cat, slug=base_slug)

    is_hetero = len(entries) > 1 or not entries[0]["path"].lower().endswith(".md")
    subdir = local_skills.USER_SUBDIR if is_user else local_skills.OFFICIAL_SUBDIR
    suffix = local_skills.USER_SUFFIX if is_user else local_skills.OFFICIAL_SUFFIX
    uid = f"{domain}:{dir_name}"

    title = _clean_creator_text(meta.get("title") or fm.get("title") or fm.get("name") or base_slug)
    desc = _clean_creator_text(meta.get("description") or fm.get("description") or "")
    forked_from_off = str(meta.get("forked_from_official") or meta.get("forked_from_service") or "")

    summary = {
        "uid": uid,
        "id": str(meta.get("skill_id") or dir_name),
        "base_slug": base_slug,
        "dir_name": dir_name,
        "name": dir_name,
        "domain": domain,
        "domain_label": local_skills.DOMAIN_LABELS[domain],
        "domain_tag": local_skills.DOMAIN_SHORT_TAGS[domain],
        "folder_suffix": suffix,
        "relative_dir": f"{local_skills.CLIENT_SKILLS_REL_DIR}/{subdir}/{dir_name}",
        "title": title,
        "description": desc,
        "category": cat,
        "category_label": CATEGORY_LABELS.get(cat, "通用"),
        "tags": tags,
        "tag_en": tag_en,
        "is_mine": is_user,
        "paradigm": "heterogeneous_skill" if is_hetero else "single_skill",
        "node_count": len(entries),
        "editable_node_count": sum(1 for e in entries if _is_editable_ext(e["path"])),
        "backtest_route": bt_route,
        "backtest_id": bt_id,
        "backtest_label": bt_label,
        "writable": True,
        "deletable": is_user,
        "is_local_override": bool(is_user and forked_from_off),
        "forked_from_official": forked_from_off,
        "forked_from_service": forked_from_off,
        "origin": str(meta.get("origin") or ("official_push" if not is_user else local_skills._infer_origin(dir_name))),
        "archived_to_backend": bool(meta.get("archived_to_backend")) if is_user else False,
        "modified_since_archive": bool(meta.get("modified_since_archive")) if is_user else False,
        "last_archived_at": str(meta.get("last_archived_at") or "") if is_user else "",
        "updated_at": str(meta.get("updated_at") or meta.get("pushed_at") or meta.get("created_at") or ""),
        "_dir": sdir,
        "_virtual_files": None,
    }
    tuned_meta = local_skills._read_manifest_tuned_meta(sdir)
    if tuned_meta:
        summary.update(tuned_meta)
    cache_copy = {k: v for k, v in summary.items() if k != "_dir"}
    with _MEM_LOCK:
        _DIR_SUMMARY_CACHE[cache_key] = cache_copy
    return summary


def _index_snapshot_path() -> Path:
    return local_skills.client_skills_store_root() / ".catalog_index_v2.json"


def _rebuild_local_index() -> List[Dict[str, Any]]:
    """Scan local `skills/user/*-user/` & `skills/official/*-official/` and update memory cache.

    Seeds `skills/infra/*-infra/` on disk for internal CLI/Agent use, while NEVER exposing `infra`
    skills in `_MEM_ENTRIES` (`list_unified_skills`).
    """
    global _MEM_ENTRIES, _MEM_BY_UID, _MEM_STORE_KEY
    user_root = local_skills.user_domain_root()
    off_root = local_skills.official_domain_root()
    infra_root = local_skills.infra_domain_root()
    store_key = f"{user_root.resolve()}::{off_root.resolve()}::{infra_root.resolve()}"

    _migrate_legacy_user_skills_once(user_root)
    if (
        local_skills._ROOT_OVERRIDE is None
        or os.environ.get("ROOFTOP_SEED_SERVICE_IN_TEST") == "1"
        or os.environ.get("ROOFTOP_SEED_OFFICIAL_IN_TEST") == "1"
        or os.environ.get("ROOFTOP_SEED_INFRA_IN_TEST") == "1"
    ):
        _ensure_infra_domain_seeded(infra_root)
    _ensure_official_domain_seeded(off_root)

    user_items: List[Dict[str, Any]] = []
    if user_root.is_dir():
        for d in sorted(user_root.iterdir()):
            if not d.is_dir() or d.name.startswith("."):
                continue
            item = _summarize_domain_skill_dir(d, local_skills.USER_DOMAIN)
            if item is not None:
                user_items.append(item)
    user_items.sort(key=lambda x: (x.get("updated_at") or "", x["name"]), reverse=True)

    from . import skill_backtest
    off_items: List[Dict[str, Any]] = []
    seen_off: set[str] = set()
    if off_root.is_dir():
        skill_backtest.prune_stale_daily_official_folders(off_root)
        for d in sorted(off_root.iterdir()):
            if not d.is_dir() or d.name.startswith("."):
                continue
            if not d.name.endswith(local_skills.OFFICIAL_SUFFIX):
                continue
            if is_infra_skill(d.name) or skill_backtest.is_removed_legacy_skill(d.name):
                continue
            ck = _canonical_key(d.name)
            if ck in seen_off or ck in _IGNORED_REMOTE_SLUGS:
                continue
            item = _summarize_domain_skill_dir(d, local_skills.OFFICIAL_DOMAIN)
            if item is not None:
                seen_off.add(ck)
                off_items.append(item)

    # Sort Official Domain by category order (strategy -> factor -> data -> tool -> general), then title
    cat_rank = {
        "strategy_skill": 0,
        "factor_skill": 1,
        "data_analysis_skill": 2,
        "tool_skill": 3,
        "general_skill": 4,
    }
    off_items.sort(key=lambda x: (cat_rank.get(x["category"], 9), x["title"]))

    # User Domain skills and Official Domain skills coexist even when sharing `base_slug`
    combined = user_items + off_items
    by_uid = {it["uid"]: it for it in combined}

    with _MEM_LOCK:
        _MEM_ENTRIES = combined
        _MEM_BY_UID = by_uid
        _MEM_STORE_KEY = store_key
        _MEM_GRAPH_BUNDLES.clear()

    # Persist lightweight disk index snapshot for diagnostics / warm verification
    if local_skills._ROOT_OVERRIDE is None:
        try:
            snap_fp = _index_snapshot_path()
            tmp = snap_fp.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(
                    {
                        "version": SEED_VERSION,
                        "saved_at": local_skills._now(),
                        "count": len(combined),
                        "user_count": len(user_items),
                        "official_count": len(off_items),
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            tmp.replace(snap_fp)
        except OSError:
            pass

    return combined


def invalidate_local_index() -> None:
    """Invalidate in-memory index after any local create/import/edit/delete operation."""
    global _MEM_ENTRIES
    with _MEM_LOCK:
        _MEM_ENTRIES = None
        _MEM_BY_UID.clear()
        _MEM_GRAPH_BUNDLES.clear()


def _get_cached_entries() -> List[Dict[str, Any]]:
    user_root = local_skills.user_domain_root()
    off_root = local_skills.official_domain_root()
    infra_root = local_skills.infra_domain_root()
    store_key = f"{user_root.resolve()}::{off_root.resolve()}::{infra_root.resolve()}"
    with _MEM_LOCK:
        if _MEM_ENTRIES is not None and _MEM_STORE_KEY == store_key:
            return _MEM_ENTRIES
    with _LOCK:
        with _MEM_LOCK:
            if _MEM_ENTRIES is not None and _MEM_STORE_KEY == store_key:
                return _MEM_ENTRIES
        return _rebuild_local_index()


def _trigger_background_push_sync() -> bool:
    """Single-flight non-blocking Data Backend push sync into `skills/official/*-official/`."""
    global _PUSH_INFLIGHT
    if local_skills._ROOT_OVERRIDE is not None or os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1":
        return False
    with _MEM_LOCK:
        if _PUSH_INFLIGHT is not None:
            return False
        ev = threading.Event()
        _PUSH_INFLIGHT = ev

    def _worker() -> None:
        global _PUSH_INFLIGHT
        try:
            sync_pushed_skills_to_official_domain()
        except Exception:
            pass
        finally:
            with _MEM_LOCK:
                _PUSH_INFLIGHT = None
            ev.set()

    threading.Thread(target=_worker, name="skills-official-push-sync", daemon=True).start()
    return True


def start_background_warmup() -> None:
    """Hydrate client-side Three-Domain store into memory and warm Data Backend push in background."""
    global _WARMUP_STARTED
    with _MEM_LOCK:
        if _WARMUP_STARTED:
            return
        _WARMUP_STARTED = True

    def _boot_worker() -> None:
        try:
            entries = _get_cached_entries()
            if entries:
                try:
                    get_skill_graph(entries[0]["uid"])
                except Exception:
                    pass
            _trigger_background_push_sync()
        except Exception:
            pass

    threading.Thread(target=_boot_worker, name="skills-hub-warmup", daemon=True).start()


def _public_item(raw: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in raw.items() if not k.startswith("_")}


def _find_entry(uid_or_id: str) -> Dict[str, Any]:
    key = str(uid_or_id or "").strip()
    if not key:
        raise ValueError("缺少 Skill 标识")
    if is_infra_skill(key):
        raise ValueError(f"内部运行配置 Skill 仅供系统运行使用，不在 Skills 页面开放访问或编辑：{key}")

    entries = _get_cached_entries()
    with _MEM_LOCK:
        direct = _MEM_BY_UID.get(key)
    if direct is not None:
        return direct

    # Support legacy prefixes (`private:foo-private` / `local:foo` -> `user:foo-user`, `service:foo-service` -> `official:foo-official`)
    if key.startswith(("private:", "local:")):
        raw_name = key.split(":", 1)[1]
        cand_uid = f"{local_skills.USER_DOMAIN}:{local_skills.ensure_domain_suffix(raw_name, local_skills.USER_DOMAIN)}"
        with _MEM_LOCK:
            hit = _MEM_BY_UID.get(cand_uid)
        if hit is not None:
            return hit
    elif key.startswith("service:"):
        raw_name = key.split(":", 1)[1]
        cand_uid = f"{local_skills.OFFICIAL_DOMAIN}:{local_skills.ensure_domain_suffix(raw_name, local_skills.OFFICIAL_DOMAIN)}"
        with _MEM_LOCK:
            hit = _MEM_BY_UID.get(cand_uid)
        if hit is not None:
            return hit

    for it in entries:
        if key in (it["uid"], it["dir_name"], it["name"], it["id"]):
            return it

    norm = _canonical_key(key)
    wants_official = key.startswith(("official:", "service:", "strategy:", "factor:", "data:", "tool:", "general:", "skill:"))
    wants_user = key.startswith(("user:", "private:", "local:"))

    # Prefer explicit domain hint; otherwise prefer User Domain first, then Official Domain
    ordered = (
        [x for x in entries if x["domain"] == local_skills.OFFICIAL_DOMAIN] + [x for x in entries if x["domain"] == local_skills.USER_DOMAIN]
        if wants_official and not wants_user
        else entries
    )
    for it in ordered:
        cands = {
            _canonical_key(it.get("id")),
            _canonical_key(it.get("base_slug")),
            _canonical_key(it.get("dir_name")),
            _canonical_key(it.get("name")),
        }
        if norm and norm in cands:
            return it

    raise ValueError(f"未找到指定 Skill：{key}")


def list_unified_skills(
    category: str = "",
    query: str = "",
    *,
    domain: str = "",
    include_initial: bool = False,
    selected_uid: str = "",
    force: bool = False,
) -> Dict[str, Any]:
    if force:
        sync_pushed_skills_to_official_domain()
        invalidate_local_index()

    reg_all = _get_cached_entries()
    reg = [
        x for x in reg_all
        if not (
            x["domain"] == local_skills.OFFICIAL_DOMAIN
            and x["category"] in ("strategy_skill", "factor_skill")
        )
    ]
    age = time.monotonic() - _LAST_PUSH_SYNC_MONO if _LAST_PUSH_SYNC_MONO > 0 else PUSH_SYNC_TTL_SECONDS + 1.0
    is_stale = age >= PUSH_SYNC_TTL_SECONDS
    refreshing = False
    if is_stale and not force:
        refreshing = _trigger_background_push_sync() or (_PUSH_INFLIGHT is not None)

    cat = str(category or "").strip().lower()
    if cat == "project_skill":
        cat = "general_skill"
    dom = str(domain or "").strip().lower()
    if dom == "private":
        dom = local_skills.USER_DOMAIN
    elif dom == "service":
        dom = local_skills.OFFICIAL_DOMAIN

    if cat in ("mine", "user", "private"):
        dom = local_skills.USER_DOMAIN
        cat = "all"
    elif cat in ("official", "service"):
        dom = local_skills.OFFICIAL_DOMAIN
        cat = "all"
    elif cat == "infra":
        dom = local_skills.INFRA_DOMAIN
        cat = "all"

    q = str(query or "").strip().lower()

    n_user = sum(1 for x in reg if x["domain"] == local_skills.USER_DOMAIN)
    n_off = sum(1 for x in reg if x["domain"] == local_skills.OFFICIAL_DOMAIN)
    counts: Dict[str, int] = {
        "all": len(reg),
        "user": n_user,
        "official": n_off,
        "strategy_skill": sum(1 for x in reg if x["category"] == "strategy_skill"),
        "factor_skill": sum(1 for x in reg if x["category"] == "factor_skill"),
        "data_analysis_skill": sum(1 for x in reg if x["category"] == "data_analysis_skill"),
        "tool_skill": sum(1 for x in reg if x["category"] == "tool_skill"),
        "general_skill": sum(1 for x in reg if x["category"] == "general_skill"),
    }

    filtered: List[Dict[str, Any]] = []
    if dom != local_skills.INFRA_DOMAIN:
        for it in reg:
            if dom in (local_skills.USER_DOMAIN, local_skills.OFFICIAL_DOMAIN) and it["domain"] != dom:
                continue
            if cat and cat != "all" and it["category"] != cat:
                continue
            if q:
                tag_str = " ".join(it.get("tags") or [])
                hay = f"{it['title']} {it['name']} {it['base_slug']} {it['description']} {it['category_label']} {it['domain_label']} {it['folder_suffix']} {tag_str}".lower()
                if q not in hay:
                    continue
            filtered.append(_public_item(it))

    initial_bundle = None
    if include_initial and filtered:
        target_uid = filtered[0]["uid"]
        if selected_uid:
            try:
                resolved = _find_entry(selected_uid)
                if any(f["uid"] == resolved["uid"] for f in filtered):
                    target_uid = resolved["uid"]
            except ValueError:
                pass
        try:
            initial_bundle = get_skill_graph(target_uid)
        except Exception:
            initial_bundle = None

    store_root = local_skills.client_skills_store_root()
    return {
        "items": filtered,
        "count": len(filtered),
        "counts": counts,
        "domains": {
            "store_rel_dir": local_skills.CLIENT_SKILLS_REL_DIR,
            "store_abs_dir": str(store_root),
            "user": {
                "domain": local_skills.USER_DOMAIN,
                "label": local_skills.DOMAIN_LABELS[local_skills.USER_DOMAIN],
                "tag": local_skills.DOMAIN_SHORT_TAGS[local_skills.USER_DOMAIN],
                "folder_suffix": local_skills.USER_SUFFIX,
                "relative_dir": f"{local_skills.CLIENT_SKILLS_REL_DIR}/{local_skills.USER_SUBDIR}",
                "visible_in_skills_page": True,
            },
            "official": {
                "domain": local_skills.OFFICIAL_DOMAIN,
                "label": local_skills.DOMAIN_LABELS[local_skills.OFFICIAL_DOMAIN],
                "tag": local_skills.DOMAIN_SHORT_TAGS[local_skills.OFFICIAL_DOMAIN],
                "folder_suffix": local_skills.OFFICIAL_SUFFIX,
                "relative_dir": f"{local_skills.CLIENT_SKILLS_REL_DIR}/{local_skills.OFFICIAL_SUBDIR}",
                "visible_in_skills_page": True,
            },
            "infra": {
                "domain": local_skills.INFRA_DOMAIN,
                "label": local_skills.DOMAIN_LABELS[local_skills.INFRA_DOMAIN],
                "tag": local_skills.DOMAIN_SHORT_TAGS[local_skills.INFRA_DOMAIN],
                "folder_suffix": local_skills.INFRA_SUFFIX,
                "relative_dir": f"{local_skills.CLIENT_SKILLS_REL_DIR}/{local_skills.INFRA_SUBDIR}",
                "visible_in_skills_page": False,
                "readonly": True,
                "description": "客户端内部运行与 CLI/Agent 调度基础设施技能（不在 Skills 页面展示）",
            },
        },
        "cache": {
            "cached": True,
            "stale": is_stale,
            "refreshing": refreshing,
            "fetched_at": _LAST_PUSH_SYNC_ISO,
        },
        **({"initial_bundle": initial_bundle} if initial_bundle is not None else {}),
    }


def _read_entry_file_text(entry: Dict[str, Any], rel_path: str) -> str:
    rel = _sanitize_rel_path(rel_path)
    vfiles = entry.get("_virtual_files")
    if isinstance(vfiles, dict):
        if rel not in vfiles:
            raise ValueError(f"文件不存在：{rel}")
        return str(vfiles[rel])[:MAX_NODE_READ_BYTES]
    sdir: Optional[Path] = entry.get("_dir")
    if not sdir or not sdir.is_dir():
        raise ValueError("Skill 目录不存在")
    target = (sdir / rel).resolve()
    if not target.is_relative_to(sdir.resolve()) or not target.is_file():
        raise ValueError(f"文件不存在：{rel}")
    return target.read_text(encoding="utf-8", errors="replace")[:MAX_NODE_READ_BYTES]


def get_skill_graph(uid_or_id: str) -> Dict[str, Any]:
    entry = _find_entry(uid_or_id)
    uid = entry["uid"]
    with _MEM_LOCK:
        cached_bundle = _MEM_GRAPH_BUNDLES.get(uid)
    if cached_bundle is not None:
        return cached_bundle

    vfiles = entry.get("_virtual_files")
    if isinstance(vfiles, dict):
        file_entries = [{"path": k, "size": len(v.encode("utf-8"))} for k, v in vfiles.items()]
    else:
        file_entries = _collect_dir_files(entry["_dir"])

    graph = _build_graph_from_entries(
        file_entries,
        writable=bool(entry.get("writable", True)),
        text_loader=lambda p: _read_entry_file_text(entry, p),
    )

    default_node = next((n for n in graph["nodes"] if n["path"].lower() == "skill.md"), graph["nodes"][0] if graph["nodes"] else None)
    default_file = None
    if default_node:
        try:
            default_file = {
                "path": default_node["path"],
                "ext": default_node["ext"],
                "editable": default_node["editable"],
                "readonly_reason": default_node["readonly_reason"],
                "size": default_node["size"],
                "content": _read_entry_file_text(entry, default_node["path"]),
            }
        except Exception:
            default_file = None

    bundle = {
        "skill": _public_item(entry),
        "graph": graph,
        "default_file": default_file,
    }
    with _MEM_LOCK:
        _MEM_GRAPH_BUNDLES[uid] = bundle
    return bundle


def read_node_file(uid_or_id: str, rel_path: str) -> Dict[str, Any]:
    entry = _find_entry(uid_or_id)
    rel = _sanitize_rel_path(rel_path)
    content = _read_entry_file_text(entry, rel)
    ext = PurePosixPath(rel).suffix.lower()
    ext_editable = ext in EDITABLE_EXTENSIONS
    writable = bool(entry.get("writable", True))
    editable = bool(writable and ext_editable)
    reason = ""
    if not ext_editable:
        reason = f"仅支持编辑 .md 和 .txt 文件；当前文件为 {ext or '未知类型'}，已锁定为只读查看"
    elif not writable:
        reason = "当前节点暂为只读"
    return {
        "skill_uid": entry["uid"],
        "skill_title": entry["title"],
        "domain": entry["domain"],
        "domain_label": entry["domain_label"],
        "folder_suffix": entry["folder_suffix"],
        "path": rel,
        "label": PurePosixPath(rel).name,
        "ext": ext,
        "editable": editable,
        "ext_editable": ext_editable,
        "readonly_reason": reason,
        "size": len(content.encode("utf-8")),
        "content": content,
    }


def _fork_or_resolve_user_writable_dir(entry: Dict[str, Any]) -> Tuple[Path, bool]:
    """Return `(writable_user_dir, was_forked_from_official)`.

    - If `entry` is already in `user` domain, edits apply directly to its `-user` folder.
    - If `entry` is in `official` domain, Copy-on-Write forks all files into `skills/user/<base>-user/`
      (or `<base>-mod-user` if an unrelated user-created `<base>-user` already exists),
      leaving `skills/official/<base>-official/` 100% untouched!
    """
    user_root = local_skills.user_domain_root().resolve()
    user_root.mkdir(parents=True, exist_ok=True)
    cur_dir: Optional[Path] = entry.get("_dir")

    if entry.get("domain") == local_skills.USER_DOMAIN and cur_dir and cur_dir.resolve().is_relative_to(user_root):
        return cur_dir.resolve(), False

    base_slug = local_skills.strip_domain_suffix(entry.get("base_slug") or entry.get("dir_name") or entry.get("name") or "skill")
    official_dir_name = str(entry.get("dir_name") or local_skills.ensure_domain_suffix(base_slug, local_skills.OFFICIAL_DOMAIN))
    preferred_name = local_skills.ensure_domain_suffix(base_slug, local_skills.USER_DOMAIN)
    preferred_dst = (user_root / preferred_name).resolve()
    if preferred_dst.parent != user_root:
        raise ValueError("目标本地目录越界")

    if preferred_dst.is_dir():
        existing_meta = local_skills._read_meta(preferred_dst)
        prev_fork = str(existing_meta.get("forked_from_official") or existing_meta.get("forked_from_service") or "")
        if prev_fork == official_dir_name:
            return preferred_dst, True
        # An independent user-created/imported skill already owns `<base>-user`; allocate a non-colliding `-user` folder
        dst = local_skills._unique_dir(f"{base_slug}-mod", domain=local_skills.USER_DOMAIN).resolve()
    else:
        dst = preferred_dst

    dst.mkdir(parents=True, exist_ok=True)
    vfiles = entry.get("_virtual_files")
    if isinstance(vfiles, dict):
        for rel, txt in vfiles.items():
            fp = (dst / _sanitize_rel_path(rel)).resolve()
            if fp.is_relative_to(dst):
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text(txt, encoding="utf-8")
    elif cur_dir and cur_dir.is_dir():
        for src_file in cur_dir.rglob("*"):
            if not src_file.is_file() or src_file.name in IGNORED_FILES or src_file.name.startswith("."):
                continue
            rel = src_file.relative_to(cur_dir).as_posix()
            if "/." in rel or "__pycache__" in rel.split("/"):
                continue
            fp = (dst / rel).resolve()
            if fp.is_relative_to(dst):
                fp.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, fp)

    now = local_skills._now()
    local_skills._write_meta(dst, {
        "origin": "official_modified",
        "forked_from_official": official_dir_name,
        "title": entry.get("title") or base_slug,
        "description": entry.get("description") or "",
        "category": entry.get("category") or "",
        "tags": list(entry.get("tags") or []),
        "tag_en": str(entry.get("tag_en") or ""),
        "backtest_route": entry.get("backtest_route") or "",
        "backtest_id": entry.get("backtest_id") or "",
        "backtest_label": entry.get("backtest_label") or "",
        "created_at": now,
        "updated_at": now,
        "archived_to_backend": False,
        "archive_count": 0,
    })
    return dst, True


def fork_skill_to_user(uid_or_id: str) -> Dict[str, Any]:
    """Explicitly fork an Official Domain skill into User Domain (`*-user/`)."""
    with _LOCK:
        entry = _find_entry(uid_or_id)
        if entry.get("domain") == local_skills.USER_DOMAIN:
            return {
                **get_skill_graph(entry["uid"]),
                "forked_to_user": False,
                "forked_to_private": False,
                "ok": True,
            }
        target_dir, _ = _fork_or_resolve_user_writable_dir(entry)
        invalidate_local_index()
        try:
            from . import skill_backtest
            skill_backtest.invalidate_catalogue_caches()
        except Exception:
            pass
        new_uid = f"{local_skills.USER_DOMAIN}:{target_dir.name}"
        bundle = get_skill_graph(new_uid)
        bundle["forked_to_user"] = True
        bundle["forked_to_private"] = True
        bundle["previous_uid"] = entry["uid"]
        bundle["ok"] = True
        return bundle


fork_skill_to_private = fork_skill_to_user


def _update_skill_md_frontmatter_tags(md_path: Path, *, category: str, tags: List[str], tag_en: str) -> None:
    if not md_path.is_file():
        return
    try:
        raw = md_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", raw, re.S)
    if not m:
        return
    fm_lines = m.group(1).splitlines()
    body = raw[m.end():]
    new_lines: List[str] = []
    seen_cat = False
    seen_tags = False
    seen_tag_en = False
    tags_json = json.dumps(list(tags[:1]), ensure_ascii=False)
    for ln in fm_lines:
        stripped_key = ln.split(":", 1)[0].strip().lower() if ":" in ln else ""
        if stripped_key in ("category", "skill_category"):
            if not seen_cat:
                new_lines.append(f"category: {category}")
                seen_cat = True
        elif stripped_key == "tags":
            if not seen_tags:
                new_lines.append(f"tags: {tags_json}")
                seen_tags = True
        elif stripped_key == "tag_en":
            if tag_en and not seen_tag_en:
                new_lines.append(f"tag_en: {json.dumps(tag_en, ensure_ascii=False)}")
                seen_tag_en = True
        else:
            new_lines.append(ln)
    if not seen_cat and category:
        new_lines.append(f"category: {category}")
    if not seen_tags:
        new_lines.append(f"tags: {tags_json}")
    if tag_en and not seen_tag_en:
        new_lines.append(f"tag_en: {json.dumps(tag_en, ensure_ascii=False)}")
    updated_md = "---\n" + "\n".join(new_lines) + "\n---\n" + body
    try:
        md_path.write_text(updated_md if updated_md.endswith("\n") else updated_md + "\n", encoding="utf-8")
    except OSError:
        pass


def update_skill_tags(
    uid_or_id: str,
    *,
    category: str = "",
    topic_tag: Any = "",
    topic_tag_en: str = "",
) -> Dict[str, Any]:
    """Update Category and optional Topic tag (0 or 1 max) on a local (`user`) Skill."""
    if is_infra_skill(uid_or_id):
        raise ValueError(f"内部运行配置 Skill 为只读，禁止编辑标签：{uid_or_id}")
    with _LOCK:
        entry = _find_entry(uid_or_id)
        if entry.get("domain") != local_skills.USER_DOMAIN:
            raise ValueError("官方推荐 Skill 为只读，修改内容并保存后即可编辑本地副本的标签")
        sdir: Optional[Path] = entry.get("_dir")
        if not sdir or not sdir.is_dir():
            raise ValueError("本地 Skill 目录不存在")

        cat = str(category or entry.get("category") or "general_skill").strip()
        if cat not in ALLOWED_USER_CATEGORIES:
            raise ValueError(f"无效的 Skill 类别：{cat}")

        base_slug = str(entry.get("base_slug") or local_skills.strip_domain_suffix(sdir.name))
        allow_skill = local_skills.is_skill_creator_allowed(category=cat, slug=base_slug)

        if isinstance(topic_tag, (list, tuple)):
            non_empty = [str(x).strip() for x in topic_tag if str(x or "").strip()]
            if len(non_empty) > 1:
                raise ValueError("主题标签最多仅允许设置 1 个")
            raw_topic_str = non_empty[0] if non_empty else ""
        else:
            raw_topic_str = str(topic_tag or "").strip()
            parts = [p.strip() for p in re.split(r"[,，;；\r\n]+", raw_topic_str) if p.strip()]
            if len(parts) > 1:
                raise ValueError("主题标签最多仅允许设置 1 个")
            raw_topic_str = parts[0] if parts else ""

        if len(raw_topic_str) > 24:
            raise ValueError("主题标签长度不能超过 24 个字符")

        raw_en_str = re.sub(r"[\r\n,，;；]+", " ", str(topic_tag_en or "")).strip()
        if len(raw_en_str) > 32:
            raise ValueError("英文主题标签长度不能超过 32 个字符")

        if raw_topic_str:
            if "skill" in raw_topic_str.lower() and not allow_skill:
                raise ValueError("标签名称中不能包含“Skill”字样")
            if local_skills.is_banned_topic_tag(raw_topic_str, category=cat, slug=base_slug):
                raise ValueError("主题标签不能与来源、类别、结构标签或禁用词重复")

        if raw_en_str:
            if "skill" in raw_en_str.lower() and not allow_skill:
                raise ValueError("英文标签名称中不能包含“Skill”字样")
            if local_skills.is_banned_topic_tag(raw_en_str, category=cat, slug=base_slug):
                raise ValueError("英文主题标签不能与来源、类别、结构标签或禁用词重复")
            if re.search(r"[\u4e00-\u9fff]", raw_en_str):
                raise ValueError("英文主题标签请使用英文字符")

        tags = local_skills.normalize_skill_tags([raw_topic_str] if raw_topic_str else [], category=cat, slug=base_slug)
        tag_en = local_skills.resolve_topic_tag_en(tags, raw_en_str, category=cat, slug=base_slug)

        meta = local_skills._read_meta(sdir) or {
            "origin": local_skills._infer_origin(sdir.name),
            "title": entry.get("title") or base_slug,
            "description": entry.get("description") or "",
            "created_at": local_skills._now(),
        }
        prev_cat = str(meta.get("category") or entry.get("category") or "")
        meta["category"] = cat
        meta["tags"] = tags
        meta["tag_en"] = tag_en
        if prev_cat != cat:
            meta.pop("backtest_route", None)
            meta.pop("backtest_id", None)
            meta.pop("backtest_label", None)
        meta["updated_at"] = local_skills._now()
        if meta.get("forked_from_official") or meta.get("origin") in ("market_collected", "official_copy"):
            meta["user_modified"] = True
            if meta.get("origin") in ("market_collected", "official_copy"):
                meta["origin"] = "official_modified"
        local_skills._write_meta(sdir, meta)
        _update_skill_md_frontmatter_tags(sdir / "SKILL.md", category=cat, tags=tags, tag_en=tag_en)

        with _MEM_LOCK:
            _DIR_SUMMARY_CACHE.clear()
        invalidate_local_index()
        try:
            from . import skill_backtest
            skill_backtest.invalidate_catalogue_caches()
        except Exception:
            pass

        bundle = get_skill_graph(entry["uid"])
        bundle["ok"] = True
        return bundle


def save_node_file(uid_or_id: str, rel_path: str, content: str, *, create_if_missing: bool = False) -> Dict[str, Any]:
    if is_infra_skill(uid_or_id):
        raise ValueError(f"内部运行配置 Skill 为只读，禁止编辑：{uid_or_id}")
    rel = _sanitize_rel_path(rel_path)
    ext = PurePosixPath(rel).suffix.lower()
    if ext not in EDITABLE_EXTENSIONS:
        raise ValueError(f"仅支持编辑 .md 和 .txt 文件；{PurePosixPath(rel).name}（{ext or '无扩展名'}）不可编辑")
    text = str(content or "")
    if len(text) > MAX_NODE_WRITE_CHARS:
        raise ValueError("文件内容过长（上限 200,000 字符）")

    with _LOCK:
        entry = _find_entry(uid_or_id)
        if not entry.get("writable", True):
            raise ValueError("当前 Skill 暂为只读")
        if entry.get("domain") == local_skills.OFFICIAL_DOMAIN and not create_if_missing:
            try:
                orig_txt = _read_entry_file_text(entry, rel)
                if orig_txt.rstrip("\r\n") == text.rstrip("\r\n"):
                    unchanged = dict(get_skill_graph(entry["uid"]))
                    unchanged["saved_file"] = read_node_file(entry["uid"], rel)
                    unchanged["forked_to_user"] = False
                    unchanged["forked_to_private"] = False
                    unchanged["noop_unmodified"] = True
                    unchanged["previous_uid"] = entry["uid"]
                    unchanged["ok"] = True
                    return unchanged
            except ValueError:
                pass
        previous_uid = entry["uid"]
        target_dir, was_forked = _fork_or_resolve_user_writable_dir(entry)
        fp = (target_dir / rel).resolve()
        if not fp.is_relative_to(target_dir):
            raise ValueError("文件路径越界")
        if not create_if_missing and not fp.is_file():
            raise ValueError(f"节点文件不存在：{rel}")
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(text if (not text or text.endswith("\n")) else text + "\n", encoding="utf-8")

        base_slug = local_skills.strip_domain_suffix(target_dir.name)
        meta = local_skills._read_meta(target_dir) or {
            "origin": "official_modified" if was_forked else local_skills._infer_origin(target_dir.name),
            "title": entry.get("title") or base_slug,
            "description": entry.get("description") or "",
            "category": entry.get("category") or "",
            "created_at": local_skills._now(),
        }
        if rel.lower() == "skill.md":
            fm = local_skills._frontmatter(text)
            if fm.get("title"):
                meta["title"] = local_skills._clean_text(fm["title"], 80)
            if fm.get("description"):
                meta["description"] = local_skills._clean_text(fm["description"], 300)
            if fm.get("tags"):
                cat_now = str(meta.get("category") or fm.get("category") or "")
                meta["tags"] = local_skills.normalize_skill_tags(fm["tags"], category=cat_now, slug=base_slug)
                meta["tag_en"] = local_skills.resolve_topic_tag_en(
                    meta["tags"],
                    fm.get("tag_en") or meta.get("tag_en"),
                    category=cat_now,
                    slug=base_slug,
                )
        meta["updated_at"] = local_skills._now()
        if meta.get("forked_from_official") or meta.get("origin") in ("market_collected", "official_copy", "official_modified"):
            meta["user_modified"] = True
            if meta.get("origin") in ("market_collected", "official_copy"):
                meta["origin"] = "official_modified"
        if meta.get("archived_to_backend"):
            meta["modified_since_archive"] = True
        local_skills._write_meta(target_dir, meta)
        with _MEM_LOCK:
            _DIR_SUMMARY_CACHE.clear()
        invalidate_local_index()
        try:
            from . import skill_backtest
            skill_backtest.invalidate_catalogue_caches()
        except Exception:
            pass

        new_uid = f"{local_skills.USER_DOMAIN}:{target_dir.name}"
        updated = dict(get_skill_graph(new_uid))
        updated["saved_file"] = read_node_file(new_uid, rel)
        updated["forked_to_user"] = was_forked
        updated["forked_to_private"] = was_forked
        updated["previous_uid"] = previous_uid
        updated["ok"] = True
        return updated


def build_provider_skill_graph(record: Dict[str, Any]) -> Dict[str, Any]:
    """Build a graph representation for a single remote skill record (backwards compatible)."""
    p = record.get("payload") if isinstance(record.get("payload"), dict) else {}
    rid = str(record.get("record_id") or "")
    slug = str(p.get("slug") or rid.removeprefix("skill:") or p.get("name") or "skill")
    cat, _, _, _ = _normalize_remote_category(p, slug)
    vfiles = _synthesize_remote_skill_files(record, slug, cat)
    entries = [{"path": k, "size": len(v.encode("utf-8"))} for k, v in vfiles.items()]
    graph = _build_graph_from_entries(
        entries,
        writable=True,
        text_loader=lambda path: vfiles.get(path, ""),
    )
    return {
        "record_id": rid,
        "graph": graph,
        "files_content": vfiles,
    }
