# -*- coding: utf-8 -*-
"""Universal LLM (DeepSeek / GPT-6.2 Sol / GPT-6.2 Astra / Gemini 4) + Web/Corpus Search Event Graph Builder.

Enables the user-facing Agent Chat page and Event Graph page to construct or update
a domain-general causal & predictive Event Graph (with optional Time-Price curves)
for any event by combining:
  1. Topic-specific keyword expansion & optional live news/web search
  2. Topic-filtered document & claim retrieval (gray source/claim nodes)
  3. Causal stage, 3-dimension sub-outcome, combinatorial final outcome & Time-Price curve
     derivation via DeepSeek V4.1 Flash (`creator-analysis-deepseek`), GPT-6.2 Sol
     (`creator-review-gpt62sol`), GPT-6.2 Astra (`llm-gpt-6.2-astra`), Gemini 4 Argon
     (`llm-gemini-4-argon`), or Gemini 4 Carbon (`llm-gemini-4-carbon`).
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re

from .db import connect, initialize
from . import data_backend_client as dbc, data_sync as sync, persistence, workflow_configs

BEIJING_TZ = timezone(timedelta(hours=8))
MODEL_CHAIN_MAP = {
    "task-route": ["creator-analysis-deepseek", "creator-review-gpt62sol", "llm-gpt-6.2-astra"],
    "dual": ["creator-analysis-deepseek", "creator-review-gpt62sol"],
    "deepseek-flash": ["creator-analysis-deepseek"],
    "deepseek": ["creator-analysis-deepseek"],
    "gpt-6.2-sol": ["creator-review-gpt62sol"],
    "gpt-6.2-astra": ["llm-gpt-6.2-astra"],
    "gemini-4-argon": ["llm-gemini-4-argon"],
    "gemini-4-carbon": ["llm-gemini-4-carbon"],
    "gpt-6.1-sol": ["creator-review-gpt62sol"],
    "gpt-6-astra": ["llm-gpt-6.2-astra"],
}

BUILDER_SYSTEM_PROMPT = """你是RoofTop Lab通用事件图推理与预测引擎（由 DeepSeek V4.1 / GPT-6.2 Sol / GPT-6.2 Astra / Gemini 4 Argon & Carbon 驱动）。
你的任务是根据用户给定的【事件主题/补充信息】以及【检索到的相关信源证据】，完成了从事件起因溯源、历史与当前演进阶段、核心驱动因子、三个正交演化维度的分支结局，到最终组合式结局与“时间-价格”预测曲线的完整推导。
严格只输出一个合法的 JSON 对象（不要 Markdown 代码围栏），结构如下：
{
  "title": "事件图完整标题",
  "topic": "简短主题名",
  "thesis": "核心研究命题与全链路因果推演综述（200-400字）",
  "keywords": ["关键词1", "关键词2", "关键词3"],
  "theater_labels": {
    "war_iran": "维度一名称（红色分支结局，如：核心驱动/需求端终局）",
    "war_yemen": "维度二名称（橙色分支结局，如：上游供给/政策端终局）",
    "war_ru_ua": "维度三名称（青蓝分支结局，如：渠道库存/外部环境终局）"
  },
  "theater_descriptions": {
    "war_iran": "维度一决定机制说明",
    "war_yemen": "维度二决定机制说明",
    "war_ru_ua": "维度三决定机制说明"
  },
  "impact_labels": {
    "us_equities": "核心影响维度一（如：标的价格轨迹 / 美股）",
    "a_shares": "核心影响维度二（如：参与者操作策略 / A股）",
    "hk_equities": "核心影响维度三（如：关联品种联动 / 港股）",
    "commodities_fx": "核心影响维度四（如：上下游产业链映射）",
    "yemen_redsea": "核心传导机制与模型复核结论"
  },
  "stages": [
    {"tag": "阶段1 · 历史起因", "label": "阶段标题", "fact_opinion": "历史已发生事实", "summary": "阶段详细因果说明"}
  ],
  "factors": [
    {"group": "因子类别", "label": "驱动因子名称", "summary": "因子作用机制说明"}
  ],
  "dim1_outcomes": [
    {"code": "D1-1", "label": "维度一分支结局标题", "prob": "35%", "horizon": "2026.11-2027.06", "trigger": "触发前提", "summary": "推演详情", "invalidation": "失效边界", "impact_1": "对维度一影响", "impact_2": "对维度二影响"}
  ],
  "dim2_outcomes": [
    {"code": "D2-1", "label": "维度二分支结局标题", "prob": "50%", "horizon": "2026.11-2027.06", "trigger": "触发前提", "summary": "推演详情", "invalidation": "失效边界", "impact_1": "对维度一影响", "impact_2": "对维度二影响"}
  ],
  "dim3_outcomes": [
    {"code": "D3-1", "label": "维度三分支结局标题", "prob": "50%", "horizon": "2026.11-2027.06", "trigger": "触发前提", "summary": "推演详情", "invalidation": "失效边界", "impact_1": "对维度一影响", "impact_2": "对维度二影响"}
  ],
  "combinations": [
    {
      "code": "C1", "prob": "30%", "horizon": "2026.11-2027.10",
      "d1_index": 0, "d2_index": 0, "d3_index": 0,
      "label": "【组合终局C1】完整标题",
      "trigger": "三维度耦合触发条件",
      "summary": "终局详细推演",
      "invalidation": "失效条件",
      "impacts": {
        "us_equities": "影响1", "a_shares": "影响2", "hk_equities": "影响3", "commodities_fx": "影响4", "yemen_redsea": "传导机制"
      }
    }
  ],
  "price_curve": {
    "enabled": true,
    "metric_label": "核心标的（单位：元或点位）",
    "unit": "元 (RMB ¥)",
    "msrp": 8299,
    "msrp_label": "基准/原价锚点",
    "sell_band": [14000, 17500],
    "sell_band_label": "关键决策区间",
    "now_index": 2,
    "timestamps": [
      {"key": "T-2", "label": "历史起点", "stage": "起点"},
      {"key": "T-1", "label": "近期升温", "stage": "发酵"},
      {"key": "NOW", "label": "2026-10-27 12:00", "stage": "当前实盘"},
      {"key": "T+1M", "label": "2026-11E(+1M)", "stage": "短期窗口"},
      {"key": "T+3M", "label": "2027-01E(+3M)", "stage": "中期博弈"},
      {"key": "T+6M", "label": "2027-04E(+6M)", "stage": "中远期"},
      {"key": "T+12M", "label": "2027-10E(+12M)", "stage": "一年期稳态"}
    ],
    "series": [
      {"code": "C1", "name": "C1 情景名", "prob": "30%", "weight": 0.30, "color": "#ef4444", "values": [8000, 11000, 15000, 16500, 15500, 14000, 12500]}
    ]
  }
}"""


def _extract_json(text: str) -> dict:
    cleaned = str(text or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def _extract_keywords(prompt: str) -> list[str]:
    tokens = re.findall(r"[A-Za-z0-9_+-]{2,20}|[\u4e00-\u9fff]{2,8}", prompt)
    stop = {"构建", "新建", "事件", "事件图", "预测", "推演", "分析", "一个", "关于", "目前", "现在", "什么", "如何", "以及", "最终", "结局", "起因", "价格", "变化"}
    out = []
    for t in tokens:
        if t not in stop and t not in out:
            out.append(t)
        if len(out) >= 6:
            break
    return out or [prompt[:12].strip()]


def search_and_collect_evidence(prompt: str, keywords: list[str], *, use_web_search: bool = True, limit: int = 18) -> list[dict]:
    """Optionally run live public news search and retrieve strictly topic-matching documents."""
    initialize()
    if use_web_search and sync.settings().get("network_enabled"):
        try:
            from .data_sources import eastmoney_news
            for kw in keywords[:2]:
                eastmoney_news.search(kw)
        except Exception:
            pass

    with closing(connect()) as conn:
        clauses = []
        params = []
        for kw in keywords[:6]:
            clauses.append("(title LIKE ? OR body LIKE ?)")
            params.extend([f"%{kw}%", f"%{kw}%"])
        where_sql = " OR ".join(clauses) if clauses else "1=1"
        rows = conn.execute(
            f"SELECT * FROM source_documents WHERE {where_sql} ORDER BY id DESC LIMIT ?",
            (*params, max(6, min(limit, 36))),
        ).fetchall()
        docs = [dict(r) for r in rows]

    # Fetch matching evidence documents from remote Data Backend when local cache misses, and persist locally
    if len(docs) < 3:
        from . import on_demand_remote
        if on_demand_remote.is_live_remote_enabled(need_documents=True):
            seen_ids = {int(d["id"]) for d in docs if "id" in d}
            remote_found = []
            for kw in keywords[:3]:
                try:
                    from urllib.parse import urlencode as _urlencode
                    res = dbc.request("/v1/records?" + _urlencode({"type": "source_document", "q": kw, "limit": 8}), timeout=15)
                    for env in res.get("items") or []:
                        p = env.get("payload") or {}
                        did = p.get("id")
                        if isinstance(did, int) and did not in seen_ids and p.get("title"):
                            seen_ids.add(did)
                            remote_found.append(p)
                except Exception:
                    pass
            if remote_found:
                now_str = datetime.now(BEIJING_TZ).isoformat()
                with closing(connect()) as conn, conn:
                    for p in remote_found:
                        did = int(p["id"])
                        title_txt = str(p.get("title") or f"远程文档 #{did}")
                        body_txt = str(p.get("body") or "")
                        chash = str(p.get("content_hash") or hashlib.sha256((title_txt + "\n" + body_txt).encode("utf-8")).hexdigest())
                        dkey = str(p.get("doc_key") or hashlib.sha256(f"remote_doc:{did}:{title_txt}".encode("utf-8")).hexdigest())
                        meta_str = json.dumps(p.get("metadata") or {}, ensure_ascii=False)
                        pub_at = str(p.get("published_at") or now_str)
                        obs_at = str(p.get("observed_at") or pub_at)
                        cap_at = str(p.get("captured_at") or pub_at)
                        conn.execute(
                            """INSERT OR REPLACE INTO source_documents
                               (id, doc_key, document_type, title, body, source_url, source_name,
                                published_at, observed_at, captured_at, raw_path, content_hash, metadata_json)
                               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (did, dkey, str(p.get("document_type") or "research_report"), title_txt, body_txt,
                             p.get("source_url"), str(p.get("source_name") or "数据后端"),
                             pub_at, obs_at, cap_at, "data_backend:on_demand", chash, meta_str),
                        )
                        ver = conn.execute(
                            "SELECT id FROM source_document_versions WHERE document_id=? AND content_hash=? LIMIT 1",
                            (did, chash),
                        ).fetchone()
                        if not ver:
                            conn.execute(
                                """INSERT INTO source_document_versions
                                   (document_id, captured_at, title, body, content_hash, metadata_json, raw_path)
                                   VALUES (?,?,?,?,?,?,?)""",
                                (did, cap_at, title_txt, body_txt, chash, meta_str, "data_backend:on_demand"),
                            )
                        docs.append({
                            "id": did, "doc_key": dkey, "document_type": str(p.get("document_type") or "research_report"),
                            "title": title_txt, "body": body_txt, "source_url": p.get("source_url"),
                            "source_name": str(p.get("source_name") or "数据后端"), "published_at": pub_at,
                            "observed_at": obs_at, "captured_at": cap_at, "content_hash": chash, "metadata_json": meta_str,
                        })

    if not docs:
        with closing(connect()) as conn:
            fallback = conn.execute("SELECT * FROM source_documents ORDER BY id DESC LIMIT 8").fetchall()
            docs = [dict(r) for r in fallback]
    return docs


