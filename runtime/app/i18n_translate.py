"""Bilingual (ZH -> EN) localization & cached translation for Event Prediction Graphs & Multi-Role Simulations.

Preserves original Chinese news/research-report/video source excerpts (`source`, `SOURCE`, `claim`, `seed.sources`)
verbatim while translating synthesized graph titles, analytical nodes, edges, role turns, and simulation conclusions
into natural English with persistent SHA-256 disk caching.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import re
import threading
from typing import Any

from . import db

_CACHE_LOCK = threading.Lock()
_HAS_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

_STATIC_GLOSSARY: dict[str, str] = {
    "事实": "Fact",
    "假设": "Hypothesis",
    "观点": "Opinion",
    "研究节点": "Research Node",
    "已归档信源（新闻/研报/UP主视频）": "Archived Source (News / Report / Video)",
    "信息源（新闻/研报/视频）": "Source (News / Report / Video)",
    "原文证据摘录": "Source Excerpt",
    "原文摘录": "Source Excerpt",
    "引用资料": "Cites Source",
    "博弈回应": "Responds To",
    "汇总推演": "Synthesizes",
    "方向预测": "Direction Forecast",
    "核心因果驱动": "Core Causal Driver",
    "条件触发分支": "Conditional Trigger Branch",
    "多维组合终局": "Multi-Dim Final Outcome",
    "演进阶段 / 事件": "Stage / Event",
    "核心事件": "Core Event",
    "核心驱动因子": "Key Driver",
    "条件组合触发分支": "Conditional Trigger Branch",
    "分支推演结局": "Branch Outcome",
    "多维组合终局与预测": "Multi-Dim Final Forecast",
    "角色博弈发言": "Role Simulation Turn",
    "推演汇总章节": "Simulation Summary Section",
    "预测基线": "Forecast Baseline",
    "分阶段预测": "Phased Forecast",
    "看多": "Bullish",
    "看空": "Bearish",
    "中性": "Neutral",
    "取决于条件": "Conditional",
    "上涨": "Up",
    "下跌": "Down",
    "横盘": "Flat",
    "美国行政当局": "US Administration",
    "美国民主党": "US Democrats",
    "美国共和党": "US Republicans",
    "美联储": "Federal Reserve",
    "美股多头机构": "US Equity Bulls",
    "美股空头机构": "US Equity Bears",
    "A股平准与国家队": "A-Share Stabilization / National Team",
    "A股机构多头": "A-Share Institutional Bulls",
    "A股机构空头": "A-Share Institutional Bears",
    "A股散户多头": "A-Share Retail Bulls",
    "A股散户空头": "A-Share Retail Bears",
    "核心影响维度一": "Impact Dimension 1",
    "核心影响维度二": "Impact Dimension 2",
    "核心影响维度三": "Impact Dimension 3",
    "关联资产与指标映射": "Related Assets & Indicators",
    "上下游与跨市场传导": "Upstream / Cross-Market Transmission",
    "首发原价期": "Launch MSRP",
    "全网史低谷底": "Record Low",
    "HBM挤占显存": "HBM Squeeze",
    "珍珠币点火": "PRL Ignition",
    "云机房扫货": "Cloud Sweep",
    "当前实盘锚点": "Live Anchor",
    "双11见顶窗": "11.11 Peak",
    "算力分水岭": "Hashrate Pivot",
    "节后矿潮检验": "Post-CNY Check",
    "Super发布窗": "Super Launch",
    "一年期终局": "1Y Endgame",
    "10-27实盘": "10-27 Live",
    "26-10中": "Mid 26-10",
    "100%加权": "100% Weighted",
    "概率加权期望均值曲线 (Expected)": "Probability-Weighted Expected Mean Curve (Expected)",
}

_RESIDUAL_CJK_SUBS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"情景概率\s*(\d+(?:\.\d+)?)%"), r"Scenario Prob. \1%"),
    (re.compile(r"分支概率\s*(\d+(?:\.\d+)?)%"), r"Branch Prob. \1%"),
    (re.compile(r"(\d+(?:\.\d+)?%)\s*加权"), r"\1 Weighted"),
    (re.compile(r"10-27\s*实盘"), "10-27 Live"),
    (re.compile(r"26-10\s*中"), "Mid 26-10"),
    (re.compile(r"全网"), " network-wide "),
    (re.compile(r"刚性"), " inelastic "),
    (re.compile(r"狂暴"), " parabolic "),
    (re.compile(r"共振"), " resonant "),
    (re.compile(r"底层"), " foundational "),
    (re.compile(r"实名"), " real-name "),
    (re.compile(r"original\s*实\s*name", re.IGNORECASE), "original real-name"),
)


def _post_clean_en_text(text: str) -> str:
    if not text:
        return text
    out = str(text)
    for pat, rep in _RESIDUAL_CJK_SUBS:
        out = pat.sub(rep, out)
    out = (
        out.replace("：", ": ")
        .replace("（", " (")
        .replace("）", ")")
        .replace("，", ", ")
        .replace("；", "; ")
        .replace("、", ", ")
    )
    out = re.sub(r"[ \t]{2,}", " ", out).strip()
    return out


def _cache_path() -> Path:
    return Path(db.DATA_LAKE) / "cache" / "en_graph_translations.json"


def _load_cache() -> dict[str, str]:
    fp = _cache_path()
    if not fp.is_file():
        return {}
    try:
        data = json.loads(fp.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_cache(cache: dict[str, str]) -> None:
    fp = _cache_path()
    try:
        fp.parent.mkdir(parents=True, exist_ok=True)
        tmp = fp.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(fp)
    except Exception:
        pass


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def translate_texts_to_en(texts: list[str], *, allow_remote: bool = True) -> dict[str, str]:
    """Translate a list of unique Chinese strings to English with SHA-256 persistent caching."""
    result: dict[str, str] = {}
    pending: list[str] = []
    seen: set[str] = set()

    with _CACHE_LOCK:
        cache = _load_cache()

    for raw in texts:
        s = str(raw or "")
        if not s or s in seen:
            continue
        seen.add(s)
        if not _HAS_CJK_RE.search(s):
            result[s] = s
            continue
        if s in _STATIC_GLOSSARY:
            result[s] = _STATIC_GLOSSARY[s]
            continue
        key = _digest(s)
        if key in cache and cache[key]:
            result[s] = cache[key]
            continue
        pending.append(s)

    if pending and allow_remote and os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") != "1":
        try:
            from . import data_backend_client as backend
            if backend.remote_models():
                for i in range(0, len(pending), 8):
                    chunk = pending[i : i + 8]
                    numbered = {str(idx): val for idx, val in enumerate(chunk)}
                    prompt = (
                        "Translate every Chinese value in the JSON object below into concise, accurate financial/technical English. "
                        "Keep tickers, numbers, percentages, dates, and proper abbreviations (e.g. RTX 5080, PRL, ETF, PoUW) intact. "
                        "Return ONLY a valid JSON object mapping the same string keys to their English translations.\n\n"
                        + json.dumps(numbered, ensure_ascii=False)
                    )
                    res = backend.invoke(
                        "chat",
                        [{"role": "user", "content": prompt}],
                        model_ids=["creator-analysis-deepseek", "default-deepseek-flash"],
                        reasoning_effort="off",
                        thinking={"type": "disabled"},
                    )
                    content = str(res.get("content") or res.get("output") or "").strip()
                    m = re.search(r"\{[\s\S]*\}", content)
                    if m:
                        parsed = json.loads(m.group(0))
                        if isinstance(parsed, dict):
                            with _CACHE_LOCK:
                                cache = _load_cache()
                                for idx_str, val in enumerate(chunk):
                                    tr_val = parsed.get(str(idx_str))
                                    if isinstance(tr_val, str) and tr_val.strip():
                                        clean_tr = tr_val.strip()
                                        result[val] = clean_tr
                                        cache[_digest(val)] = clean_tr
                                _save_cache(cache)
        except Exception:
            pass

    for s in pending:
        if s not in result:
            out = s
            for zh_k, en_v in _STATIC_GLOSSARY.items():
                if zh_k in out:
                    out = out.replace(zh_k, en_v)
            result[s] = out
    for k_raw, v_tr in list(result.items()):
        if isinstance(v_tr, str):
            result[k_raw] = _post_clean_en_text(v_tr)
    return result


_PROPS_TR_KEYS = (
    "probability_weight",
    "stage_tag",
    "factor_group",
    "trigger",
    "invalidation",
    "horizon",
    "summary",
    "body",
    "title",
    "direction",
    "role_name",
    "stance",
)


def _collect_props_strings(props: dict, bag: list[str]) -> None:
    if not isinstance(props, dict):
        return
    for key in _PROPS_TR_KEYS:
        val = props.get(key)
        if isinstance(val, str) and _HAS_CJK_RE.search(val):
            bag.append(val)
    impacts = props.get("market_impacts")
    if isinstance(impacts, dict):
        for k, v in impacts.items():
            if isinstance(k, str) and _HAS_CJK_RE.search(k):
                bag.append(k)
            if isinstance(v, str) and _HAS_CJK_RE.search(v):
                bag.append(v)


def _apply_props_translations(props: dict, tr_map: dict[str, str]) -> dict:
    if not isinstance(props, dict):
        return props
    out = dict(props)
    for key in _PROPS_TR_KEYS:
        val = out.get(key)
        if isinstance(val, str):
            out[key] = _post_clean_en_text(tr_map.get(val, val))
    impacts = out.get("market_impacts")
    if isinstance(impacts, dict):
        out["market_impacts"] = {
            _post_clean_en_text(tr_map.get(str(k), str(k))): (
                _post_clean_en_text(tr_map.get(str(v), str(v))) if isinstance(v, str) else v
            )
            for k, v in impacts.items()
        }
    return out


def localize_event_graph_list(graphs: list[dict], lang: str = "zh") -> list[dict]:
    if str(lang or "zh").lower() != "en":
        return graphs
    bag: list[str] = []
    for g in graphs:
        for k in ("title", "summary", "question", "topic"):
            v = g.get(k)
            if isinstance(v, str) and _HAS_CJK_RE.search(v):
                bag.append(v)
    tr = translate_texts_to_en(bag)
    out: list[dict] = []
    for g in graphs:
        item = dict(g)
        for k in ("title", "summary", "question", "topic"):
            v = item.get(k)
            if isinstance(v, str) and v in tr:
                item[k] = tr[v]
        out.append(item)
    return out


def localize_event_graph_detail(payload: dict, lang: str = "zh") -> dict:
    if str(lang or "zh").lower() != "en" or not isinstance(payload, dict):
        return payload
    out = copy.deepcopy(payload)
    bag: list[str] = []
    graph = out.get("graph") or {}
    if isinstance(graph, dict):
        for k in ("title", "summary", "question", "topic"):
            v = graph.get(k)
            if isinstance(v, str) and _HAS_CJK_RE.search(v):
                bag.append(v)
        for map_k in ("theater_labels", "impact_labels"):
            m = graph.get(map_k)
            if isinstance(m, dict):
                for v in m.values():
                    if isinstance(v, str) and _HAS_CJK_RE.search(v):
                        bag.append(v)
        pc = graph.get("price_curve")
        if isinstance(pc, dict):
            for k in ("title", "subtitle", "asset_name", "unit", "y_label"):
                v = pc.get(k)
                if isinstance(v, str) and _HAS_CJK_RE.search(v):
                    bag.append(v)
            for sc in (pc.get("scenarios") or []):
                if isinstance(sc, dict):
                    for sk in ("label", "name", "summary", "trigger"):
                        v = sc.get(sk)
                        if isinstance(v, str) and _HAS_CJK_RE.search(v):
                            bag.append(v)

        pcs = graph.get("price_curves")
        if isinstance(pcs, dict):
            for k in ("title", "subtitle"):
                v = pcs.get(k)
                if isinstance(v, str) and _HAS_CJK_RE.search(v):
                    bag.append(v)
            for ts_item in (pcs.get("timestamps") or []):
                if isinstance(ts_item, dict):
                    for tk in ("label", "stage"):
                        v = ts_item.get(tk)
                        if isinstance(v, str) and _HAS_CJK_RE.search(v):
                            bag.append(v)
            for m_item in (pcs.get("metrics") or []):
                if isinstance(m_item, dict):
                    for mk in ("label", "name", "title", "stage_judgement", "msrp_label", "sell_band_label"):
                        v = m_item.get(mk)
                        if isinstance(v, str) and _HAS_CJK_RE.search(v):
                            bag.append(v)
                    for s_item in [*(m_item.get("series") or []), *([m_item["expected"]] if isinstance(m_item.get("expected"), dict) else [])]:
                        if isinstance(s_item, dict):
                            for sk in ("name", "prob"):
                                v = s_item.get(sk)
                                if isinstance(v, str) and _HAS_CJK_RE.search(v):
                                    bag.append(v)

    nodes = out.get("nodes") or []
    for n in nodes:
        if not isinstance(n, dict):
            continue
        ntype = str(n.get("node_type") or "")
        fo = n.get("fact_opinion")
        if isinstance(fo, str) and _HAS_CJK_RE.search(fo):
            bag.append(fo)
        lbl = n.get("label")
        if isinstance(lbl, str) and _HAS_CJK_RE.search(lbl):
            bag.append(lbl)
        # Keep original Chinese news / research reports / DB source body excerpts (`source`, `SOURCE`, `claim` content) intact!
        if ntype in ("source", "SOURCE", "claim"):
            continue
        cnt = n.get("content")
        if isinstance(cnt, str) and _HAS_CJK_RE.search(cnt):
            bag.append(cnt)
        if n.get("properties_json"):
            try:
                _collect_props_strings(json.loads(n["properties_json"]), bag)
            except Exception:
                pass

    edges = out.get("edges") or []
    for e in edges:
        if isinstance(e, dict):
            rt = e.get("relation_type")
            if isinstance(rt, str) and _HAS_CJK_RE.search(rt):
                bag.append(rt)

    tr = translate_texts_to_en(bag)

    if isinstance(graph, dict):
        for k in ("title", "summary", "question", "topic"):
            if isinstance(graph.get(k), str) and graph[k] in tr:
                graph[k] = tr[graph[k]]
        for map_k in ("theater_labels", "impact_labels"):
            m = graph.get(map_k)
            if isinstance(m, dict):
                for mk, mv in list(m.items()):
                    if isinstance(mv, str) and mv in tr:
                        m[mk] = tr[mv]
        pc = graph.get("price_curve")
        if isinstance(pc, dict):
            for k in ("title", "subtitle", "asset_name", "unit", "y_label"):
                if isinstance(pc.get(k), str) and pc[k] in tr:
                    pc[k] = tr[pc[k]]
            for sc in (pc.get("scenarios") or []):
                if isinstance(sc, dict):
                    for sk in ("label", "name", "summary", "trigger"):
                        if isinstance(sc.get(sk), str) and sc[sk] in tr:
                            sc[sk] = tr[sc[sk]]

        pcs = graph.get("price_curves")
        if isinstance(pcs, dict):
            for k in ("title", "subtitle"):
                if isinstance(pcs.get(k), str):
                    pcs[k] = _post_clean_en_text(tr.get(pcs[k], pcs[k]))
            for ts_item in (pcs.get("timestamps") or []):
                if isinstance(ts_item, dict):
                    for tk in ("label", "stage"):
                        if isinstance(ts_item.get(tk), str):
                            ts_item[tk] = _post_clean_en_text(tr.get(ts_item[tk], ts_item[tk]))
            for m_item in (pcs.get("metrics") or []):
                if isinstance(m_item, dict):
                    for mk in ("label", "name", "title", "stage_judgement", "msrp_label", "sell_band_label"):
                        if isinstance(m_item.get(mk), str):
                            m_item[mk] = _post_clean_en_text(tr.get(m_item[mk], m_item[mk]))
                    for s_item in [*(m_item.get("series") or []), *([m_item["expected"]] if isinstance(m_item.get("expected"), dict) else [])]:
                        if isinstance(s_item, dict):
                            for sk in ("name", "prob"):
                                if isinstance(s_item.get(sk), str):
                                    s_item[sk] = _post_clean_en_text(tr.get(s_item[sk], s_item[sk]))

    for n in nodes:
        if not isinstance(n, dict):
            continue
        if isinstance(n.get("fact_opinion"), str):
            n["fact_opinion"] = _post_clean_en_text(tr.get(n["fact_opinion"], n["fact_opinion"]))
        if isinstance(n.get("label"), str):
            n["label"] = _post_clean_en_text(tr.get(n["label"], n["label"]))
        if str(n.get("node_type") or "") in ("source", "SOURCE", "claim"):
            continue
        if isinstance(n.get("content"), str):
            n["content"] = _post_clean_en_text(tr.get(n["content"], n["content"]))
        if n.get("properties_json"):
            try:
                props = json.loads(n["properties_json"])
                n["properties_json"] = json.dumps(_apply_props_translations(props, tr), ensure_ascii=False)
            except Exception:
                pass

    for e in edges:
        if isinstance(e, dict) and isinstance(e.get("relation_type"), str) and e["relation_type"] in tr:
            e["relation_type"] = tr[e["relation_type"]]

    return out


def localize_event_simulation(payload: Any, lang: str = "zh") -> Any:
    if str(lang or "zh").lower() != "en" or not isinstance(payload, dict):
        return payload
    out = copy.deepcopy(payload)
    bag: list[str] = []

    def _collect_run(run: dict) -> None:
        if not isinstance(run, dict):
            return
        if isinstance(run.get("graph_title"), str) and _HAS_CJK_RE.search(run["graph_title"]):
            bag.append(run["graph_title"])
        seed = run.get("seed")
        if isinstance(seed, dict) and isinstance(seed.get("title"), str) and _HAS_CJK_RE.search(seed["title"]):
            bag.append(seed["title"])
        for t in (run.get("turns") or []):
            if not isinstance(t, dict):
                continue
            if isinstance(t.get("role_name"), str) and _HAS_CJK_RE.search(t["role_name"]):
                bag.append(t["role_name"])
            o = t.get("output") or {}
            if isinstance(o, dict):
                for ok in ("action", "rationale", "invalidation"):
                    if isinstance(o.get(ok), str) and _HAS_CJK_RE.search(o[ok]):
                        bag.append(o[ok])
                for g_item in (o.get("evidence_gaps") or []):
                    if isinstance(g_item, str) and _HAS_CJK_RE.search(g_item):
                        bag.append(g_item)
        rep = run.get("report")
        if isinstance(rep, dict):
            if isinstance(rep.get("summary"), str) and _HAS_CJK_RE.search(rep["summary"]):
                bag.append(rep["summary"])
            for sec in (rep.get("sections") or []):
                if isinstance(sec, dict):
                    for sk in ("title", "text"):
                        if isinstance(sec.get(sk), str) and _HAS_CJK_RE.search(sec[sk]):
                            bag.append(sec[sk])

    for r in (out.get("roles") or []):
        if isinstance(r, dict):
            for rk in ("name", "objective", "mandate"):
                if isinstance(r.get(rk), str) and _HAS_CJK_RE.search(r[rk]):
                    bag.append(r[rk])
    if "runs" in out and isinstance(out["runs"], list):
        for r in out["runs"]:
            _collect_run(r)
    else:
        _collect_run(out)

    tr = translate_texts_to_en(bag)

    def _apply_run(run: dict) -> None:
        if not isinstance(run, dict):
            return
        if isinstance(run.get("graph_title"), str) and run["graph_title"] in tr:
            run["graph_title"] = tr[run["graph_title"]]
        seed = run.get("seed")
        if isinstance(seed, dict) and isinstance(seed.get("title"), str) and seed["title"] in tr:
            seed["title"] = tr[seed["title"]]
        for t in (run.get("turns") or []):
            if not isinstance(t, dict):
                continue
            if isinstance(t.get("role_name"), str) and t["role_name"] in tr:
                t["role_name"] = tr[t["role_name"]]
            o = t.get("output") or {}
            if isinstance(o, dict):
                for ok in ("action", "rationale", "invalidation"):
                    if isinstance(o.get(ok), str) and o[ok] in tr:
                        o[ok] = tr[o[ok]]
                if isinstance(o.get("evidence_gaps"), list):
                    o["evidence_gaps"] = [tr.get(g_item, g_item) for g_item in o["evidence_gaps"]]
        rep = run.get("report")
        if isinstance(rep, dict):
            if isinstance(rep.get("summary"), str) and rep["summary"] in tr:
                rep["summary"] = tr[rep["summary"]]
            for sec in (rep.get("sections") or []):
                if isinstance(sec, dict):
                    for sk in ("title", "text"):
                        if isinstance(sec.get(sk), str) and sec[sk] in tr:
                            sec[sk] = tr[sec[sk]]

    for r in (out.get("roles") or []):
        if isinstance(r, dict):
            for rk in ("name", "objective", "mandate"):
                if isinstance(r.get(rk), str) and r[rk] in tr:
                    r[rk] = tr[r[rk]]
    if "runs" in out and isinstance(out["runs"], list):
        for r in out["runs"]:
            _apply_run(r)
    else:
        _apply_run(out)
    return out
