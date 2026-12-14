#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""L2 zero-dependency operator for `skills/infra/rooftop-lab-tutorial/`.

Supports listing chapters, printing a single chapter by number/id/filename,
and keyword searching across all heterogeneous tutorial chapters on Windows & macOS.

CLI Usage:
    python skills/infra/rooftop-lab-tutorial/operators/tutorial_helper.py list [--json]
    python skills/infra/rooftop-lab-tutorial/operators/tutorial_helper.py show 02 [--json]
    python skills/infra/rooftop-lab-tutorial/operators/tutorial_helper.py search --query "收藏并使用" [--json]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional


SKILL_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = SKILL_ROOT / "manifest.json"


def _configure_utf8_stdio() -> None:
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def resolve_skill_root(skill_dir: Optional[Path | str] = None) -> Path:
    if skill_dir is None:
        return SKILL_ROOT
    return Path(skill_dir).resolve()


def load_manifest(skill_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    root = resolve_skill_root(skill_dir)
    manifest_fp = root / "manifest.json"
    if not manifest_fp.is_file():
        raise FileNotFoundError(f"Tutorial manifest not found: {manifest_fp}")
    data = json.loads(manifest_fp.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid manifest JSON object in {manifest_fp}")
    return data


def list_chapters(skill_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    root = resolve_skill_root(skill_dir)
    manifest = load_manifest(root)
    chapters_out: List[Dict[str, Any]] = []
    for ch in manifest.get("chapters") or []:
        if not isinstance(ch, dict):
            continue
        rel_file = str(ch.get("file") or "").strip()
        abs_file = (root / rel_file).resolve() if rel_file else None
        exists = bool(abs_file and abs_file.is_file() and abs_file.is_relative_to(root))
        chapters_out.append({
            "number": int(ch.get("number") or 0),
            "id": str(ch.get("id") or ""),
            "title": str(ch.get("title") or ""),
            "file": rel_file,
            "summary": str(ch.get("summary") or ""),
            "keywords": list(ch.get("keywords") or []),
            "exists": exists,
            "path": abs_file.as_posix() if (abs_file and exists) else "",
        })
    return {
        "ok": True,
        "skill_id": str(manifest.get("id") or "rooftop-lab-tutorial"),
        "name": str(manifest.get("name") or "RoofTop Lab 章节化交互教程"),
        "domain": str(manifest.get("domain") or "infra"),
        "skill_type": str(manifest.get("skill_type") or "heterogeneous_tutorial"),
        "chapter_count": len(chapters_out),
        "chapters": chapters_out,
    }


def _match_chapter(chapters: List[Dict[str, Any]], ref: str) -> Optional[Dict[str, Any]]:
    query = str(ref or "").strip()
    if not query:
        return None
    q_low = query.lower().replace("\\", "/")
    q_stem = Path(q_low).stem

    # 1. Match by integer chapter number ("1", "01", "ch1", "chapter-2")
    num_match = re.fullmatch(r"(?:ch(?:apter)?[-_ ]*)?0*(\d+)", q_low)
    if num_match:
        target_num = int(num_match.group(1))
        for ch in chapters:
            if int(ch.get("number") or -1) == target_num:
                return ch

    # 2. Exact match by id, relative file path, or filename stem
    for ch in chapters:
        cid = str(ch.get("id") or "").lower()
        cfile = str(ch.get("file") or "").lower().replace("\\", "/")
        cstem = Path(cfile).stem
        if q_low in (cid, cfile, cstem) or q_stem in (cid, cstem):
            return ch

    # 3. Prefix or substring match against id / title
    for ch in chapters:
        cid = str(ch.get("id") or "").lower()
        ctitle = str(ch.get("title") or "").lower()
        if cid.startswith(q_low) or q_low in cid or q_low in ctitle:
            return ch
    return None


def show_chapter(chapter_ref: str, skill_dir: Optional[Path | str] = None) -> Dict[str, Any]:
    root = resolve_skill_root(skill_dir)
    listing = list_chapters(root)
    chapters = listing["chapters"]
    matched = _match_chapter(chapters, chapter_ref)
    if matched is None:
        available = [f"{c['number']:02d}:{c['id']}" for c in chapters]
        raise ValueError(
            f"未找到教程章节 '{chapter_ref}'。可选章节: {', '.join(available)}"
        )
    rel_file = matched["file"]
    abs_fp = (root / rel_file).resolve()
    if not abs_fp.is_relative_to(root) or not abs_fp.is_file():
        raise FileNotFoundError(f"章节文件不存在: {rel_file}")
    content = abs_fp.read_text(encoding="utf-8")
    return {
        "ok": True,
        "skill_id": listing["skill_id"],
        "chapter": matched,
        "content": content,
    }


def _tokenize_query(query: str) -> List[str]:
    cleaned = str(query or "").strip().lower()
    if not cleaned:
        return []
    tokens = [t for t in re.split(r"[\s,，;；/|]+", cleaned) if t]
    if cleaned not in tokens:
        tokens.insert(0, cleaned)
    return tokens


def search_chapters(
    query: str,
    *,
    limit: int = 5,
    skill_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    root = resolve_skill_root(skill_dir)
    listing = list_chapters(root)
    tokens = _tokenize_query(query)
    if not tokens:
        return {
            "ok": True,
            "skill_id": listing["skill_id"],
            "query": "",
            "hit_count": 0,
            "results": [],
        }

    results: List[Dict[str, Any]] = []
    for ch in listing["chapters"]:
        rel_file = ch["file"]
        abs_fp = (root / rel_file).resolve()
        body = abs_fp.read_text(encoding="utf-8") if (abs_fp.is_file() and abs_fp.is_relative_to(root)) else ""
        title_low = ch["title"].lower()
        summary_low = ch["summary"].lower()
        kw_low = " ".join(str(k).lower() for k in ch.get("keywords") or [])
        body_low = body.lower()

        score = 0
        matched_terms: List[str] = []
        for tok in tokens:
            tok_hits = 0
            if tok in title_low:
                score += 12
                tok_hits += 1
            if tok in kw_low:
                score += 10
                tok_hits += 1
            if tok in summary_low:
                score += 6
                tok_hits += 1
            body_cnt = body_low.count(tok)
            if body_cnt > 0:
                score += min(body_cnt * 2, 14)
                tok_hits += body_cnt
            if tok_hits > 0 and tok not in matched_terms:
                matched_terms.append(tok)

        if score <= 0:
            continue

        snippets: List[str] = []
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            low_line = stripped.lower()
            if any(tok in low_line for tok in tokens):
                snippets.append(stripped[:200])
                if len(snippets) >= 3:
                    break

        results.append({
            "number": ch["number"],
            "id": ch["id"],
            "title": ch["title"],
            "file": ch["file"],
            "path": ch["path"],
            "summary": ch["summary"],
            "score": score,
            "matched_terms": matched_terms,
            "snippets": snippets,
        })

    results.sort(key=lambda item: (-int(item["score"]), int(item["number"])))
    capped = results[: max(1, int(limit or 5))]
    return {
        "ok": True,
        "skill_id": listing["skill_id"],
        "query": str(query or "").strip(),
        "hit_count": len(capped),
        "total_matches": len(results),
        "results": capped,
    }


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tutorial_helper",
        description="RoofTop Lab chaptered heterogeneous tutorial operator (list / show / search).",
    )
    parser.add_argument("--json", dest="as_json", action="store_true", help="Output structured JSON.")
    parser.add_argument("--skill-dir", default=None, help="Optional override path to rooftop-lab-tutorial directory.")

    sub = parser.add_subparsers(dest="command")

    p_list = sub.add_parser("list", help="List all tutorial chapters.")
    p_list.add_argument("--json", dest="sub_json", action="store_true", help="Output structured JSON.")

    p_show = sub.add_parser("show", help="Show a tutorial chapter by number, id, or file path.")
    p_show.add_argument("chapter", nargs="?", default="", help="Chapter number (1..6), id, or relative path.")
    p_show.add_argument("--chapter", dest="chapter_flag", default="", help="Chapter number or id.")
    p_show.add_argument("--json", dest="sub_json", action="store_true", help="Output structured JSON.")

    p_search = sub.add_parser("search", help="Keyword search across all tutorial chapters.")
    p_search.add_argument("query_pos", nargs="?", default="", help="Search keyword(s).")
    p_search.add_argument("--query", "-q", dest="query_flag", default="", help="Search keyword(s).")
    p_search.add_argument("--limit", type=int, default=5, help="Max matching chapters to return.")
    p_search.add_argument("--json", dest="sub_json", action="store_true", help="Output structured JSON.")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _configure_utf8_stdio()
    parser = _build_arg_parser()
    args = parser.parse_args(argv)
    as_json = bool(getattr(args, "as_json", False) or getattr(args, "sub_json", False))
    cmd = args.command or "list"

    try:
        if cmd == "list":
            payload = list_chapters(args.skill_dir)
            if as_json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(f"# {payload['name']} ({payload['chapter_count']} 章)")
                for ch in payload["chapters"]:
                    print(f"  [{ch['number']:02d}] {ch['id']} — {ch['title']} ({ch['file']})")
                    print(f"       {ch['summary']}")
            return 0

        if cmd == "show":
            target = (args.chapter_flag or args.chapter or "").strip()
            if not target:
                raise ValueError("请指定要查看的章节编号或 ID，例如: show 01")
            payload = show_chapter(target, args.skill_dir)
            if as_json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(payload["content"])
            return 0

        if cmd == "search":
            q = (args.query_flag or args.query_pos or "").strip()
            if not q:
                raise ValueError("请通过 --query 提供检索关键词，例如: search --query 调仓")
            payload = search_chapters(q, limit=args.limit, skill_dir=args.skill_dir)
            if as_json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(f"检索 '{payload['query']}' 命中 {payload['hit_count']} 章：")
                for item in payload["results"]:
                    print(f"  [{item['number']:02d}] {item['title']} ({item['file']}) [score={item['score']}]")
                    for snip in item["snippets"]:
                        print(f"       - {snip}")
            return 0

        parser.print_help()
        return 1
    except Exception as exc:
        if as_json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