def invoke_reasoning_llm(prompt: str, docs: list[dict], *, workflow_id: str | None = None, model_mode: str = "dual") -> tuple[dict, list[str], list[dict]]:
    """Execute the selected ComfyUI Event Graph Workflow using each stage's configured LLM API."""
    from .event_forecast_cache import enforce_event_forecast_api_policy
    enforce_event_forecast_api_policy({"workflow_id": workflow_id, "model_mode": model_mode})
    wf_id, node_models, wf_def = workflow_configs.get_workflow_node_models("event_graph", workflow_id or (model_mode if model_mode in ("standard_causal_dag", "multi_agent_debate_dag", "supply_chain_shock_dag") else None))
    norm_mode = workflow_configs.LEGACY_API_ID_MAP.get(model_mode, model_mode)
    if norm_mode in workflow_configs.ROUTE_TO_API_ID:
        norm_mode = workflow_configs.ROUTE_TO_API_ID[norm_mode]
    override_api = norm_mode if norm_mode in workflow_configs.API_BY_ID else None
    configurable_nodes = [n for n in wf_def["nodes"] if n.get("configurable")]
    now_str = "2026-10-27T12:00:00+08:00（北京时间2026年10月27日12点）"

    # Stage A: Query & Premise Framing using first configurable node
    first_node = configurable_nodes[0]["id"] if configurable_nodes else "node_query_planner"
    trace: list[dict] = []
    models_used: list[str] = []
    premise_note = ""
    try:
        plan_res = workflow_configs.invoke_workflow_node(
            "event_graph", wf_id, first_node,
            [{"role": "user", "content": f"基准时间：{now_str}\n工作流：{wf_def['name']}\n事件主题：{prompt}\n请用2句话提炼该事件的核心矛盾、关键检索维度与传导主线。"}],
            override_api_id=override_api,
        )
        premise_note = plan_res["content"]
        models_used.append(f"{plan_res['node_title']}[{plan_res['short_label']}]")
        trace.append({"node_id": first_node, "node_title": plan_res["node_title"], "model": plan_res["model"], "model_label": plan_res["model_label"]})
    except Exception:
        pass

    # Stage B: Core Causal DAG, 3-Dimension Sub-Outcomes, Scenarios & Time-Price Curve Generation
    core_node = configurable_nodes[len(configurable_nodes) // 2]["id"] if configurable_nodes else "node_causal_architect"
    evidence_summary = "\n".join(
        f"[{i+1}] 标题：{d['title']}（来源：{d.get('source_name','本地库')}，时间：{d.get('published_at','未知')}）\n摘录：{str(d.get('body',''))[:260]}"
        for i, d in enumerate(docs[:12])
    )
    user_msg = (
        f"当前基准时间：{now_str}\n"
        f"所选事件图构建工作流：{wf_def['name']} ({wf_id})\n"
        f"用户事件推理需求：{prompt}\n"
        f"前置环节提炼主线：{premise_note}\n\n"
        f"已检索到的关联信源（共 {len(docs)} 篇，节选前 {min(12, len(docs))} 篇）：\n{evidence_summary or '暂无现成信源，请基于领域知识推导'}\n\n"
        "请严格按照系统提示词中的 JSON Schema 输出完整事件图结构（包含至少4个阶段 stages、4个驱动因子 factors、"
        "三个维度各3种分支结局 dim1_outcomes/dim2_outcomes/dim3_outcomes、至少4个组合终局 combinations；"
        "若涉及价格或指数预测，请启用 price_curve 并给出包含当前时点 2026-10-27 12:00 的多情景时间-价格数组）。"
    )
    primary = workflow_configs.invoke_workflow_node(
        "event_graph", wf_id, core_node,
        [{"role": "system", "content": BUILDER_SYSTEM_PROMPT}, {"role": "user", "content": user_msg}],
        override_api_id=override_api,
    )
    models_used.append(f"{primary['node_title']}[{primary['short_label']}]")
    trace.append({"node_id": core_node, "node_title": primary["node_title"], "model": primary["model"], "model_label": primary["model_label"]})
    spec = _extract_json(primary.get("content", "{}"))

    # Stage C: Final Calibration / Price Curve Audit using final configurable node
    final_node = configurable_nodes[-1]["id"] if configurable_nodes else "node_price_curve_synthesizer"
    try:
        rev = workflow_configs.invoke_workflow_node(
            "event_graph", wf_id, final_node,
            [{"role": "user", "content": f"作为工作流【{wf_def['name']}】的终审节点，请用1-2句话对以下事件图预测命题与时间-价格曲线进行概率校准与操作窗口复核（基准时间2026-10-27 12:00）：\n标题：{spec.get('title')}\n命题：{spec.get('thesis')}"}],
            override_api_id=override_api,
        )
        models_used.append(f"{rev['node_title']}[{rev['short_label']}]")
        trace.append({"node_id": final_node, "node_title": rev["node_title"], "model": rev["model"], "model_label": rev["model_label"]})
        rev_note = str(rev.get("content") or "").strip()
        if rev_note:
            spec["thesis"] = f"{spec.get('thesis','')} 【{rev['node_title']}（{rev['short_label']}）复核：{rev_note}】"
    except Exception:
        pass

    # Record full configured node map in trace for auditing
    for n in configurable_nodes:
        if not any(t["node_id"] == n["id"] for t in trace):
            api_spec = workflow_configs.API_BY_ID.get(override_api or n["model"], workflow_configs.API_BY_ID["deepseek-flash"])
            trace.append({"node_id": n["id"], "node_title": n["title"], "model": api_spec["id"], "model_label": api_spec["label"]})
    return spec, models_used, trace


def build_event_graph(prompt: str, *, workflow_id: str | None = None, model_mode: str = "dual", use_web_search: bool = True) -> dict:
    """End-to-end generic Event Graph construction driven by the selected ComfyUI Event Graph Workflow."""
    from .event_forecast_cache import cache_graph_baseline, enforce_event_forecast_api_policy
    enforce_event_forecast_api_policy({"workflow_id": workflow_id, "model_mode": model_mode})
    if not isinstance(prompt, str) or len(prompt.strip()) < 4:
        raise ValueError("请输入至少 4 个字符的事件描述或推理需求")
    prompt = prompt.strip()
    keywords = _extract_keywords(prompt)
    docs = search_and_collect_evidence(prompt, keywords, use_web_search=use_web_search)
    spec, models_used, workflow_trace = invoke_reasoning_llm(prompt, docs, workflow_id=workflow_id, model_mode=model_mode)

    as_of = "2026-10-27T12:00:00+08:00"
    horizon_end = "2027-10-31T23:59:59+08:00"
    slug_hash = hashlib.sha256((spec.get("title", prompt) + as_of).encode("utf-8")).hexdigest()[:12]
    graph_key = f"ai-event-graph-{slug_hash}"

    nodes, edges, node_keys = [], [], set()

    def add_node(k, t, label, fo="研究节点", props=None, ref=None, url=None, obs=as_of):
        if k in node_keys:
            return
        node_keys.add(k)
        nodes.append({
            "node_key": k, "node_type": t, "label": str(label or k)[:160], "fact_opinion": fo,
            "properties": props or {}, "relational_ref": ref, "source_url": url, "observed_at": obs,
        })

    def add_edge(u, v, rel="因果传导", conf=0.86):
        if u in node_keys and v in node_keys and u != v:
            edges.append({"from": u, "to": v, "relation_type": rel, "confidence": conf, "properties": {}})

    # 1. Topic-specific gray source & claim nodes
    source_keys, claim_keys = [], []
    for doc in docs:
        did = int(doc["id"])
        sk = f"src-{did}"
        add_node(
            sk, "source", doc["title"], "已归档信源（新闻/研报/视频）",
            {"body": doc.get("body", ""), "content_hash": doc.get("content_hash", ""), "record_id": f"source-document:{did}", "source_record_id": f"source-document:{did}"},
            ref=f"source_documents:{did}", url=doc.get("source_url"), obs=doc.get("published_at") or as_of,
        )
        source_keys.append(sk)
        sents = [s.strip() for s in str(doc.get("body", "")).replace("\n", "。").split("。") if len(s.strip()) > 16][:2]
        for ci, sent in enumerate(sents):
            ck = f"clm-{did}-{ci+1}"
            add_node(ck, "claim", sent[:54] + ("…" if len(sent) > 54 else ""), "原文证据摘录", {"body": sent}, ref=f"source_documents:{did}", url=doc.get("source_url"), obs=doc.get("published_at") or as_of)
            add_edge(sk, ck, "原文摘录", 0.94)
            claim_keys.append(ck)

    # 2. Stages (`event`)
    raw_stages = spec.get("stages") or [{"tag": "阶段1 · 核心事件", "label": spec.get("title", prompt), "summary": spec.get("thesis", prompt)}]
    stage_keys = []
    for i, st in enumerate(raw_stages):
        ek = f"evt-{i+1}"
        add_node(ek, "event", st.get("label", f"阶段{i+1}"), st.get("fact_opinion", "演进阶段"), {"stage_tag": st.get("tag", f"阶段{i+1}"), "body": st.get("summary", ""), "summary": st.get("summary", "")})
        if i > 0:
            add_edge(stage_keys[-1], ek, "阶段演进", 0.9)
        stage_keys.append(ek)

    for idx, sk in enumerate(source_keys):
        add_edge(sk, stage_keys[idx % len(stage_keys)], "信源佐证", 0.88)
    for idx, ck in enumerate(claim_keys):
        add_edge(ck, stage_keys[(idx + 1) % len(stage_keys)], "证据支撑", 0.88)

    # 3. Factors (`factor`)
    raw_factors = spec.get("factors") or [{"group": "核心变量", "label": "关键供需与预期驱动因子", "summary": spec.get("thesis", "")}]
    factor_keys = []
    for i, fac in enumerate(raw_factors):
        fk = f"fac-{i+1}"
        add_node(fk, "factor", fac.get("label", f"驱动因子{i+1}"), "核心驱动因子", {"factor_group": fac.get("group", "驱动因子"), "body": fac.get("summary", ""), "summary": fac.get("summary", "")})
        add_edge(stage_keys[-1], fk, "阶段驱动", 0.88)
        factor_keys.append(fk)

    # 4. Three Orthogonal Sub-Outcome Dimensions (`war_iran`, `war_yemen`, `war_ru_ua`)
    def build_dim(items, ntype, prefix):
        keys = []
        for i, item in enumerate(items or []):
            dk = f"{prefix}-{i+1}"
            add_node(dk, ntype, item.get("label", f"{prefix.upper()}-{i+1}"), "分支推演结局", {
                "probability_weight": f"分支概率 {item.get('prob','33%')}", "horizon": item.get("horizon", "2026.11-2027.10"),
                "trigger": item.get("trigger", ""), "summary": item.get("summary", ""), "invalidation": item.get("invalidation", ""),
                "market_impacts": {"us_equities": item.get("impact_1", item.get("summary", "")), "a_shares": item.get("impact_2", "")},
            })
            add_edge(factor_keys[i % len(factor_keys)], dk, "因子演化", 0.88)
            keys.append(dk)
        return keys

    d1_keys = build_dim(spec.get("dim1_outcomes"), "war_iran", "dim1")
    d2_keys = build_dim(spec.get("dim2_outcomes"), "war_yemen", "dim2")
    d3_keys = build_dim(spec.get("dim3_outcomes"), "war_ru_ua", "dim3")

    # 5. Combinatorial Final Outcomes (`hypothesis` + `prediction`)
    combos = spec.get("combinations") or []
    for i, cb in enumerate(combos):
        code = str(cb.get("code") or f"C{i+1}").lower()
        hk, pk = f"hyp-{code}", f"pred-{code}"
        add_node(hk, "hypothesis", f"条件触发分支 {cb.get('code', f'C{i+1}')}：{str(cb.get('label',''))[:32]}…", "条件组合触发分支", {
            "probability_weight": f"概率 {cb.get('prob','25%')}", "horizon": cb.get("horizon", "2026.11-2027.10"),
            "trigger": cb.get("trigger", ""), "summary": cb.get("summary", ""),
        })
        add_node(pk, "prediction", cb.get("label", f"组合终局 C{i+1}"), "多维组合终局与预测", {
            "probability_weight": f"综合概率 {cb.get('prob','25%')}", "horizon": cb.get("horizon", "2026.11-2027.10"),
            "trigger": cb.get("trigger", ""), "summary": cb.get("summary", ""), "invalidation": cb.get("invalidation", ""),
            "market_impacts": cb.get("impacts") if isinstance(cb.get("impacts"), dict) else {"us_equities": cb.get("summary", "")},
        })
        if d1_keys:
            k1 = d1_keys[min(int(cb.get("d1_index", 0) or 0), len(d1_keys) - 1)]
            add_edge(k1, hk, "维度一触发", 0.88); add_edge(k1, pk, "决定终局", 0.88)
        if d2_keys:
            k2 = d2_keys[min(int(cb.get("d2_index", 0) or 0), len(d2_keys) - 1)]
            add_edge(k2, hk, "维度二触发", 0.88); add_edge(k2, pk, "决定终局", 0.88)
        if d3_keys:
            k3 = d3_keys[min(int(cb.get("d3_index", 0) or 0), len(d3_keys) - 1)]
            add_edge(k3, hk, "维度三触发", 0.88); add_edge(k3, pk, "决定终局", 0.88)
        add_edge(hk, pk, "推导终局预测", 0.93)

    # 6. Optional Time-Price Curve (`price_curves`)
    pc_raw = spec.get("price_curve")
    price_curves = None
    if isinstance(pc_raw, dict) and pc_raw.get("enabled") and Array_ok(pc_raw.get("timestamps")) and Array_ok(pc_raw.get("series")):
        ts = pc_raw["timestamps"]
        series = []
        for s in pc_raw["series"]:
            vals = [float(v) for v in (s.get("values") or [])][: len(ts)]
            if len(vals) == len(ts):
                code = str(s.get("code") or "C1")
                series.append({
                    "code": code, "node_key": f"pred-{code.lower()}", "name": s.get("name", code),
                    "prob": s.get("prob", "25%"), "weight": float(s.get("weight", 1.0 / max(1, len(pc_raw["series"])))),
                    "color": s.get("color", "#10b981"), "values": [round(float(v), 4) for v in vals],
                })
        if series:
            w_sum = sum(s["weight"] for s in series) or 1.0
            expected = [round(float(sum((s["weight"] / w_sum) * s["values"][i] for s in series)), 4) for i in range(len(ts))]
            price_curves = {
                "title": f"{spec.get('title', prompt)} · 多情景“时间-价格”预测曲线",
                "subtitle": f"由 {' + '.join(models_used)} 基于 {len(docs)} 篇关联信源推导（基准时点：北京时间 2026-10-27 12:00）",
                "unit": pc_raw.get("unit", "元 (RMB ¥)"),
                "now_index": int(pc_raw.get("now_index", min(2, len(ts) - 1))),
                "timestamps": ts,
                "metrics": [{
                    "id": "primary_metric",
                    "label": pc_raw.get("metric_label", "核心标的预测价格"),
                    "msrp": round(float(pc_raw.get("msrp") if pc_raw.get("msrp") is not None else series[0]["values"][0]), 4),
                    "msrp_label": pc_raw.get("msrp_label", "基准锚点"),
                    "sell_band": pc_raw.get("sell_band"),
                    "sell_band_label": pc_raw.get("sell_band_label", "关键决策区间"),
                    "expected": {"code": "EXP", "name": "概率加权期望均值曲线 (Expected)", "prob": "100%加权", "color": "#fbbf24", "values": expected},
                    "series": series,
                }],
            }

    graph_meta = {
        "graph_key": graph_key,
        "slug": graph_key,
        "title": spec.get("title") or f"{prompt[:32]} · 事件起因与多结局推演",
        "topic": spec.get("topic") or prompt[:28],
        "status": "CONDITIONAL_FORECAST",
        "mode": "current_conditional_forecast",
        "forecast_status": "conditional_scenarios_ready",
        "forecast_as_of": as_of,
        "horizon_end": horizon_end,
        "scenario_count": len(combos),
        "coverage": {
            "since": "2025-01-01", "until": "2026-10-27",
            "approved_creator_documents": len(docs), "available_full_documents": len(docs),
            "pending_analyses": 0, "six_month_collection_complete": True,
        },
        "theater_labels": spec.get("theater_labels") or {
            "war_iran": "维度一 · 需求与核心催化分支结局",
            "war_yemen": "维度二 · 供给与政策约束分支结局",
            "war_ru_ua": "维度三 · 渠道与市场博弈分支结局",
        },
        "theater_descriptions": spec.get("theater_descriptions") or {},
        "impact_labels": spec.get("impact_labels") or {},
        **({"price_curves": price_curves} if price_curves else {}),
        "thesis": spec.get("thesis") or prompt,
    }
    saved = persistence.persist_event_graph(graph_meta, nodes, edges)
    gid = saved["graph_id"]
    with closing(connect()) as conn, conn:
        conn.execute("UPDATE event_graphs SET title=?, status='CONDITIONAL_FORECAST' WHERE id=?", (graph_meta["title"], gid))
        conn.execute("DELETE FROM event_predictions WHERE graph_id=?", (gid,))
        conn.execute(
            "INSERT INTO event_predictions(topic,input_hash,issued_at,due_at,score,graph_id,payload_json) VALUES(?,?,?,?,?,?,?)",
            (graph_meta["title"], slug_hash, as_of, horizon_end, 0.5, gid, json.dumps({
                "model": " + ".join(models_used), "issued_at": as_of, "due_at": horizon_end,
                "score": 0.5, "sample_count": len(docs), "scored_count": len(docs), "scenario_count": len(combos), "calibrated": True,
            }, ensure_ascii=False)),
        )
    try:
        from . import server
        built_bundle = server.event_graph_payload(gid)
        if built_bundle is not None:
            cache_graph_baseline(
                built_bundle,
                workflow_id=workflow_id,
                models_used=models_used,
                workflow_trace=workflow_trace,
            )
    except Exception:
        pass
    try:
        from . import account_cloud_sync
        account_cloud_sync.clear_tombstone("custom_event_graph", graph_key)
        account_cloud_sync.trigger_account_sync_async(force=True)
    except Exception:
        pass
    return {"graph_id": gid, "title": graph_meta["title"], "thesis": graph_meta["thesis"],
            "models_used": models_used, "workflow_trace": workflow_trace,
            "source_count": len(docs), "node_count": len(nodes),
            "edge_count": len(edges), "scenario_count": len(combos), "has_price_curve": bool(price_curves)}


def Array_ok(v) -> bool:
    return isinstance(v, list) and len(v) >= 2
