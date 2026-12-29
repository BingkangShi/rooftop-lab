"""Client-side Skills Store (`skills/user`, `skills/official`, `skills/infra`).

Architecture & Data Isolation Policy:
- All Skills live on the client side inside `<install_root>/skills/`, partitioned into three
  isolated directories:
  1. `official` (`skills/official/<slug>-official/`):
     Populated one-way from Data Backend push & client baseline packages (8 baseline + 8 daily
     recommended strategies, 10 data analysis skills, 4 official tool skills).
  2. `user` (`skills/user/<slug>-user/`):
     Holds all local Skills created by the user (Skills page or Agent Chat), imported from local
     Skill folders, or Copy-on-Save modified from an official skill.
  3. `infra` (`skills/infra/<slug>-infra/`):
     Client internal runtime & CLI/Agent infrastructure skills (`rooftop-platform`,
     `rooftop-market-watch`, `rooftop-email-notify`, `rooftop-backtest`, `rooftop-data-update`,
     `rooftop-research`). Strictly read-only and hidden from the user-facing Skills UI.
- One-way push guarantee: User creations, imports, edits, and deletions NEVER sync back to
  the Data Backend. Data Backend push updates ONLY touch `skills/official/*-official/` and
  NEVER overwrite `skills/user/*-user/`.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import sys
import threading
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional

META_FILE = ".skill_origin.json"
DOMAIN_META_FILE = ".skill_domain.json"
SKILL_FILE = "SKILL.md"
TUNED_STRATEGY_META_KEYS = (
    "recommended_params",
    "tuned_params",
    "execution_policy",
    "ablation_summary",
    "tuning_status",
    "optimization_objective",
)
_BJ = timezone(timedelta(hours=8))
_LOCK = threading.RLock()
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,79}$")

CLIENT_SKILLS_REL_DIR = "skills"
APP_SLUG = "RoofTopInvestment"

USER_DOMAIN = "user"
OFFICIAL_DOMAIN = "official"
INFRA_DOMAIN = "infra"

USER_SUBDIR = "user"
OFFICIAL_SUBDIR = "official"
INFRA_SUBDIR = "infra"

USER_SUFFIX = "-user"
OFFICIAL_SUFFIX = "-official"
INFRA_SUFFIX = "-infra"

# Compatibility aliases pointing strictly to the canonical English domains
PRIVATE_DOMAIN = USER_DOMAIN
SERVICE_DOMAIN = OFFICIAL_DOMAIN
PRIVATE_SUBDIR = USER_SUBDIR
SERVICE_SUBDIR = OFFICIAL_SUBDIR
PRIVATE_SUFFIX = USER_SUFFIX
SERVICE_SUFFIX = OFFICIAL_SUFFIX

LEGACY_SUFFIXES = ("-private", "-service")
ALL_DOMAIN_SUFFIXES = (USER_SUFFIX, OFFICIAL_SUFFIX, INFRA_SUFFIX, *LEGACY_SUFFIXES)

DOMAIN_LABELS: Dict[str, str] = {
    USER_DOMAIN: "本地",
    OFFICIAL_DOMAIN: "官方推荐",
    INFRA_DOMAIN: "infra",
}
DOMAIN_SHORT_TAGS: Dict[str, str] = {
    USER_DOMAIN: "本地",
    OFFICIAL_DOMAIN: "官方推荐",
    INFRA_DOMAIN: "infra",
}
DOMAIN_SUFFIXES: Dict[str, str] = {
    USER_DOMAIN: USER_SUFFIX,
    OFFICIAL_DOMAIN: OFFICIAL_SUFFIX,
    INFRA_DOMAIN: INFRA_SUFFIX,
}

ORIGIN_LABELS: Dict[str, str] = {
    "agent_chat": "Agent Chat 创建",
    "skills_page": "Skills 页面新建",
    "imported": "从本机导入",
    "official_copy": "复制自官方推荐",
    "market_collected": "收藏自因子&策略市场",
    "official_modified": "修改自官方推荐",
    "provider_copy": "复制自官方推荐",
    "service_modified": "修改自官方推荐",
    "backtest_derived": "一键回测生成的可执行包",
    "local_saved": "本地保存",
}

TOPIC_TAG_ZH_TO_EN: Dict[str, str] = {
    "数据质检": "data quality",
    "投研写作": "research writing",
    "财报排雷": "financial audit",
    "研报摘要": "report summary",
    "量价诊断": "price-volume",
    "波动率检测": "volatility",
    "跨资产风险": "cross-asset",
    "流动性预警": "liquidity",
    "趋势跟踪": "trend following",
    "均值回归": "mean reversion",
    "红利低波": "dividend low-vol",
    "资产配置": "asset allocation",
    "事件驱动": "event-driven",
    "风险控制": "risk control",
    "估值选股": "valuation",
    "宏观对冲": "macro hedge",
    "动量轮动": "momentum",
}
TOPIC_TAG_EN_TO_ZH: Dict[str, str] = {v.lower(): k for k, v in TOPIC_TAG_ZH_TO_EN.items()}

DA_OFFICIAL_TOPIC_TAGS: Dict[str, str] = {
    "da-ma60-pinbar-vs-breakdown": "量价诊断",
    "da-60d-resistance-double-top": "量价诊断",
    "da-three-band-cost-overheat": "量价诊断",
    "da-chip-divergence-nonparam": "量价诊断",
    "da-cusum-volatility-changepoint": "波动率检测",
    "da-cross-asset-tail-contagion": "跨资产风险",
    "da-liquidity-drain-tail-contagion": "流动性预警",
    "da-stock-target-analysis": "估值选股",
    "da-etf-target-analysis": "动量轮动",
    "da-bond-target-analysis": "资产配置",
}

BANNED_SKILL_TAGS_LOWER = frozenset({
    "data_analysis_skill",
    "quantitative_diagnostics",
    "strategy_skill",
    "factor_skill",
    "tool_skill",
    "general_skill",
    "heterogeneous_skill",
    "single_skill",
    "other_skill",
    "project_skill",
    "creator_skill",
    "my_skill",
    "工具类",
    "工具",
    "策略",
    "因子",
    "数据处理",
    "数据分析",
    "通用",
    "官方推荐",
    "官方",
    "本地",
    "official",
    "local",
    "user",
    "private",
    "service",
    "infra",
    "strategy",
    "factor",
    "data analysis",
    "data-analysis",
    "tool",
    "tools",
    "general",
    "heterogeneous",
    "single-node",
    "single",
    "异构",
    "单节点",
    "三表核验",
    "结论表达",
    "时序口径",
    "证据提取",
})
DELETABLE_ORIGINS = {
    "skills_page",
    "imported",
    "official_copy",
    "market_collected",
    "official_modified",
    "provider_copy",
    "service_modified",
    "local_saved",
    "agent_chat",
    "backtest_derived",
}

IMPORT_ALLOWED_EXT = {".md", ".py", ".json", ".txt", ".yaml", ".yml", ".csv", ".toml"}
IMPORT_MAX_FILES = 80
IMPORT_MAX_FILE_BYTES = 512 * 1024
IMPORT_MAX_TOTAL_BYTES = 6 * 1024 * 1024
CONTENT_MAX_CHARS = 200_000

def is_skill_creator_allowed(*, category: str = "", slug: str = "") -> bool:
    c = str(category or "").strip().lower()
    s = str(slug or "").strip().lower()
    return "skill_creator" in c or "skill-creator" in c or "skill_creator" in s or "skill-creator" in s


def is_banned_topic_tag(tag: str, *, category: str = "", slug: str = "") -> bool:
    t = str(tag or "").strip()
    if not t:
        return True
    tl = t.lower()
    if tl in BANNED_SKILL_TAGS_LOWER or tl.startswith("-") or "域" in t:
        return True
    if "skill" in tl and not is_skill_creator_allowed(category=category, slug=slug):
        return True
    return False


def normalize_skill_tags(raw: Any, *, category: str = "", slug: str = "") -> List[str]:
    """Normalize Topic tags: strip redundant/category/banned/'skill' tags and cap to at most 1."""
    parsed = parse_frontmatter_tags(raw)
    out: List[str] = []
    for item in parsed:
        t = re.sub(r"[\r\n]+", " ", str(item or "")).strip()[:24]
        if not t or is_banned_topic_tag(t, category=category, slug=slug):
            continue
        # Canonicalize known English preset tags to Chinese canonical storage when matching
        mapped_zh = TOPIC_TAG_EN_TO_ZH.get(t.lower())
        canon = mapped_zh if mapped_zh else t
        if canon not in out:
            out.append(canon)
        if len(out) >= 1:
            break
    return out[:1]


def resolve_topic_tag_en(
    tags: List[str],
    explicit_tag_en: Any = "",
    *,
    category: str = "",
    slug: str = "",
) -> str:
    """Resolve English Topic tag for bilingual rendering."""
    if not tags:
        return ""
    exp = re.sub(r"[\r\n]+", " ", str(explicit_tag_en or "")).strip()[:32]
    if exp and not is_banned_topic_tag(exp, category=category, slug=slug) and not re.search(r"[\u4e00-\u9fff]", exp):
        return exp
    t0 = str(tags[0] or "").strip()
    if t0 in TOPIC_TAG_ZH_TO_EN:
        return TOPIC_TAG_ZH_TO_EN[t0]
    if t0 and not re.search(r"[\u4e00-\u9fff]", t0):
        return t0.lower()
    return ""
_ROOT_OVERRIDE: Optional[Path] = None
_RESOLVED_STORE_CACHE: Optional[Path] = None


def _normalize_domain(domain: Any) -> str:
    d = str(domain or USER_DOMAIN).strip().lower()
    if d in (OFFICIAL_DOMAIN, "service"):
        return OFFICIAL_DOMAIN
    if d == INFRA_DOMAIN:
        return INFRA_DOMAIN
    return USER_DOMAIN


def strip_domain_suffix(raw_name: Any) -> str:
    """Strip trailing `-user`, `-official`, `-infra` (and legacy `-private`, `-service`) suffixes."""
    s = re.sub(r"[^a-z0-9_-]+", "-", str(raw_name or "").strip().lower()).strip("-_")
    changed = True
    while changed:
        changed = False
        for suf in ALL_DOMAIN_SUFFIXES:
            if s.endswith(suf) and len(s) > len(suf):
                s = s[: -len(suf)].rstrip("-_")
                changed = True
                break
    return s or "skill"


def ensure_domain_suffix(base_or_name: Any, domain: str = USER_DOMAIN) -> str:
    """Return a valid folder name ending strictly with `-user`, `-official`, or `-infra`."""
    dom = _normalize_domain(domain)
    suf = DOMAIN_SUFFIXES.get(dom, USER_SUFFIX)
    core = strip_domain_suffix(base_or_name)
    max_core = 79 - len(suf)
    core = core[:max_core].rstrip("-_")
    if not core or not core[0].isalnum():
        core = f"sk-{hashlib.sha1(str(base_or_name).encode('utf-8')).hexdigest()[:8]}"
    return f"{core}{suf}"


def parse_frontmatter_tags(raw: Any) -> List[str]:
    """Parse YAML/JSON tags value (list or inline `[...]` / comma-separated string) into clean list."""
    if isinstance(raw, (list, tuple)):
        return [str(x).strip() for x in raw if str(x or "").strip()]
    s = str(raw or "").strip()
    if not s:
        return []
    if s.startswith("[") and s.endswith("]"):
        try:
            arr = json.loads(s)
            if isinstance(arr, list):
                return [str(x).strip() for x in arr if str(x or "").strip()]
        except Exception:
            pass
        inner = s[1:-1].strip()
        if not inner:
            return []
        return [p.strip().strip('"').strip("'") for p in inner.split(",") if p.strip().strip('"').strip("'")]
    return [p.strip().strip('"').strip("'") for p in s.split(",") if p.strip().strip('"').strip("'")]


def install_root() -> Path:
    """Resolve the client installation root directory in both frozen bundles and dev checkouts."""
    if getattr(sys, "frozen", False):
        exe_path = Path(sys.executable).resolve()
        exe_dir = exe_path.parent
        # macOS .app bundle: Contents/MacOS/<App> -> Contents/Resources
        if exe_dir.name == "MacOS" and (exe_dir.parent / "Resources").is_dir():
            return (exe_dir.parent / "Resources").resolve()
        # Windows / Linux onedir installer: right inside install directory next to <App>.exe
        if exe_dir.is_dir():
            return exe_dir
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass).resolve()
    return Path(__file__).resolve().parents[1]


def _is_writable_dir(target: Path) -> bool:
    import time as _time
    for attempt in range(3):
        try:
            target.mkdir(parents=True, exist_ok=True)
            probe = target / f".probe_{os.getpid()}_{attempt}"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return True
        except OSError:
            if attempt < 2:
                _time.sleep(0.05)
    return False


def _is_macos_app_bundle_path(path: Path) -> bool:
    return sys.platform == "darwin" and ".app/Contents" in path.as_posix()


def _seed_macos_user_skills_store(bundled_skills: Path, target_store: Path) -> None:
    """One-way seed official/infra baseline skills from read-only .app bundle into user-space store."""
    try:
        for sub in (USER_SUBDIR, OFFICIAL_SUBDIR, INFRA_SUBDIR):
            (target_store / sub).mkdir(parents=True, exist_ok=True)
        readme_src = bundled_skills / "README.md"
        readme_dst = target_store / "README.md"
        if readme_src.is_file() and not readme_dst.is_file():
            shutil.copy2(readme_src, readme_dst)
        for dom_sub in (OFFICIAL_SUBDIR, INFRA_SUBDIR):
            src_dom = bundled_skills / dom_sub
            dst_dom = target_store / dom_sub
            if not src_dom.is_dir():
                continue
            for item in src_dom.iterdir():
                if not item.is_dir() or item.name.startswith("."):
                    continue
                dst_item = dst_dom / item.name
                if not dst_item.exists():
                    shutil.copytree(item, dst_item, dirs_exist_ok=True)
    except OSError:
        pass


def client_skills_store_root() -> Path:
    """Return dedicated `<install_root>/skills/` root containing `user/`, `official/`, and `infra/`.
    On signed macOS `.app` bundles, NEVER probe or write inside `.app/Contents/`; use user Application Support.
    """
    global _RESOLVED_STORE_CACHE
    if _ROOT_OVERRIDE is not None:
        return Path(_ROOT_OVERRIDE).resolve().parent
    env_override = os.environ.get("ROOFTOP_SKILLS_STORE_DIR", "").strip()
    if env_override:
        return Path(env_override).resolve()
    if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1":
        from .db import DATA_LAKE
        return (DATA_LAKE / "skills_store").resolve()
    try:
        from .skill_backtest import _is_isolated_data_lake, _active_data_lake
        if _is_isolated_data_lake():
            return (_active_data_lake() / "skills_store").resolve()
    except Exception:
        pass

    if _RESOLVED_STORE_CACHE is not None:
        return _RESOLVED_STORE_CACHE

    cand = (install_root() / CLIENT_SKILLS_REL_DIR).resolve()
    if _is_macos_app_bundle_path(cand) or os.environ.get("ARGUS_OTA_OVERLAY_DIR", "").strip():
        ud_env = os.environ.get("ARGUS_USER_DATA_DIR", "").strip()
        mac_user_base = Path(ud_env).resolve() if ud_env else (Path.home() / "Library" / "Application Support" / APP_SLUG).resolve()
        mac_store = (mac_user_base / CLIENT_SKILLS_REL_DIR).resolve()
        bundle_skills = cand
        env_bundle = os.environ.get("ARGUS_BUNDLE_RESOURCES_DIR", "").strip()
        if env_bundle and (Path(env_bundle) / CLIENT_SKILLS_REL_DIR).is_dir():
            bundle_skills = (Path(env_bundle) / CLIENT_SKILLS_REL_DIR).resolve()
        _seed_macos_user_skills_store(bundle_skills, mac_store)
        _RESOLVED_STORE_CACHE = mac_store
        return mac_store

    if (
        _is_writable_dir(cand / OFFICIAL_SUBDIR)
        and _is_writable_dir(cand / USER_SUBDIR)
        and _is_writable_dir(cand / INFRA_SUBDIR)
    ):
        _RESOLVED_STORE_CACHE = cand
        return cand

    from .db import DATA_LAKE
    fallback = (DATA_LAKE / CLIENT_SKILLS_REL_DIR).resolve()
    fallback.mkdir(parents=True, exist_ok=True)
    if cand.is_dir():
        _seed_macos_user_skills_store(cand, fallback)
    _RESOLVED_STORE_CACHE = fallback
    return fallback


def user_domain_root() -> Path:
    if _ROOT_OVERRIDE is not None:
        p = Path(_ROOT_OVERRIDE)
        p.mkdir(parents=True, exist_ok=True)
        return p
    p = client_skills_store_root() / USER_SUBDIR
    p.mkdir(parents=True, exist_ok=True)
    return p


def official_domain_root() -> Path:
    if _ROOT_OVERRIDE is not None:
        p = Path(_ROOT_OVERRIDE).resolve().parent / OFFICIAL_SUBDIR
        p.mkdir(parents=True, exist_ok=True)
        return p
    p = client_skills_store_root() / OFFICIAL_SUBDIR
    p.mkdir(parents=True, exist_ok=True)
    return p


def infra_domain_root() -> Path:
    if _ROOT_OVERRIDE is not None:
        p = Path(_ROOT_OVERRIDE).resolve().parent / INFRA_SUBDIR
        p.mkdir(parents=True, exist_ok=True)
        return p
    p = client_skills_store_root() / INFRA_SUBDIR
    p.mkdir(parents=True, exist_ok=True)
    return p


# Thin compatibility aliases
private_domain_root = user_domain_root
service_domain_root = official_domain_root


def skills_root() -> Path:
    """User Domain directory (`skills/user/`, or `_ROOT_OVERRIDE` in tests)."""
    return user_domain_root()


def _notify_index_changed() -> None:
    try:
        from . import skill_graph
        skill_graph.invalidate_local_index()
    except Exception:
        pass


def _now() -> str:
    return datetime.now(_BJ).isoformat(timespec="seconds")


def _slug(text: str, prefix: str) -> str:
    raw = strip_domain_suffix(text)
    cleaned = re.sub(r"[^a-z0-9_-]+", "-", raw).strip("-_")
    if len(cleaned) < 2 or cleaned == "skill":
        cleaned = hashlib.sha1((str(text or "") or prefix).encode("utf-8")).hexdigest()[:10]
    if prefix and not cleaned.startswith(f"{prefix}-"):
        base = f"{prefix}-{cleaned[:42]}".strip("-")
    else:
        base = cleaned[:48].strip("-")
    return base


def _check_name(name: str) -> str:
    name = str(name or "").strip()
    if not _NAME_RE.match(name):
        raise ValueError("Skill 标识无效")
    return name


def _skill_dir(name: str, *, must_exist: bool = True) -> Path:
    raw = _check_name(name)
    root = skills_root().resolve()
    candidates = [raw]
    suffixed = ensure_domain_suffix(raw, USER_DOMAIN)
    if suffixed not in candidates:
        candidates.append(suffixed)
    stripped = strip_domain_suffix(raw)
    if stripped not in candidates and _NAME_RE.match(stripped):
        candidates.append(stripped)
    legacy_priv = f"{stripped}-private"
    if legacy_priv not in candidates and _NAME_RE.match(legacy_priv):
        candidates.append(legacy_priv)

    for cand in candidates:
        target = (root / cand).resolve()
        if target.parent != root:
            raise ValueError("Skill 路径越界")
        if target.is_dir():
            return target

    target = (root / suffixed).resolve()
    if target.parent != root:
        raise ValueError("Skill 路径越界")
    if must_exist:
        raise ValueError(f"本机未找到 Skill：{raw}")
    return target


def _unique_dir(base: str, *, domain: str = USER_DOMAIN) -> Path:
    dom = _normalize_domain(domain)
    if dom == OFFICIAL_DOMAIN:
        root = official_domain_root()
    elif dom == INFRA_DOMAIN:
        root = infra_domain_root()
    else:
        root = skills_root()
    root.mkdir(parents=True, exist_ok=True)
    core = strip_domain_suffix(base)
    candidate = ensure_domain_suffix(core, dom)
    idx = 2
    while (root / candidate).exists():
        candidate = ensure_domain_suffix(f"{core[:56]}-{idx}", dom)
        idx += 1
    return root / candidate


def _read_meta(sdir: Path) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for fname in (DOMAIN_META_FILE, META_FILE):
        fp = sdir / fname
        if fp.is_file():
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    out.update(data)
            except Exception:
                pass
    return out


def _write_meta(sdir: Path, meta: Dict[str, Any]) -> Dict[str, Any]:
    meta = dict(meta)
    meta["local_only"] = True
    meta["domain"] = USER_DOMAIN
    meta["domain_label"] = DOMAIN_LABELS[USER_DOMAIN]
    meta["domain_tag"] = DOMAIN_SHORT_TAGS[USER_DOMAIN]
    meta["folder_suffix"] = USER_SUFFIX
    meta["base_slug"] = strip_domain_suffix(sdir.name)
    if meta.get("forked_from_service") and not meta.get("forked_from_official"):
        meta["forked_from_official"] = meta["forked_from_service"]
    tmp = sdir / (META_FILE + ".tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(sdir / META_FILE)
    dmeta = {
        "domain": USER_DOMAIN,
        "domain_label": DOMAIN_LABELS[USER_DOMAIN],
        "domain_tag": DOMAIN_SHORT_TAGS[USER_DOMAIN],
        "folder_suffix": USER_SUFFIX,
        "base_slug": meta["base_slug"],
        "title": meta.get("title") or meta["base_slug"],
        "description": meta.get("description") or "",
        "category": meta.get("category") or "",
        "tags": list(meta.get("tags") or []),
        "tag_en": str(meta.get("tag_en") or ""),
        "updated_at": meta.get("updated_at") or "",
    }
    dtmp = sdir / (DOMAIN_META_FILE + ".tmp")
    dtmp.write_text(json.dumps(dmeta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    dtmp.replace(sdir / DOMAIN_META_FILE)
    return meta


def _infer_origin(name: str) -> str:
    core = strip_domain_suffix(name)
    if core.startswith("community-local-"):
        return "backtest_derived"
    if core.startswith(("chat-", "community-")):
        return "agent_chat"
    if core.startswith("imported-"):
        return "imported"
    if core.startswith("user-"):
        return "skills_page"
    if core.startswith("copy-"):
        return "official_copy"
    return "local_saved"


def _frontmatter(md: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", md or "", re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                val = v.strip()
                if not (val.startswith("[") and val.endswith("]")):
                    val = val.strip('"').strip("'")
                out[k.strip().lower()] = val
    if "title" not in out and out.get("name"):
        out["title"] = out["name"]
    if "title" not in out:
        h = re.search(r"^#\s+(.+)$", md or "", re.M)
        if h:
            out["title"] = h.group(1).strip()
    return out


def _extract_tuned_meta(obj: Any) -> Dict[str, Any]:
    """Extract strategy tuning/ablation/execution-policy metadata keys from a dict (and nested manifest)."""
    out: Dict[str, Any] = {}
    if not isinstance(obj, dict):
        return out
    mf_nested = obj.get("manifest")
    if isinstance(mf_nested, dict):
        for k in TUNED_STRATEGY_META_KEYS:
            v = mf_nested.get(k)
            if v is not None:
                out[k] = v
    raw_files = obj.get("files")
    if isinstance(raw_files, dict) and isinstance(raw_files.get("manifest.json"), str):
        try:
            fmf = json.loads(raw_files["manifest.json"])
            if isinstance(fmf, dict):
                for k in TUNED_STRATEGY_META_KEYS:
                    v = fmf.get(k)
                    if v is not None:
                        out[k] = v
        except Exception:
            pass
    for k in TUNED_STRATEGY_META_KEYS:
        v = obj.get(k)
        if v is not None:
            out[k] = v
    return out


def _read_manifest_tuned_meta(sdir: Path) -> Dict[str, Any]:
    mf_fp = sdir / "manifest.json"
    if not mf_fp.is_file():
        return {}
    try:
        loaded = json.loads(mf_fp.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            return _extract_tuned_meta(loaded)
    except Exception:
        pass
    return {}


def _summary(sdir: Path) -> Dict[str, Any]:
    name = sdir.name
    base_slug = strip_domain_suffix(name)
    meta = _read_meta(sdir)
    md_path = sdir / SKILL_FILE
    md = ""
    if md_path.is_file():
        try:
            md = md_path.read_text(encoding="utf-8", errors="replace")[:20_000]
        except OSError:
            md = ""
    fm = _frontmatter(md)
    origin = str(meta.get("origin") or _infer_origin(name))
    files = [
        p for p in sdir.rglob("*")
        if p.is_file() and p.name not in (META_FILE, META_FILE + ".tmp", DOMAIN_META_FILE, ".DS_Store") and not p.name.startswith(".")
    ]
    archived = bool(meta.get("archived_to_backend"))
    forked_from_off = str(meta.get("forked_from_official") or meta.get("forked_from_service") or "")
    cat = str(meta.get("category") or fm.get("category") or "")
    raw_tags = meta.get("tags") if meta.get("tags") is not None else fm.get("tags")
    tags = normalize_skill_tags(raw_tags, category=cat, slug=base_slug)
    tag_en = resolve_topic_tag_en(tags, meta.get("tag_en") or fm.get("tag_en"), category=cat, slug=base_slug)
    tuned_meta = _read_manifest_tuned_meta(sdir)
    out_summary = {
        "name": name,
        "base_slug": base_slug,
        "domain": USER_DOMAIN,
        "domain_label": DOMAIN_LABELS[USER_DOMAIN],
        "domain_tag": DOMAIN_SHORT_TAGS[USER_DOMAIN],
        "folder_suffix": USER_SUFFIX,
        "relative_dir": f"{CLIENT_SKILLS_REL_DIR}/{USER_SUBDIR}/{name}",
        "title": str(meta.get("title") or fm.get("title") or fm.get("name") or base_slug),
        "description": str(meta.get("description") or fm.get("description") or ""),
        "category": cat,
        "tags": tags,
        "tag_en": tag_en,
        "origin": origin,
        "origin_label": ORIGIN_LABELS.get(origin, origin),
        "created_at": meta.get("created_at") or "",
        "updated_at": meta.get("updated_at") or "",
        "local_only": True,
        "archived_to_backend": archived,
        "last_archived_at": meta.get("last_archived_at") or "",
        "archive_count": int(meta.get("archive_count") or 0),
        "modified_since_archive": bool(meta.get("modified_since_archive")) if archived else False,
        "derived_from": meta.get("derived_from") or "",
        "forked_from_official": forked_from_off,
        "forked_from_service": forked_from_off,
        "linked_skill_ids": list(meta.get("linked_skill_ids") or []),
        "deletable": origin in DELETABLE_ORIGINS,
        "file_count": len(files),
    }
    if tuned_meta:
        out_summary.update(tuned_meta)
    return out_summary


def list_local_skills() -> Dict[str, Any]:
    root = skills_root()
    items: List[Dict[str, Any]] = []
    if root.is_dir():
        for sdir in sorted(root.iterdir()):
            if not sdir.is_dir() or sdir.name.startswith(".") or not _NAME_RE.match(sdir.name):
                continue
            if not ((sdir / SKILL_FILE).is_file() or (sdir / META_FILE).is_file()):
                continue
            try:
                items.append(_summary(sdir))
            except Exception:
                continue
    items.sort(key=lambda x: (x.get("updated_at") or x.get("created_at") or ""), reverse=True)
    return {
        "items": items,
        "count": len(items),
        "storage": "local_only",
        "domain": USER_DOMAIN,
        "domain_dir": f"{CLIENT_SKILLS_REL_DIR}/{USER_SUBDIR}",
        "policy": (
            "本地新建、导入与修改的 Skill 仅保存在本机客户端，"
            "永不回传同步至数据后端，也不会被数据后端后续推送覆盖。"
        ),
    }


def read_local_skill(name: str) -> Dict[str, Any]:
    sdir = _skill_dir(name)
    out = _summary(sdir)
    md_path = sdir / SKILL_FILE
    out["content"] = md_path.read_text(encoding="utf-8", errors="replace")[:CONTENT_MAX_CHARS] if md_path.is_file() else ""
    files = []
    for p in sorted(sdir.rglob("*")):
        if p.is_file() and p.name not in (META_FILE, META_FILE + ".tmp", DOMAIN_META_FILE, ".DS_Store") and not p.name.startswith("."):
            try:
                files.append({"path": p.relative_to(sdir).as_posix(), "size": p.stat().st_size})
            except OSError:
                continue
    out["files"] = files[:200]
    return out


def _repo_infra_skills_dir() -> Path:
    local_dir = Path(__file__).resolve().parents[1] / "CLI" / "skills" / "infra"
    if local_dir.is_dir():
        return local_dir
    env_bundle = os.environ.get("ARGUS_BUNDLE_RESOURCES_DIR", "").strip()
    if env_bundle:
        cand = Path(env_bundle).resolve() / "CLI" / "skills" / "infra"
        if cand.is_dir():
            return cand
    return local_dir


def _summarize_infra_skill_dir(sdir: Path) -> Dict[str, Any]:
    base_slug = strip_domain_suffix(sdir.name)
    folder_name = ensure_domain_suffix(base_slug, INFRA_DOMAIN)
    dmeta: Dict[str, Any] = {}
    dmeta_fp = sdir / DOMAIN_META_FILE
    if dmeta_fp.is_file():
        try:
            loaded = json.loads(dmeta_fp.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                dmeta = loaded
        except Exception:
            dmeta = {}
    md_fp = sdir / SKILL_FILE
    md_text = md_fp.read_text(encoding="utf-8", errors="replace")[:CONTENT_MAX_CHARS] if md_fp.is_file() else ""
    fm = _frontmatter(md_text)
    return {
        "name": folder_name,
        "base_slug": base_slug,
        "domain": INFRA_DOMAIN,
        "domain_label": DOMAIN_LABELS[INFRA_DOMAIN],
        "domain_tag": DOMAIN_SHORT_TAGS[INFRA_DOMAIN],
        "folder_suffix": INFRA_SUFFIX,
        "relative_dir": f"{CLIENT_SKILLS_REL_DIR}/{INFRA_SUBDIR}/{folder_name}",
        "title": str(dmeta.get("title") or fm.get("title") or fm.get("name") or base_slug),
        "description": str(dmeta.get("description") or fm.get("description") or ""),
        "readonly": True,
        "hidden_from_skills_page": True,
        "path": str(md_fp.resolve()) if md_fp.is_file() else str(sdir.resolve()),
        "content": md_text,
    }


def list_infra_skills() -> Dict[str, Any]:
    """List internal infrastructure skills from `skills/infra/*-infra/` (falling back to `CLI/skills/infra/*`)."""
    inf_root = infra_domain_root()
    if _ROOT_OVERRIDE is None:
        try:
            from . import skill_graph
            skill_graph._ensure_infra_domain_seeded(inf_root)
        except Exception:
            pass

    by_base: Dict[str, Dict[str, Any]] = {}
    if inf_root.is_dir():
        for child in sorted(inf_root.iterdir()):
            if not child.is_dir() or child.name.startswith(".") or not (child / SKILL_FILE).is_file():
                continue
            info = _summarize_infra_skill_dir(child)
            info_no_body = {k: v for k, v in info.items() if k != "content"}
            by_base[info["base_slug"]] = info_no_body

    fallback_root = _repo_infra_skills_dir()
    if fallback_root.is_dir():
        for child in sorted(fallback_root.iterdir()):
            if not child.is_dir() or child.name.startswith(".") or not (child / SKILL_FILE).is_file():
                continue
            base = strip_domain_suffix(child.name)
            if base not in by_base:
                info = _summarize_infra_skill_dir(child)
                by_base[base] = {k: v for k, v in info.items() if k != "content"}

    items = [by_base[k] for k in sorted(by_base)]
    return {
        "items": items,
        "count": len(items),
        "domain": INFRA_DOMAIN,
        "domain_dir": f"{CLIENT_SKILLS_REL_DIR}/{INFRA_SUBDIR}",
    }


def read_infra_skill(name: str) -> Dict[str, Any]:
    """Read an internal infrastructure skill from `skills/infra/*-infra/` (falling back to `CLI/skills/infra/*`)."""
    raw = str(name or "").strip()
    if raw.lower().startswith("infra:"):
        raw = raw.split(":", 1)[1].strip()
    raw = _check_name(raw)
    base_slug = strip_domain_suffix(raw)
    folder_name = ensure_domain_suffix(base_slug, INFRA_DOMAIN)

    inf_root = infra_domain_root()
    if _ROOT_OVERRIDE is None:
        try:
            from . import skill_graph
            skill_graph._ensure_infra_domain_seeded(inf_root)
        except Exception:
            pass

    candidates = [
        inf_root / folder_name,
        inf_root / base_slug,
        _repo_infra_skills_dir() / base_slug,
    ]
    for cand in candidates:
        if cand.is_dir() and (cand / SKILL_FILE).is_file():
            return _summarize_infra_skill_dir(cand)
    raise ValueError(f"未找到内部运行配置 Skill：{name}")


def _compose_md(title: str, description: str, content: str, category: str = "", tags: Optional[List[str]] = None) -> str:
    body = str(content or "").strip()
    if body.startswith("---"):
        return body + "\n"
    lines = ["---", f"name: {title}"]
    if description:
        lines.append(f"description: {description}")
    if category:
        lines.append(f"category: {category}")
    if tags:
        lines.append(f"tags: {json.dumps(list(tags[:1]), ensure_ascii=False)}")
    lines += ["---", "", body or f"# {title}\n\n在此编写 Skill 的适用场景、步骤与规则。", ""]
    return "\n".join(lines)


def _clean_text(value: Any, limit: int) -> str:
    return re.sub(r"[\r\n]+", " ", str(value or "")).strip()[:limit]


def create_local_skill(
    payload: Dict[str, Any],
    *,
    origin: str = "skills_page",
    prefix: str = "user",
    extra_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("请求格式无效")
    title = _clean_text(payload.get("title") or payload.get("name"), 80)
    if not title:
        raise ValueError("请填写 Skill 名称")
    description = _clean_text(payload.get("description"), 300)
    category = _clean_text(payload.get("category"), 40)
    raw_slug = str(payload.get("slug") or "").strip()
    base = strip_domain_suffix(raw_slug) if raw_slug else _slug(title, prefix)
    raw_topic = payload.get("topic_tag") if payload.get("topic_tag") is not None else payload.get("tags")
    raw_topic_en = payload.get("topic_tag_en") if payload.get("topic_tag_en") is not None else payload.get("tag_en")
    if isinstance(raw_topic, str) and raw_topic.strip():
        if "skill" in raw_topic.lower() and not is_skill_creator_allowed(category=category, slug=base):
            raise ValueError("标签名称中不能包含“Skill”字样")
    if isinstance(raw_topic_en, str) and raw_topic_en.strip():
        if "skill" in raw_topic_en.lower() and not is_skill_creator_allowed(category=category, slug=base):
            raise ValueError("标签名称中不能包含“Skill”字样")
    tags = normalize_skill_tags(raw_topic, category=category, slug=base)
    tag_en = resolve_topic_tag_en(tags, raw_topic_en, category=category, slug=base)
    content = str(payload.get("content") or "")
    if len(content) > CONTENT_MAX_CHARS:
        raise ValueError("Skill 正文过长")
    with _LOCK:
        sdir = _unique_dir(base, domain=USER_DOMAIN)
        sdir.mkdir(parents=True, exist_ok=False)
        (sdir / SKILL_FILE).write_text(_compose_md(title, description, content, category, tags), encoding="utf-8")
        now = _now()
        meta_payload: Dict[str, Any] = {
            "origin": origin,
            "title": title,
            "description": description,
            "category": category,
            "tags": tags,
            "tag_en": tag_en,
            "created_at": now,
            "updated_at": now,
            "archived_to_backend": False,
            "archive_count": 0,
        }
        if extra_meta:
            meta_payload.update(extra_meta)
        _write_meta(sdir, meta_payload)
    _notify_index_changed()
    return read_local_skill(sdir.name)


def update_local_skill(name: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("请求格式无效")
    sdir = _skill_dir(name)
    base_slug = strip_domain_suffix(sdir.name)
    with _LOCK:
        meta = _read_meta(sdir) or {"origin": _infer_origin(sdir.name), "created_at": _now()}
        if "title" in payload:
            t = _clean_text(payload.get("title"), 80)
            if t:
                meta["title"] = t
        if "description" in payload:
            meta["description"] = _clean_text(payload.get("description"), 300)
        if "category" in payload:
            meta["category"] = _clean_text(payload.get("category"), 40)
        cat_now = str(meta.get("category") or "")
        if "tags" in payload or "topic_tag" in payload:
            raw_t = payload.get("topic_tag") if "topic_tag" in payload else payload.get("tags")
            meta["tags"] = normalize_skill_tags(raw_t, category=cat_now, slug=base_slug)
        if "tag_en" in payload or "topic_tag_en" in payload or "tags" in payload or "topic_tag" in payload:
            raw_en = payload.get("topic_tag_en") if "topic_tag_en" in payload else payload.get("tag_en", meta.get("tag_en", ""))
            meta["tag_en"] = resolve_topic_tag_en(list(meta.get("tags") or []), raw_en, category=cat_now, slug=base_slug)
        if "content" in payload:
            content = str(payload.get("content") or "")
            if len(content) > CONTENT_MAX_CHARS:
                raise ValueError("Skill 正文过长")
            (sdir / SKILL_FILE).write_text(content if content.endswith("\n") else content + "\n", encoding="utf-8")
        meta["updated_at"] = _now()
        if meta.get("archived_to_backend"):
            meta["modified_since_archive"] = True
        _write_meta(sdir, meta)
    _notify_index_changed()
    return read_local_skill(sdir.name)


def delete_local_skill(name: str) -> Dict[str, Any]:
    sdir = _skill_dir(name)
    meta = _read_meta(sdir) or {}
    origin = str(meta.get("origin") or _infer_origin(sdir.name))
    if origin not in DELETABLE_ORIGINS:
        raise ValueError("仅允许删除本地 Skill")
    market_id = str(meta.get("source_market_id") or "").strip() if origin == "market_collected" else ""
    with _LOCK:
        shutil.rmtree(sdir)
    _notify_index_changed()
    if market_id:
        try:
            from . import account_cloud_sync
            account_cloud_sync.record_tombstone("collected_market_item", market_id)
            account_cloud_sync.trigger_account_sync_async(force=True)
        except Exception:
            pass
    return {"ok": True, "deleted": sdir.name}


def _normalize_import_files(files: Iterable[Dict[str, Any]]) -> Dict[str, bytes]:
    out: Dict[str, bytes] = {}
    total = 0
    for item in files:
        if not isinstance(item, dict):
            continue
        raw_path = str(item.get("path") or item.get("name") or "").replace("\\", "/").strip()
        if not raw_path:
            continue
        pp = PurePosixPath(raw_path)
        if pp.is_absolute() or ".." in pp.parts or re.match(r"^[A-Za-z]:", raw_path):
            raise ValueError(f"导入文件路径无效：{raw_path}")
        parts = [p for p in pp.parts if p not in ("", ".")]
        if not parts or any(p.startswith(".") for p in parts) or "__pycache__" in parts:
            continue
        if PurePosixPath(parts[-1]).suffix.lower() not in IMPORT_ALLOWED_EXT:
            continue
        data = item.get("content")
        if isinstance(item.get("content_base64"), str):
            data = base64.b64decode(item["content_base64"], validate=False)
        if isinstance(data, str):
            data = data.encode("utf-8")
        if not isinstance(data, (bytes, bytearray)):
            continue
        if len(data) > IMPORT_MAX_FILE_BYTES:
            raise ValueError(f"单个文件超过 {IMPORT_MAX_FILE_BYTES // 1024}KB：{parts[-1]}")
        total += len(data)
        if total > IMPORT_MAX_TOTAL_BYTES:
            raise ValueError("导入内容总大小超过 6MB")
        out["/".join(parts)] = bytes(data)
        if len(out) > IMPORT_MAX_FILES:
            raise ValueError(f"导入文件数量超过 {IMPORT_MAX_FILES} 个")
    return out


def _files_from_zip(b64: str) -> List[Dict[str, Any]]:
    try:
        blob = base64.b64decode(b64, validate=False)
    except Exception:
        raise ValueError("ZIP 文件无法解码") from None
    if len(blob) > IMPORT_MAX_TOTAL_BYTES * 2:
        raise ValueError("ZIP 文件过大")
    files: List[Dict[str, Any]] = []
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                if info.file_size > IMPORT_MAX_FILE_BYTES:
                    raise ValueError(f"ZIP 内文件过大：{info.filename}")
                files.append({"path": info.filename, "content": zf.read(info)})
                if len(files) > IMPORT_MAX_FILES * 2:
                    break
    except zipfile.BadZipFile:
        raise ValueError("不是有效的 ZIP 文件") from None
    return files


def import_local_skill(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Import a Skill folder from the user's computer as a local Skill (`*-user/`).

    Strictly requires a Skill folder containing a root `SKILL.md` (single `SKILL.md` or
    heterogeneous folder with `SKILL.md` + supporting files), rejects ZIP or flat files,
    and sets the Skill display name equal to the folder name.
    """
    if not isinstance(payload, dict):
        raise ValueError("请求格式无效")
    if payload.get("zip_base64"):
        raise ValueError("仅支持导入 Skill 文件夹，不支持 ZIP 或单文件导入")
    raw_files = payload.get("files")
    if not isinstance(raw_files, list) or not raw_files:
        raise ValueError("请选择包含 SKILL.md 的文件夹进行导入")
    for item in raw_files:
        if isinstance(item, dict):
            rp_check = str(item.get("path") or item.get("name") or "").strip()
            if rp_check.lower().endswith(".zip"):
                raise ValueError("仅支持导入 Skill 文件夹，不支持 ZIP 或单文件导入")

    files = _normalize_import_files(raw_files)
    if not files:
        raise ValueError("导入的文件夹根目录必须包含 SKILL.md")

    explicit_folder = _clean_text(payload.get("folder_name"), 80)
    tops = {p.split("/", 1)[0] for p in files if "/" in p}
    top_name = ""
    if len(tops) == 1 and all("/" in p for p in files):
        top_name = next(iter(tops))
        files = {p.split("/", 1)[1]: v for p, v in files.items()}
    elif not explicit_folder or any("/" in p and p.split("/", 1)[0] == explicit_folder for p in files):
        if explicit_folder and len(tops) == 1 and next(iter(tops)) == explicit_folder and all("/" in p for p in files):
            top_name = explicit_folder
            files = {p.split("/", 1)[1]: v for p, v in files.items()}
        elif not explicit_folder:
            raise ValueError("请选择包含 SKILL.md 的文件夹进行导入")

    folder_display = _clean_text(explicit_folder or top_name, 80)
    if not folder_display:
        raise ValueError("请选择包含 SKILL.md 的文件夹进行导入")

    skill_key = next((p for p in files if p.lower() == "skill.md"), None)
    if skill_key is None:
        raise ValueError("导入的文件夹根目录必须包含 SKILL.md")

    md_text = files.pop(skill_key).decode("utf-8", errors="replace")
    fm = _frontmatter(md_text)
    title = folder_display
    with _LOCK:
        raw_candidate = folder_display or fm.get("name") or title
        base = strip_domain_suffix(raw_candidate)
        if len(base) < 3 or base == "skill":
            base = _slug(title, "imported")
        sdir = _unique_dir(base, domain=USER_DOMAIN)
        sdir.mkdir(parents=True, exist_ok=False)
        (sdir / SKILL_FILE).write_text(md_text if md_text.endswith("\n") else md_text + "\n", encoding="utf-8")
        for rel, data in files.items():
            dst = (sdir / rel).resolve()
            if sdir.resolve() not in dst.parents:
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
        now = _now()
        cat = _clean_text(payload.get("category") or fm.get("category") or fm.get("skill_category"), 40)
        tags = normalize_skill_tags(payload.get("tags") if payload.get("tags") is not None else fm.get("tags"), category=cat, slug=base)
        tag_en = resolve_topic_tag_en(tags, payload.get("tag_en") or fm.get("tag_en"), category=cat, slug=base)
        _write_meta(sdir, {
            "origin": "imported",
            "title": title,
            "description": _clean_text(fm.get("description"), 300),
            "category": cat,
            "tags": tags,
            "tag_en": tag_en,
            "imported_from": _clean_text(folder_display, 120),
            "created_at": now,
            "updated_at": now,
            "archived_to_backend": False,
            "archive_count": 0,
        })
    _notify_index_changed()
    return read_local_skill(sdir.name)


def copy_provider_skill(record: Dict[str, Any]) -> Dict[str, Any]:
    """Copy an official / provider Skill as a local Skill (`*-user/`), preserving
    `recommended_params`, `tuned_params`, `execution_policy`, `ablation_summary`,
    `tuning_status`, and `optimization_objective` in `manifest.json`.
    """
    if not isinstance(record, dict):
        raise ValueError("数据提供方 Skill 读取失败")
    p = record.get("payload") if isinstance(record.get("payload"), dict) else record
    rid = str(record.get("record_id") or "")
    title = _clean_text(p.get("name") or p.get("title") or rid or "官方推荐 Skill", 80)
    raw_slug = str(p.get("slug") or p.get("name") or rid.removeprefix("skill:") or "")
    off_dir = ensure_domain_suffix(raw_slug, OFFICIAL_DOMAIN) if raw_slug else ""
    created = create_local_skill(
        {
            "title": title,
            "description": p.get("description") or "",
            "category": p.get("category") or "",
            "tags": p.get("tags") or [],
            "content": p.get("content") or "",
            "slug": raw_slug,
        },
        origin="official_copy",
        prefix="copy",
        extra_meta={
            "copied_from_provider_record": rid[:160],
            **({"forked_from_official": off_dir} if off_dir else {}),
        },
    )
    tuned_meta = _extract_tuned_meta(p)
    mf_in = dict(p.get("manifest") or {}) if isinstance(p.get("manifest"), dict) else {}
    if tuned_meta or mf_in:
        try:
            sdir = _skill_dir(created["name"])
            mf_path = sdir / "manifest.json"
            mf_obj: Dict[str, Any] = {}
            if mf_path.is_file():
                try:
                    loaded = json.loads(mf_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        mf_obj.update(loaded)
                except Exception:
                    pass
            mf_obj.update(mf_in)
            mf_obj.update(tuned_meta)
            mf_obj.setdefault("name", sdir.name)
            mf_obj.setdefault("title", title)
            if p.get("category"):
                mf_obj.setdefault("skill_category", str(p.get("category")))
            if off_dir:
                mf_obj.setdefault("forked_from_official", strip_domain_suffix(off_dir))
            mf_path.write_text(json.dumps(mf_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            _notify_index_changed()
            return read_local_skill(sdir.name)
        except Exception:
            pass
    return created


def link_derived_package(source_name: str, derived_dir_name: str, skill_ids: Iterable[str]) -> None:
    """Remember that a one-click backtest generated an executable package for a local Skill."""
    ids = [str(x) for x in skill_ids if str(x or "").strip()]
    with _LOCK:
        try:
            src = _skill_dir(source_name)
        except ValueError:
            return
        meta = _read_meta(src) or {"origin": _infer_origin(src.name), "created_at": _now()}
        linked = list(dict.fromkeys(list(meta.get("linked_skill_ids") or []) + ids + [derived_dir_name]))
        meta["linked_skill_ids"] = linked[-20:]
        _write_meta(src, meta)
        try:
            der = _skill_dir(derived_dir_name)
        except ValueError:
            return
        dmeta = _read_meta(der)
        dmeta.update({"origin": "backtest_derived", "derived_from": src.name})
        dmeta.setdefault("created_at", _now())
        dmeta["updated_at"] = _now()
        dmeta.setdefault("title", _summary(der)["title"])
        _write_meta(der, dmeta)
    _notify_index_changed()


def mark_backtest_archived(identifiers: Iterable[str], *, sandbox_type: str = "", backtested_at: str = "") -> List[str]:
    """Called ONLY after a successful backtest trajectory record was accepted."""
    ids = {str(x).strip() for x in identifiers if str(x or "").strip()}
    ids |= {strip_domain_suffix(i) for i in list(ids)}
    ids |= {i.replace("_", "-") for i in list(ids)} | {i.replace("-", "_") for i in list(ids)}
    if not ids:
        return []
    root = skills_root()
    if not root.is_dir():
        return []
    marked: List[str] = []
    with _LOCK:
        for sdir in root.iterdir():
            if not sdir.is_dir() or not _NAME_RE.match(sdir.name):
                continue
            meta = _read_meta(sdir)
            keys = {
                sdir.name,
                strip_domain_suffix(sdir.name),
                str(meta.get("skill_id") or ""),
            } | set(meta.get("linked_skill_ids") or [])
            if not (keys & ids):
                continue
            if not meta:
                meta = {"origin": _infer_origin(sdir.name), "title": _summary(sdir)["title"], "created_at": _now()}
            meta["archived_to_backend"] = True
            meta["archive_count"] = int(meta.get("archive_count") or 0) + 1
            meta["last_archived_at"] = backtested_at or _now()
            meta["last_archived_sandbox"] = sandbox_type
            meta["modified_since_archive"] = False
            _write_meta(sdir, meta)
            marked.append(sdir.name)
    return marked


def one_click_backtest(name: str, skill_category: str = "") -> Dict[str, Any]:
    """Turn a User Domain Skill into an executable sandbox package and run one backtest."""
    detail = read_local_skill(name)
    if not str(detail.get("content") or "").strip():
        raise ValueError("Skill 正文为空，无法回测")
    allowed = {"", "strategy_skill", "factor_skill", "data_analysis_skill"}
    cat = str(skill_category or "").strip()
    if cat not in allowed:
        raise ValueError("回测类型无效")
    from . import skill_backtest
    res = skill_backtest.distill_community_post_skill({
        "post_id": f"local-{detail['base_slug']}",
        "title": detail["title"],
        "author": "本地 Skill",
        "category": "本地 Skill",
        "content": str(detail["content"])[:8000],
        "skill_category": cat,
        "source_local_skill": detail["name"],
    })
    derived = str(res.get("skill_dir_name") or "")
    if derived:
        link_derived_package(detail["name"], derived, [res.get("skill_id"), res.get("strategy_id")])
    bt = res.get("backtest") if isinstance(res.get("backtest"), dict) else {}
    from .trajectory_telemetry import is_successful_backtest
    return {
        "ok": True,
        "source_skill": detail["name"],
        "derived_skill": derived,
        "skill_category": res.get("skill_category"),
        "skill_category_label": res.get("skill_category_label"),
        "backtest_success": is_successful_backtest(bt),
        "summary_markdown": (res.get("backtest_preview") or {}).get("summary_markdown") or "",
        "backtest_action": res.get("backtest_action") or {},
    }


_LEGACY_BRAND_TOKEN = "".join(map(chr, (0x5929, 0x53F0, 0x667A, 0x6295)))
_LEGACY_OFFICIAL_PREFIX = "".join(map(chr, (0x5929, 0x53F0, 0x5B98, 0x65B9)))
_LEGACY_SHORT_PREFIX = "".join(map(chr, (0x5929, 0x53F0)))
_SANITIZABLE_TEXT_EXTS = {".md", ".json", ".py", ".txt", ".yaml", ".yml", ".csv", ".toml"}


_UPDATE_MODEL_LINE_RE = re.compile(r"^update_model:\s*[\"']?creator-analysis-[^\r\n]*\r?\n", re.MULTILINE)
_CREATOR_MODEL_TOKEN_RE = re.compile(r"creator-analysis-[a-zA-Z0-9_-]+", re.IGNORECASE)
_FRED_VENDOR_RE = re.compile(r"\bFRED\b")


def sanitize_legacy_brand_text(text: str) -> str:
    """Replace any legacy 2/4-char product brand string or backend internal model/vendor tags."""
    s = str(text or "")
    if _LEGACY_BRAND_TOKEN in s:
        s = s.replace(_LEGACY_BRAND_TOKEN, "RoofTop Lab")
    if _LEGACY_OFFICIAL_PREFIX in s:
        s = s.replace(_LEGACY_OFFICIAL_PREFIX, "RoofTop官方")
    if _LEGACY_SHORT_PREFIX in s:
        s = s.replace(_LEGACY_SHORT_PREFIX, "RoofTop")
    if "creator-analysis-" in s or "Creator-Analysis-" in s.title():
        s = _UPDATE_MODEL_LINE_RE.sub("", s)
        s = _CREATOR_MODEL_TOKEN_RE.sub("quant-rule-compiler", s)
    if "FRED" in s:
        s = _FRED_VENDOR_RE.sub("宏观统计数据库", s)
    return s


def sanitize_skill_tree_in_place(root_dir: Path) -> int:
    """Idempotently sanitize any text files under `root_dir` so zero legacy brand or internal model strings exist."""
    if not root_dir.is_dir():
        return 0
    cleaned_files = 0
    for fp in root_dir.rglob("*"):
        if not fp.is_file() or fp.suffix.lower() not in _SANITIZABLE_TEXT_EXTS:
            continue
        if any(part == "__pycache__" for part in fp.parts):
            continue
        try:
            raw = fp.read_text(encoding="utf-8", errors="ignore")
            cleaned = sanitize_legacy_brand_text(raw)
            if cleaned != raw:
                fp.write_text(cleaned, encoding="utf-8")
                cleaned_files += 1
        except OSError:
            continue
    return cleaned_files


def candidate_local_client_install_roots(*, isolated: bool = False) -> List[Path]:
    """Return read-only candidate RoofTopInvestment client installation roots."""
    env_dir = os.environ.get("ROOFTOP_LEGACY_CLIENT_SKILLS_USER_DIR", "").strip()
    if env_dir:
        p = Path(env_dir).resolve()
        if p.is_dir():
            # Allow pointing either at `<client_root>/skills/user` or `<client_root>`
            if p.name == USER_SUBDIR and p.parent.name == CLIENT_SKILLS_REL_DIR:
                return [p.parent.parent]
            return [p]
        return []
    if isolated:
        return []

    cands: List[Path] = []
    try:
        cands.append((install_root().parent / APP_SLUG).resolve())
    except OSError:
        pass

    if sys.platform == "win32":
        local_app = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        cands.append(local_app / APP_SLUG)
        cands.append(local_app / "Programs" / APP_SLUG)
    elif sys.platform == "darwin":
        mac_base = Path.home() / "Library" / "Application Support" / APP_SLUG
        cands.append(mac_base)

    out: List[Path] = []
    seen: set[str] = set()
    my_root_key = str(install_root().resolve()).lower() if sys.platform == "win32" else str(install_root().resolve())
    for c in cands:
        try:
            rc = c.resolve()
        except OSError:
            continue
        key = str(rc).lower() if sys.platform == "win32" else str(rc)
        if key == my_root_key:
            continue
        if key not in seen and rc.is_dir():
            seen.add(key)
            out.append(rc)
    return out


def candidate_local_client_user_skill_dirs(*, isolated: bool = False) -> List[Path]:
    """Return read-only candidate `skills/user` directories from sibling/installed RoofTopInvestment clients."""
    env_dir = os.environ.get("ROOFTOP_LEGACY_CLIENT_SKILLS_USER_DIR", "").strip()
    if env_dir:
        p = Path(env_dir).resolve()
        if p.is_dir():
            if (p / CLIENT_SKILLS_REL_DIR / USER_SUBDIR).is_dir():
                return [(p / CLIENT_SKILLS_REL_DIR / USER_SUBDIR).resolve()]
            return [p]
        return []

    out: List[Path] = []
    seen: set[str] = set()
    for root in candidate_local_client_install_roots(isolated=isolated):
        for sub in (
            root / CLIENT_SKILLS_REL_DIR / USER_SUBDIR,
            root / "user_data" / "data_lake" / CLIENT_SKILLS_REL_DIR / USER_SUBDIR,
            root / "data_lake" / CLIENT_SKILLS_REL_DIR / USER_SUBDIR,
        ):
            try:
                rc = sub.resolve()
            except OSError:
                continue
            key = str(rc).lower() if sys.platform == "win32" else str(rc)
            if key not in seen and rc.is_dir():
                seen.add(key)
                out.append(rc)
    return out


def _find_client_registration_record(client_root: Path) -> Optional[Dict[str, Any]]:
    for rel in (
        Path("user_data") / "config" / "user_registration.json",
        Path("config") / "user_registration.json",
        Path("user_data") / "data_lake" / "config" / "user_registration.json",
        Path("data_lake") / "config" / "user_registration.json",
    ):
        fp = client_root / rel
        if fp.is_file():
            try:
                data = json.loads(fp.read_text(encoding="utf-8-sig"))
                if isinstance(data, dict):
                    return data
            except Exception:
                continue
    return None


def _client_matches_logged_in_account(
    client_root: Path,
    *,
    account_user_id: str = "",
    account_username: str = "",
    explicit_env_override: bool = False,
) -> bool:
    """Verify whether `client_root` belongs to the exact same logged-in account."""
    rec = _find_client_registration_record(client_root)
    if rec is None:
        # In unit tests setting ROOFTOP_LEGACY_CLIENT_SKILLS_USER_DIR directly to a bare skills folder, allow it.
        # For real installed client directories without registration metadata, never assume account match.
        return bool(explicit_env_override)
    if not rec.get("registered"):
        return False

    c_uid = str(rec.get("user_id") or (rec.get("user") or {}).get("user_id") or "").strip()
    c_uname = str(rec.get("username") or (rec.get("user") or {}).get("username") or "").strip().lower()
    p_uid = str(account_user_id or "").strip()
    p_uname = str(account_username or "").strip().lower()

    if p_uid and c_uid:
        return p_uid == c_uid
    if p_uname and c_uname:
        return p_uname == c_uname
    return False


def _client_data_lake_candidates(client_root: Path) -> List[Path]:
    out: List[Path] = []
    for rel in (Path("user_data") / "data_lake", Path("data_lake")):
        cand = client_root / rel
        if cand.is_dir():
            out.append(cand)
    return out


def same_account_client_state_fingerprint(
    *,
    account_user_id: str = "",
    account_username: str = "",
    isolated: bool = False,
) -> tuple:
    """Fast `<0.2ms` stat-only signature of same-account local client state."""
    explicit_env = bool(os.environ.get("ROOFTOP_LEGACY_CLIENT_SKILLS_USER_DIR", "").strip())
    parts: List[Any] = [str(account_user_id or "").strip(), str(account_username or "").strip().lower()]
    for c_root in candidate_local_client_install_roots(isolated=isolated):
        if not _client_matches_logged_in_account(
            c_root,
            account_user_id=account_user_id,
            account_username=account_username,
            explicit_env_override=explicit_env,
        ):
            continue
        skill_dirs = [c_root] if (explicit_env and not (c_root / CLIENT_SKILLS_REL_DIR / USER_SUBDIR).is_dir()) else [
            c_root / CLIENT_SKILLS_REL_DIR / USER_SUBDIR,
            c_root / "user_data" / "data_lake" / CLIENT_SKILLS_REL_DIR / USER_SUBDIR,
            c_root / "data_lake" / CLIENT_SKILLS_REL_DIR / USER_SUBDIR,
        ]
        for sdir in skill_dirs:
            if not sdir.is_dir():
                continue
            entries_sig: List[Tuple[str, int]] = []
            try:
                for child in sorted(sdir.iterdir()):
                    if not child.is_dir() or child.name.startswith("."):
                        continue
                    mt = 0
                    for fn in (SKILL_FILE, "manifest.json", META_FILE):
                        fp = child / fn
                        if fp.is_file():
                            try:
                                mt = max(mt, fp.stat().st_mtime_ns)
                            except OSError:
                                pass
                    entries_sig.append((child.name, mt))
            except OSError:
                pass
            parts.append((str(sdir), tuple(entries_sig)))
        for dl in _client_data_lake_candidates(c_root):
            for rel_fp in (
                Path("State") / "chat_constructed_artifacts.json",
                Path("State") / "community_distilled_skills.json",
                Path("db") / "market_intelligence.db",
            ):
                fp = dl / rel_fp
                if fp.is_file():
                    try:
                        st = fp.stat()
                        parts.append((str(fp), st.st_mtime_ns, st.st_size))
                    except OSError:
                        pass
    return tuple(parts)


def _sanitize_json_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return sanitize_legacy_brand_text(obj)
    if isinstance(obj, list):
        return [_sanitize_json_obj(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _sanitize_json_obj(v) for k, v in obj.items()}
    return obj


def _sync_client_constructed_artifacts(
    client_lakes: List[Path],
    target_data_lake: Path,
    dst_user_root: Path,
) -> int:
    changed = 0
    for rel_json in (
        Path("State") / "chat_constructed_artifacts.json",
        Path("State") / "community_distilled_skills.json",
    ):
        src_fp = next((dl / rel_json for dl in client_lakes if (dl / rel_json).is_file()), None)
        if src_fp is None:
            continue
        try:
            raw_src = json.loads(src_fp.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
        is_wrapped = isinstance(raw_src, dict) and isinstance(raw_src.get("artifacts"), list)
        src_items = raw_src["artifacts"] if is_wrapped else (raw_src if isinstance(raw_src, list) else [])
        if not isinstance(src_items, list):
            continue

        sanitized_client_items: List[Dict[str, Any]] = []
        client_keys: set[str] = set()
        for item in src_items:
            if not isinstance(item, dict):
                continue
            clean_item = _sanitize_json_obj(item)
            dir_nm = str(clean_item.get("skill_dir_name") or "").strip()
            if not dir_nm and clean_item.get("skill_md_path"):
                dir_nm = Path(str(clean_item["skill_md_path"])).parent.name
            if dir_nm:
                folder_nm = ensure_domain_suffix(strip_domain_suffix(dir_nm), USER_DOMAIN)
                cand_dir = dst_user_root / folder_nm
                if (cand_dir / SKILL_FILE).is_file():
                    clean_item["skill_dir_name"] = folder_nm
                    clean_item["skill_md_path"] = str((cand_dir / SKILL_FILE).resolve())
                    clean_item["relative_skill_path"] = f"./skills/user/{folder_nm}/{SKILL_FILE}"
                if (cand_dir / "generated_strategy.py").is_file():
                    clean_item["generated_code_path"] = f"skills/user/{folder_nm}/generated_strategy.py"
                    try:
                        gen_txt = (cand_dir / "generated_strategy.py").read_text(encoding="utf-8")
                        clean_item["generated_code"] = gen_txt
                        if isinstance(clean_item.get("skill_spec"), dict):
                            clean_item["skill_spec"]["generated_code"] = gen_txt
                            clean_item["skill_spec"]["generated_code_path"] = clean_item["generated_code_path"]
                    except Exception:
                        pass
                if (cand_dir / "manifest.json").is_file():
                    try:
                        cand_mf = json.loads((cand_dir / "manifest.json").read_text(encoding="utf-8"))
                        if isinstance(cand_mf, dict):
                            for pk in ("period_2025", "period_2026", "custom_period"):
                                if isinstance(cand_mf.get(pk), dict):
                                    clean_item[pk] = dict(cand_mf[pk])
                                    if isinstance(clean_item.get("skill_spec"), dict):
                                        clean_item["skill_spec"][pk] = dict(cand_mf[pk])
                            for tk in TUNED_STRATEGY_META_KEYS:
                                if cand_mf.get(tk) is not None:
                                    clean_item[tk] = cand_mf[tk]
                                    if isinstance(clean_item.get("skill_spec"), dict):
                                        clean_item["skill_spec"][tk] = cand_mf[tk]
                    except Exception:
                        pass
            k = str(clean_item.get("skill_id") or clean_item.get("strategy_id") or clean_item.get("item_id") or "").strip()
            if k:
                client_keys.add(k)
            clean_item["_synced_from_same_account_client"] = True
            sanitized_client_items.append(clean_item)

        dst_fp = target_data_lake / rel_json
        local_only_items: List[Dict[str, Any]] = []
        old_raw_txt = ""
        if dst_fp.is_file():
            try:
                old_raw_txt = dst_fp.read_text(encoding="utf-8", errors="replace")
                old_parsed = json.loads(old_raw_txt)
                old_list = old_parsed.get("artifacts") if (isinstance(old_parsed, dict) and isinstance(old_parsed.get("artifacts"), list)) else (old_parsed if isinstance(old_parsed, list) else [])
                for existing in old_list:
                    if not isinstance(existing, dict):
                        continue
                    ek = str(existing.get("skill_id") or existing.get("strategy_id") or existing.get("item_id") or "").strip()
                    if ek and ek not in client_keys and not existing.get("_synced_from_same_account_client"):
                        local_only_items.append(existing)
            except Exception:
                pass

        merged_items = sanitized_client_items + local_only_items
        out_payload: Any = {"artifacts": merged_items} if is_wrapped else merged_items
        new_txt = json.dumps(out_payload, ensure_ascii=False, indent=2) + "\n"
        if new_txt != old_raw_txt:
            dst_fp.parent.mkdir(parents=True, exist_ok=True)
            tmp_fp = dst_fp.with_suffix(".json.tmp")
            tmp_fp.write_text(new_txt, encoding="utf-8")
            tmp_fp.replace(dst_fp)
            changed += 1
    return changed


def _sync_client_research_pool(client_lakes: List[Path], target_db_path: Path) -> int:
    if not target_db_path.is_file():
        return 0
    src_db = next((dl / "db" / "market_intelligence.db" for dl in client_lakes if (dl / "db" / "market_intelligence.db").is_file()), None)
    if src_db is None:
        return 0
    try:
        if src_db.resolve() == target_db_path.resolve():
            return 0
    except OSError:
        return 0

    import sqlite3

    inserted = 0
    try:
        src_uri = f"file:{src_db.resolve().as_posix()}?mode=ro"
        sconn = sqlite3.connect(src_uri, uri=True, timeout=2.0)
        try:
            has_rp = sconn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_pool'").fetchone()
            if not has_rp:
                return 0
            src_rows = sconn.execute("SELECT symbol, item_json FROM research_pool ORDER BY rowid").fetchall()
        finally:
            sconn.close()
        if not src_rows:
            return 0

        dconn = sqlite3.connect(str(target_db_path), timeout=3.0)
        try:
            has_dst_rp = dconn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_pool'").fetchone()
            if not has_dst_rp:
                return 0
            existing_syms = {str(r[0]) for r in dconn.execute("SELECT symbol FROM research_pool").fetchall()}
            to_insert = [
                (str(sym), sanitize_legacy_brand_text(str(item_json)))
                for sym, item_json in src_rows
                if str(sym) not in existing_syms
            ]
            if to_insert:
                with dconn:
                    dconn.executemany("INSERT OR IGNORE INTO research_pool(symbol, item_json) VALUES (?, ?)", to_insert)
                inserted = len(to_insert)
        finally:
            dconn.close()
    except Exception:
        return 0
    return inserted


def sync_local_client_user_skills(
    target_user_root: Optional[Path] = None,
    *,
    isolated: bool = False,
    account_user_id: str = "",
    account_username: str = "",
    target_data_lake: Optional[Path] = None,
    target_db_path: Optional[Path] = None,
) -> int:
    """Synchronize user-domain backtest skills, constructed artifacts, and research-pool additions
    from a local RoofTopInvestment client logged into the **same account** (strictly read-only on source,
    sanitizing legacy brand text on write, never fabricating uncollected strategies or factors).
    """
    dst_root = (target_user_root if target_user_root is not None else user_domain_root()).resolve()
    dst_root.mkdir(parents=True, exist_ok=True)
    dst_key = str(dst_root).lower() if sys.platform == "win32" else str(dst_root)
    explicit_env = bool(os.environ.get("ROOFTOP_LEGACY_CLIENT_SKILLS_USER_DIR", "").strip())
    account_tag = str(account_user_id or account_username or "same_account").strip()

    try:
        from . import skill_backtest
        is_removed_fn = skill_backtest.is_removed_legacy_skill
    except Exception:
        is_removed_fn = lambda _s: False  # noqa: E731

    changed_count = 0
    matched_any_client = False
    client_present_folders: set[str] = set()
    matched_client_lakes: List[Path] = []

    with _LOCK:
        for c_root in candidate_local_client_install_roots(isolated=isolated):
            if not _client_matches_logged_in_account(
                c_root,
                account_user_id=account_user_id,
                account_username=account_username,
                explicit_env_override=explicit_env,
            ):
                continue
            matched_any_client = True
            matched_client_lakes.extend(_client_data_lake_candidates(c_root))

            src_skill_roots = [c_root] if (explicit_env and not (c_root / CLIENT_SKILLS_REL_DIR / USER_SUBDIR).is_dir()) else [
                c_root / CLIENT_SKILLS_REL_DIR / USER_SUBDIR,
                c_root / "user_data" / "data_lake" / CLIENT_SKILLS_REL_DIR / USER_SUBDIR,
                c_root / "data_lake" / CLIENT_SKILLS_REL_DIR / USER_SUBDIR,
            ]
            for src_root in src_skill_roots:
                if not src_root.is_dir():
                    continue
                try:
                    rc_src = src_root.resolve()
                except OSError:
                    continue
                src_key = str(rc_src).lower() if sys.platform == "win32" else str(rc_src)
                if src_key == dst_key:
                    continue
                try:
                    children = sorted(rc_src.iterdir())
                except OSError:
                    continue
                for child in children:
                    if not child.is_dir() or child.name.startswith("."):
                        continue
                    if not ((child / SKILL_FILE).is_file() or (child / "manifest.json").is_file()):
                        continue
                    if is_removed_fn(child.name) or is_removed_fn(strip_domain_suffix(child.name)):
                        continue
                    dst_folder_name = ensure_domain_suffix(strip_domain_suffix(child.name), USER_DOMAIN)
                    client_present_folders.add(dst_folder_name)
                    dst_dir = dst_root / dst_folder_name

                    src_md = child / SKILL_FILE
                    dst_md = dst_dir / SKILL_FILE
                    needs_copy = not dst_md.is_file()
                    if not needs_copy and src_md.is_file():
                        try:
                            if src_md.stat().st_mtime > dst_md.stat().st_mtime + 0.5:
                                needs_copy = True
                        except OSError:
                            pass
                    if not needs_copy:
                        # Ensure `.skill_origin.json` marks same-account client linkage for future delete parity
                        om_fp = dst_dir / META_FILE
                        if om_fp.is_file():
                            try:
                                om_obj = json.loads(om_fp.read_text(encoding="utf-8"))
                                if (
                                    isinstance(om_obj, dict)
                                    and not om_obj.get("synced_from_client_account")
                                    and not om_obj.get("collected_by_user")
                                ):
                                    st_orig = om_fp.stat()
                                    om_obj["synced_from_client_account"] = account_tag
                                    om_fp.write_text(json.dumps(om_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                                    os.utime(om_fp, (st_orig.st_atime, st_orig.st_mtime))
                            except Exception:
                                pass
                        continue

                    try:
                        dst_dir.mkdir(parents=True, exist_ok=True)
                        for src_fp in child.rglob("*"):
                            rel = src_fp.relative_to(child)
                            if any(part in ("__pycache__",) for part in rel.parts):
                                continue
                            if src_fp.name in (".DS_Store",) or src_fp.name.endswith(".tmp") or src_fp.suffix.lower() == ".pyc":
                                continue
                            dst_fp = dst_dir / rel
                            if src_fp.is_dir():
                                dst_fp.mkdir(parents=True, exist_ok=True)
                                continue
                            ext = src_fp.suffix.lower()
                            if ext not in IMPORT_ALLOWED_EXT and src_fp.name not in (META_FILE, DOMAIN_META_FILE):
                                continue
                            dst_fp.parent.mkdir(parents=True, exist_ok=True)
                            src_stat = src_fp.stat()
                            if src_fp.name == META_FILE:
                                txt = sanitize_legacy_brand_text(src_fp.read_text(encoding="utf-8", errors="replace"))
                                try:
                                    om_data = json.loads(txt)
                                    if isinstance(om_data, dict):
                                        om_data["synced_from_client_account"] = account_tag
                                        txt = json.dumps(om_data, ensure_ascii=False, indent=2) + "\n"
                                except Exception:
                                    pass
                                dst_fp.write_text(txt, encoding="utf-8")
                            elif ext in _SANITIZABLE_TEXT_EXTS or src_fp.name == DOMAIN_META_FILE:
                                txt = src_fp.read_text(encoding="utf-8", errors="replace")
                                dst_fp.write_text(sanitize_legacy_brand_text(txt), encoding="utf-8")
                            else:
                                shutil.copy2(src_fp, dst_fp)
                            try:
                                os.utime(dst_fp, (src_stat.st_atime, src_stat.st_mtime))
                            except OSError:
                                pass
                        if not (dst_dir / META_FILE).is_file():
                            (dst_dir / META_FILE).write_text(
                                json.dumps({"synced_from_client_account": account_tag}, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8",
                            )
                        changed_count += 1
                    except OSError:
                        continue

        # Prune stale client-synced folders deleted in the client AND any previously auto-fabricated uncollected v1.0 baseline items
        for existing_child in list(dst_root.iterdir()):
            if not existing_child.is_dir() or existing_child.name.startswith("."):
                continue
            if matched_any_client and existing_child.name in client_present_folders:
                continue
            om_fp = existing_child / META_FILE
            om_obj: Dict[str, Any] = {}
            if om_fp.is_file():
                try:
                    loaded = json.loads(om_fp.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        om_obj = loaded
                except Exception:
                    om_obj = {}
            is_stale_client_sync = bool(
                matched_any_client
                and om_obj.get("synced_from_client_account")
                and not om_obj.get("collected_by_user")
            )
            # Clean up legacy auto-fabricated v1.0 factors/strategies that were never collected by the user
            is_legacy_autofabricated = bool(
                om_obj.get("origin") == "market_collected"
                and om_obj.get("collected_version") == "v1.0"
                and om_obj.get("user_modified") is False
                and existing_child.name.startswith("classic-factor-")
                and not om_obj.get("collected_by_user")
                and (not matched_any_client or existing_child.name not in client_present_folders)
            )
            if is_stale_client_sync or is_legacy_autofabricated:
                shutil.rmtree(existing_child, ignore_errors=True)
                changed_count += 1

        if matched_any_client and matched_client_lakes:
            if target_data_lake is not None:
                changed_count += _sync_client_constructed_artifacts(matched_client_lakes, target_data_lake, dst_root)
            if target_db_path is not None:
                changed_count += _sync_client_research_pool(matched_client_lakes, target_db_path)

        sanitize_skill_tree_in_place(dst_root)
    if changed_count > 0:
        _notify_index_changed()
    return changed_count

