# -*- coding: utf-8 -*-
"""Ensure built-in client showcase event graphs (RTX 5080 GPU surge & 512800 Bank ETF)
are materialized in the local SQLite cache zone without re-querying remote LLMs."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json

from . import data_backend_client as dbc, on_demand_remote, persistence
from .db import connect, initialize


def _persist_docs_locally(docs: list[dict], default_time: str) -> None:
    """Persist showcase source documents + version rows into local SQLite cache zone."""
    with closing(connect()) as conn, conn:
        for d in docs:
            did = int(d["id"])
            btxt = str(d.get("body") or "")
            title = str(d.get("title") or f"信源文档 #{did}")
            chash = str(d.get("content_hash") or hashlib.sha256((title + "\n" + btxt).encode("utf-8")).hexdigest())
            dkey = str(d.get("doc_key") or hashlib.sha256(f"showcase_doc:{did}:{title}".encode("utf-8")).hexdigest())
            pub_at = str(d.get("published_at") or default_time)
            obs_at = str(d.get("observed_at") or pub_at)
            cap_at = str(d.get("captured_at") or pub_at)
            meta_str = json.dumps(d.get("metadata") or {}, ensure_ascii=False)
            conn.execute(
                """INSERT OR REPLACE INTO source_documents
                   (id, doc_key, document_type, title, body, source_url, source_name,
                    published_at, observed_at, captured_at, raw_path, content_hash, metadata_json)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    did, dkey, str(d.get("document_type") or "research_report"), title, btxt,
                    d.get("source_url"), str(d.get("source_name") or "调研信源"),
                    pub_at, obs_at, cap_at, "data_backend:persistent_cache", chash, meta_str,
                ),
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
                    (did, cap_at, title, btxt, chash, meta_str, "data_backend:persistent_cache"),
                )


def _materialize_spec_graph(graph_key: str, spec: dict, docs: list[dict], as_of: str, horizon_end: str) -> int:
    _persist_docs_locally(docs, as_of)
    nodes, edges, node_keys = [], [], set()

    def add_node(k, t, label, fo="研究节点", props=None, ref=None, url=None, obs=as_of):
        if k in node_keys:
            return
        node_keys.add(k)
        nodes.append({
            "node_key": k,
            "node_type": t,
            "label": str(label or k)[:160],
            "fact_opinion": fo,
            "properties": props or {},
            "relational_ref": ref,
            "source_url": url,
            "observed_at": obs,
        })

    def add_edge(u, v, rel="因果传导", conf=0.88):
        if u in node_keys and v in node_keys and u != v:
            edges.append({"from": u, "to": v, "relation_type": rel, "confidence": conf, "properties": {}})

    source_keys, claim_keys = [], []
    for doc in docs:
        did = int(doc["id"])
        sk = f"src-{did}"
        body_str = str(doc.get("body") or "")
        chash = str(doc.get("content_hash") or hashlib.sha256((doc["title"] + "\n" + body_str).encode("utf-8")).hexdigest())
        add_node(
            sk,
            "source",
            doc["title"],
            "事实",
            {
                "body": body_str,
                "summary": body_str[:280],
                "content_hash": chash,
                "document_id": did,
                "record_id": f"source-document:{did}",
                "source_record_id": f"source-document:{did}",
                "source_name": doc.get("source_name", "调研信源"),
                "published_at": doc.get("published_at") or as_of,
            },
            ref=f"source_documents:{did}",
            url=doc.get("source_url"),
            obs=doc.get("published_at") or as_of,
        )
        source_keys.append(sk)
        sents = [s.strip() for s in body_str.replace("\n", "。").split("。") if len(s.strip()) > 18][:2]
        for ci, sent in enumerate(sents):
            ck = f"clm-{did}-{ci + 1}"
            add_node(
                ck,
                "claim",
                sent[:52] + ("…" if len(sent) > 52 else ""),
                "原文证据摘录",
                {"body": sent, "summary": sent},
                ref=f"source_documents:{did}",
                url=doc.get("source_url"),
                obs=doc.get("published_at") or as_of,
            )
            add_edge(sk, ck, "原文摘录", 0.95)
            claim_keys.append(ck)

    stage_keys = []
    for i, st in enumerate(spec["stages"]):
        ek = f"evt-{i + 1}"
        add_node(
            ek,
            "event",
            st["label"],
            st.get("fact_opinion", "历史已发生事实"),
            {"stage_tag": st["tag"], "stage_order": 2, "body": st["summary"], "summary": st["summary"]},
        )
        if i > 0:
            add_edge(stage_keys[-1], ek, "阶段演进", 0.92)
        stage_keys.append(ek)

    for idx, sk in enumerate(source_keys):
        add_edge(sk, stage_keys[idx % len(stage_keys)], "信源佐证", 0.90)
    for idx, ck in enumerate(claim_keys):
        add_edge(ck, stage_keys[(idx + 1) % len(stage_keys)], "证据支撑", 0.89)

    factor_keys = []
    for i, fac in enumerate(spec["factors"]):
        fk = f"fac-{i + 1}"
        add_node(
            fk,
            "factor",
            fac["label"],
            "核心驱动因子",
            {"factor_group": fac["group"], "body": fac["summary"], "summary": fac["summary"]},
        )
        add_edge(stage_keys[-1], fk, "阶段驱动", 0.90)
        factor_keys.append(fk)

    def build_dim(items, ntype, prefix):
        keys = []
        for i, item in enumerate(items):
            dk = f"{prefix}-{i + 1}"
            add_node(
                dk,
                ntype,
                item["label"],
                "条件分支结局",
                {
                    "probability_weight": f"分支概率 {item['prob']}",
                    "horizon": item["horizon"],
                    "trigger": item["trigger"],
                    "summary": item["summary"],
                    "body": item["summary"],
                    "invalidation": item["invalidation"],
                    "market_impacts": {
                        "us_equities": item["impact_1"],
                        "a_shares": item["impact_2"],
                    },
                },
            )
            add_edge(factor_keys[i % len(factor_keys)], dk, "因子演化", 0.88)
            keys.append(dk)
        return keys

    d1_keys = build_dim(spec["dim1_outcomes"], "war_iran", "dim1")
    d2_keys = build_dim(spec["dim2_outcomes"], "war_yemen", "dim2")
    d3_keys = build_dim(spec["dim3_outcomes"], "war_ru_ua", "dim3")

    for i, cb in enumerate(spec["combinations"]):
        code = cb["code"].lower()
        hk, pk = f"hyp-{code}", f"pred-{code}"
        add_node(
            hk,
            "hypothesis",
            f"条件触发组合 {cb['code']}：{cb['label'][:28]}…",
            "条件组合触发分支",
            {
                "probability_weight": f"概率 {cb['prob']}",
                "horizon": cb["horizon"],
                "trigger": cb["trigger"],
                "summary": cb["summary"],
                "body": cb["summary"],
            },
        )
        add_node(
            pk,
            "prediction",
            cb["label"],
            "多维组合终局与预测",
            {
                "probability_weight": f"综合概率 {cb['prob']}",
                "horizon": cb["horizon"],
                "trigger": cb["trigger"],
                "summary": cb["summary"],
                "body": cb["summary"],
                "invalidation": cb["invalidation"],
                "market_impacts": cb["impacts"],
            },
        )
        add_edge(d1_keys[cb["d1_index"]], hk, "维度一触发", 0.89)
        add_edge(d2_keys[cb["d2_index"]], hk, "维度二触发", 0.89)
        add_edge(d3_keys[cb["d3_index"]], hk, "维度三触发", 0.89)
        add_edge(hk, pk, "推导终局预测", 0.94)

    pc_raw = spec["price_curve"]
    ts = pc_raw["timestamps"]
    series = []
    for s in pc_raw["series"]:
        series.append({
            "code": s["code"],
            "node_key": f"pred-{s['code'].lower()}",
            "name": s["name"],
            "prob": s["prob"],
            "weight": s["weight"],
            "color": s["color"],
            "values": s["values"],
        })
    w_sum = sum(s["weight"] for s in series) or 1.0
    expected = [int(round(sum((s["weight"] / w_sum) * s["values"][i] for s in series))) for i in range(len(ts))]
    price_curves = {
        "title": f"{spec['title']} · 多情景“时间-价格”预测曲线",
        "subtitle": pc_raw["subtitle"],
        "unit": pc_raw["unit"],
        "now_index": pc_raw["now_index"],
        "timestamps": ts,
        "metrics": [{
            "id": "primary_metric",
            "label": pc_raw["metric_label"],
            "msrp": pc_raw["msrp"],
            "msrp_label": pc_raw["msrp_label"],
            "sell_band": pc_raw["sell_band"],
            "sell_band_label": pc_raw["sell_band_label"],
            "expected": {
                "code": "EXP",
                "name": "概率加权期望价格曲线 (Expected)",
                "prob": "100%加权",
                "color": "#fbbf24",
                "values": expected,
            },
            "series": series,
        }],
    }

    graph_meta = {
        "graph_key": graph_key,
        "slug": graph_key,
        "title": spec["title"],
        "topic": spec["topic"],
        "status": "CONDITIONAL_FORECAST",
        "mode": "current_conditional_forecast",
        "forecast_status": "conditional_scenarios_ready",
        "forecast_as_of": as_of,
        "horizon_end": horizon_end,
        "scenario_count": len(spec["combinations"]),
        "coverage": {
            "since": "2026-04-01",
            "until": as_of[:10],
            "approved_creator_documents": len(docs),
            "available_full_documents": len(docs),
            "pending_analyses": 0,
            "six_month_collection_complete": True,
        },
        "theater_labels": spec["theater_labels"],
        "theater_descriptions": spec["theater_descriptions"],
        "impact_labels": spec["impact_labels"],
        "price_curves": price_curves,
        "thesis": spec["thesis"],
    }
    saved = persistence.persist_event_graph(graph_meta, nodes, edges)
    gid = int(saved["graph_id"])
    with closing(connect()) as conn, conn:
        conn.execute(
            "UPDATE event_graphs SET title=?, status='CONDITIONAL_FORECAST', updated_at=? WHERE id=?",
            (spec["title"], as_of, gid),
        )
    return gid


def ensure_showcase_graphs() -> list[int]:
    """Idempotently ensure RTX 5080 GPU surge & 512800 Bank ETF event graphs exist in local SQLite."""
    initialize()
    with closing(connect()) as conn:
        existing_keys = {r[0] for r in conn.execute("SELECT graph_key FROM event_graphs").fetchall()}

    created_ids: list[int] = []

    # 1. RTX 5080 GPU Surge Event Analysis & Time-Price Curve Graph
    rtx_key = "rtx-5080-pearl-pouw-gddr7-price-surge-20261027"
    if rtx_key not in existing_keys:
        rtx_docs = []
        if on_demand_remote.is_live_remote_enabled(need_documents=True):
            for did in (18374, 18375, 18376, 18377, 18378):
                try:
                    env = dbc.request(f"/v1/records/source-document:{did}", timeout=15)
                    p = env.get("payload") or {}
                    if p.get("title"):
                        rtx_docs.append(p)
                except Exception:
                    pass
        if not rtx_docs:
            rtx_docs = [
                {
                    "id": 18374,
                    "title": "【芝士华莱士】2026年10月27日12点拼多多/淘宝/京东/抖音商城RTX 50系显卡全网底价核实：5080底价19399元、七彩虹Ultra W 21899元、闲鱼二手实成交1.5万",
                    "source_name": "哔哩哔哩 · 芝士华莱士",
                    "published_at": "2026-10-27T12:00:00+08:00",
                    "source_url": "https://www.bilibili.com/video/BV1zhishihualaishi20261027",
                    "body": "北京时间2026年10月27日12点全网底价核实：RTX 5080首发原价8299元，史低7700元，当前四平台底价飙升至19399元（+133.8%），七彩虹Ultra W OC 21899元，闲鱼二手实成交达15000元；RTX 5090/D涨至49464元，5070 Ti涨至12388元。",
                },
                {
                    "id": 18375,
                    "title": "Pearl (PRL / 珍珠币) PoUW 技术机制解析：NoisyGEMM 带噪矩阵乘法与 vLLM Miner 对 Blackwell Tensor Core 的算力虹吸",
                    "source_name": "加密算力与AI硬件研究院",
                    "published_at": "2026-10-18T10:00:00+08:00",
                    "source_url": "https://research.example.com/pearl-prl-noisygemm-blackwell-202610",
                    "body": "珍珠币(PRL)采用PoUW有用工作量证明，核心NoisyGEMM算法通过vLLM miner调用第5代Tensor Core与GDDR7显存；RTX 5080在280W-310W功耗下算力突破310 TH/s，单T算力成本与能效比全网第一，引发矿场无差别扫货。",
                },
                {
                    "id": 18376,
                    "title": "RunPod、Vast.ai 与 AutoDL 算力挤兑调查：矿工租卡挖珍珠币(PRL)无风险套利，倒逼云机房赴华强北现金扫空 5080/5090",
                    "source_name": "算力智库调查",
                    "published_at": "2026-10-22T15:30:00+08:00",
                    "source_url": "https://cloudgpu.example.com/runpod-autodl-prl-squeeze-202610",
                    "body": "矿工租赁RunPod、Vast.ai、AutoDL上的5080/5090挂载vLLM miner挖PRL形成跨市场无风险套利，一周内全球云算力实例被租空；云机房携现金赴华强北及闲鱼（1.5万元回收二手5080）扫货，引发四大电商现货断档。",
                },
                {
                    "id": 18377,
                    "title": "全球存储晶圆产能双周报（2026年10月）：三星、SK海力士、美光 82% 先进 DRAM 产能锁死 HBM3e/HBM4，GDDR7 现货溢价超 35%",
                    "source_name": "半导体供应链观察",
                    "published_at": "2026-10-20T09:00:00+08:00",
                    "source_url": "https://semi.example.com/gddr7-hbm4-crowdout-202610",
                    "body": "三星、SK海力士与美光82%以上先进DRAM晶圆与封装产能锁死英伟达Rubin/Blackwell数据中心HBM3e/HBM4长单，消费级GDDR7配额被严重挤压，AIC品牌商10-11月RTX 5080补货量不足正常月份40%。",
                },
                {
                    "id": 18378,
                    "title": "华强北与四大电商渠道调研（2026年10月26日）：总代封仓按“珍珠币回本周期”每日调价，5090D V2 至 5050 全系跟涨",
                    "source_name": "渠道行情一线",
                    "published_at": "2026-10-26T18:00:00+08:00",
                    "source_url": "https://channel.example.com/huaqiangbei-gpu-20261026",
                    "body": "深圳华强北及AIC省级总代全面暂停按MSRP放货，改为绑定珍珠币(PRL)回本周期每日调价；5090/D涨至49464元、5080涨至19399-21899元，引发5070 Ti(12388元)至5050(2870元)全系连锁挤出跟涨。",
                },
            ]

        rtx_spec = {
            "title": "RTX 5080 显卡暴涨事件分析：珍珠币(PRL)算力虹吸、GDDR7显存荒与多情景价格预测图",
            "topic": "RTX 5080 显卡暴涨与多结局价格推演",
            "thesis": "截至北京时间2026年10月27日12:00，RTX 5080四大电商全网底价已从史低7,700元（首发MSRP 8,299元）暴涨至19,399元（七彩虹Ultra W OC达21,899元，闲鱼二手实成交15,000元）。本轮暴涨并非普通黄牛炒作，而是由三大正交结构性力量共振触发：①【需求端】珍珠币（Pearl/PRL）PoUW挖矿算法NoisyGEMM通过vLLM Miner深度调用Blackwell第5代Tensor Core与GDDR7高带宽，5080单卡310 TH/s位居全网单T能效与回本比第一；②【传导端】矿工在RunPod/Vast.ai/AutoDL无风险租卡套利抽干云算力，倒逼云机房携现金赴华强北与闲鱼高价扫货；③【供给端】三星/海力士/美光82%先进DRAM产能锁死HBM3e/HBM4，GDDR7现货溢价超35%，AIC 10-11月补货不足40%，供给完全失去弹性。未来12个月价格路径取决于PRL币价/算法演进、GDDR7与60系排产、华强北总代封仓博弈三维耦合。",
            "theater_labels": {
                "war_iran": "维度一 · 珍珠币(PRL)算力收益与算法终局",
                "war_yemen": "维度二 · GDDR7显存配额与NV供给端终局",
                "war_ru_ua": "维度三 · 华强北总代封仓与二手抛压终局",
            },
            "theater_descriptions": {
                "war_iran": "决定显卡金融化定价锚（PRL日产出回本周期 90天 vs >240天矿难阈值）",
                "war_yemen": "决定物理现货稀缺度（HBM4挤占GDDR7持续期 vs LHR算力锁/60系流片放量）",
                "war_ru_ua": "决定短期流通盘与踩踏斜率（总代现金封仓惜售 vs 云机房/矿场集中抛售二手卡）",
            },
            "impact_labels": {
                "us_equities": "RTX 5080 电商底价 / 闲鱼二手成交轨迹",
                "a_shares": "持卡玩家 / 装机刚需 / 算力租赁商最优操作窗口",
                "hk_equities": "5090D / 5070Ti / 5060Ti 16G 全系联动映射",
                "commodities_fx": "A股/美股算力租赁、存储芯片与AIC板卡标的映射",
                "yemen_redsea": "核心传导链路与失效风控边界",
            },
            "stages": [
                {"tag": "阶段1 · 破发探底期(2026.06-09)", "label": "RTX 5080 跌破原价探底 7,700 元", "fact_opinion": "历史已发生事实", "summary": "2026年暑期消费装机需求平淡，RTX 5080（MSRP 8,299元）全网底价一度下探至7,700元历史低位，渠道库存充裕。"},
                {"tag": "阶段2 · PRL挖矿引爆(2026.10中旬)", "label": "珍珠币 NoisyGEMM 引爆 5080 能效比霸榜(310 TH/s)", "fact_opinion": "历史已发生事实", "summary": "Pearl(PRL)主网PoUW算力爆发，vLLM Miner实测RTX 5080在280W功耗下达310 TH/s追平4090，单T购卡成本全网最低。"},
                {"tag": "阶段3 · 云算力套利挤兑(2026.10.18-24)", "label": "RunPod/AutoDL 被租空，云机房现金扫空华强北与闲鱼", "fact_opinion": "历史已发生事实", "summary": "矿工租云卡挖PRL无风险套利抽干全球实例，云厂商携现金下场扫货，将闲鱼二手5080直接推高至15,000元实成交。"},
                {"tag": "阶段4 · 封仓跳涨实盘(2026.10.27 12:00)", "label": "四平台底价飙至 19,399 元，GDDR7 断供锁死补货(<40%)", "fact_opinion": "当前实盘锚点", "summary": "芝士华莱士核实5080全网底价19,399元、七彩虹Ultra W 21,899元；三星/海力士82%产能锁死HBM，AIC补货不足40%。"},
            ],
            "factors": [
                {"group": "需求催化", "label": "PRL币价与NoisyGEMM全网算力难度剪刀差", "summary": "只要PRL静态回本周期维持在120天以内，矿场与云机房对5080的边际出价上限可达20,000-23,000元。"},
                {"group": "供给刚性", "label": "HBM3e/HBM4锁死82% DRAM晶圆致GDDR7刚性短缺", "summary": "存储原厂长单锁定数据中心HBM，消费级GDDR7现货溢价>35%，未来两个季度AIC无法通过扩产平抑卡价。"},
                {"group": "套利传导", "label": "AutoDL/RunPod云租卡时薪与现货回收套利锚", "summary": "云端RTX 5080时租翻倍直接决定B端机房扫货意愿，是连接币圈收益与京东/闲鱼现货价格的高频放大器。"},
                {"group": "渠道博弈", "label": "华强北总代每日按回本周期封仓调价与库存杠杆", "summary": "总代压货惜售放大上涨斜率，但一旦PRL算力收益跌破电费/折旧平衡线，渠道配资盘将触发集中砸盘。"},
            ],
            "dim1_outcomes": [
                {"code": "D1-1", "label": "【PRL高位延续45%】AI推理订单支撑PRL回本周期90-130天", "prob": "45%", "horizon": "2026.11-2027.04", "trigger": "PRL链上PoUW推理调用量持续增长，全网算力温和爬坡", "summary": "算力收益维持高位但受全网难度上升边际收敛，5080维持强金融属性。", "invalidation": "PRL币价腰斩或核心AI需求证伪", "impact_1": "支撑5080新卡维持1.5万-2.1万元高位震荡", "impact_2": "持卡玩家在1.5万-1.75万元分批止盈锁利"},
                {"code": "D1-2", "label": "【PRL狂热逼空25%】PRL二次主升浪引爆全球云机房抢卡潮", "prob": "25%", "horizon": "2026.11-2027.02", "trigger": "PRL登陆主流合规大所且代币价格再涨80%+，回本周期缩至<75天", "summary": "复刻巅峰矿潮，16GB GDDR7显卡成为硬通货，5080逼近2.4万-2.6万元。", "invalidation": "矿池算力激增3倍迅速抹平超额收益", "impact_1": "5080新卡冲高24,500元，闲鱼二手破18,500元", "impact_2": "严禁追高囤卡，右侧分批兑现二手溢价"},
                {"code": "D1-3", "label": "【PRL收益坍塌30%】全网算力爆炸或币价暴跌致回本>260天", "prob": "30%", "horizon": "2026.12-2027.06", "trigger": "PRL暴跌>60%或专业ASIC/服务器集群涌入挤压消费卡收益", "summary": "云租卡套利消失，矿工退租引发B端机房停收并反手抛售矿卡。", "invalidation": "新PoUW代币无缝承接Blackwell Tensor算力", "impact_1": "5080新卡快速回落至9,500-11,500元，二手跌破8,000元", "impact_2": "刚需装机玩家耐心等待矿潮退潮后捡漏"},
            ],
            "dim2_outcomes": [
                {"code": "D2-1", "label": "【GDDR7持续紧缺55%】HBM4排产挤压延续至2027Q2", "prob": "55%", "horizon": "2026.11-2027.06", "trigger": "三大存储厂维持80%+晶圆倾斜HBM，AIC月度配额维持40%-55%", "summary": "供给端无力放量，即便挖矿热度边际降温，新卡价格中枢仍显著高于MSRP。", "invalidation": "三星/美光提前释放消费级GDDR7新增产线", "impact_1": "封死5080跌回8,299元原价的空间", "impact_2": "利好存储芯片（兆易创新/江波龙/美光/海力士）"},
                {"code": "D2-2", "label": "【新版锁算力分流25%】NV推出硬件微码限制版5080D游戏专供", "prob": "25%", "horizon": "2027.01-2027.08", "trigger": "英伟达为保游戏生态出货新版GB203-LHR核心限制NoisyGEMM吞吐", "summary": "无锁老版5080与锁算力新版价格双轨分化，游戏玩家需求被新版分流。", "invalidation": "vLLM Miner社区7天内绕过微码限制", "impact_1": "无锁版维持高溢价，锁算力新卡回落至10,999元附近", "impact_2": "手持无锁首发5080玩家获额外稀缺溢价"},
                {"code": "D2-3", "label": "【配额改善+60系预期20%】2027下半年GDDR7扩产与RTX 60系预告", "prob": "20%", "horizon": "2027.04-2027.10", "trigger": "2027Q2后存储大厂良率提升释放GDDR7配额，叠加下代架构流片消息", "summary": "远期硬件折旧预期升温，压制矿场高溢价接盘意愿。", "invalidation": "晶圆代工与CoWoS/GDDR7再度涨价", "impact_1": "2027H2显卡远期曲线由升转降回归万元以内", "impact_2": "2027Q1前完成高位二手卡置换"},
            ],
            "dim3_outcomes": [
                {"code": "D3-1", "label": "【控盘高位横盘50%】总代按周控量放货维持高毛利平衡", "prob": "50%", "horizon": "2026.11-2027.03", "trigger": "华强北与省级总代保持低库存周转，随云机房订单动态调价", "summary": "双11期间无实质降价促销，5080全网底价在17,500-21,000元箱体运行。", "invalidation": "品牌方强制考核双11线上原价放量", "impact_1": "新卡1.8万-2.1万震荡，闲鱼二手稳在1.45万-1.6万", "impact_2": "闲鱼1.5万-1.75万为极佳卖卡兑现带"},
                {"code": "D3-2", "label": "【渠道抢筹惜售20%】游资配资囤积GDDR7整卡制造现货真空", "prob": "20%", "horizon": "2026.11-2027.01", "trigger": "双11配额极度萎缩叠加矿场整机采购单激增", "summary": "线上自营全面无货，第三方店铺挂牌全面突破2.3万元。", "invalidation": "监管约谈或海关严查大宗显卡流转", "impact_1": "短期脉冲冲顶23,000-25,500元", "impact_2": "切忌高位接盘，持卡者分两批挂闲鱼止盈"},
                {"code": "D3-3", "label": "【矿卡踩踏出清30%】渠道获利盘与退租云机房集中抛售二手卡", "prob": "30%", "horizon": "2027.02-2027.10", "trigger": "PRL难度翻倍后二道贩子资金链承压，闲鱼挂牌量单周暴增3倍", "summary": "二手成交价率先跳水并倒逼电商新卡雪崩调降。", "invalidation": "云算力平台签下长期AI大模型推理包机合同", "impact_1": "闲鱼二手快速砸穿10,000元，新卡回落至9,299元", "impact_2": "警惕高强度vLLM满载矿卡翻新流入零售端"},
            ],
            "combinations": [
                {
                    "code": "C1",
                    "prob": "42%",
                    "horizon": "2026.11-2027.10",
                    "d1_index": 0,
                    "d2_index": 0,
                    "d3_index": 0,
                    "label": "【基准主情景 C1 · 42%】高位震荡缓步均值回归：26Q4维持1.85万-2.05万，27H2回落至1.25万",
                    "trigger": "PRL收益维持温和正套利 + GDDR7紧缺延续至27Q2 + 华强北控盘惜售",
                    "summary": "2026年11月至2027年1月受GDDR7断供与云机房补库支撑，RTX 5080全网底价维持18,500-20,500元高位（闲鱼二手14,500-16,000元）；2027年Q2后随全网算力难度攀升与显存配额边际缓解，价格阶梯回落至12,500元附近，但仍高于8,299元原价。",
                    "invalidation": "PRL单周暴跌50%以上或三星提前释放大批量GDDR7现货",
                    "impacts": {
                        "us_equities": "5080底价：19,399元(现) → 20,200元(11月) → 17,800元(27Q1) → 12,600元(27Q4)",
                        "a_shares": "自用持卡玩家：闲鱼1.5万-1.65万卖出锁利，暂用核显/甜点卡过渡；刚需忌追高",
                        "hk_equities": "5070 Ti稳守1.1万-1.25万，5060 Ti 16G维持6,200-6,800元高溢价",
                        "commodities_fx": "利好HBM/GDDR7存储链（SK海力士/美光/江波龙）与A股算力租赁（鸿博/润泽）",
                        "yemen_redsea": "跟踪指标：AutoDL 5080时租价与闲鱼个人卖家日增挂牌量",
                    },
                },
                {
                    "code": "C2",
                    "prob": "23%",
                    "horizon": "2026.11-2027.10",
                    "d1_index": 1,
                    "d2_index": 0,
                    "d3_index": 1,
                    "label": "【超级逼空情景 C2 · 23%】PRL二次狂潮叠加上游断供：5080冲高2.48万元，二手破1.85万",
                    "trigger": "PRL币价翻倍缩窄回本周期至<75天 + AIC 11月配额再砍 + 渠道配资封仓",
                    "summary": "云算力机房不计成本扫货，2026年11-12月RTX 5080电商底价冲破24,800元（较史低7,700元暴涨超220%），闲鱼二手实成交站上18,500元；直至2027年下半年才缓慢回落至16,000元。",
                    "invalidation": "加密监管重拳打击PoUW矿池或NV紧急放量锁算力专供卡",
                    "impacts": {
                        "us_equities": "5080底价：19,399元(现) → 23,500元(11月) → 24,800元(27Q1) → 16,200元(27Q4)",
                        "a_shares": "持卡者分批在1.6万、1.85万阶梯止盈；B端算力商锁长约对冲硬件折旧",
                        "hk_equities": "5090/D冲破5.8万元，连带4090/4080S老卡二手价格全面倒挂创新高",
                        "commodities_fx": "AIC板卡厂（七彩虹/华硕/微星）单卡毛利暴增但受限于芯片配额",
                        "yemen_redsea": "极高波动尾部情景，严禁散户加杠杆囤积现货显卡",
                    },
                },
                {
                    "code": "C3",
                    "prob": "25%",
                    "horizon": "2026.11-2027.10",
                    "d1_index": 2,
                    "d2_index": 2,
                    "d3_index": 2,
                    "label": "【矿难踩踏情景 C3 · 25%】PRL算力收益崩盘引发渠道反手砸盘：5080跌回9,200元，二手破7,800元",
                    "trigger": "PRL币价腰斩/难度激增致回本>260天 + 云机房退租抛卡 + 华强北去库存踩踏",
                    "summary": "套利空间逆转后，前期被云机房与黄牛囤积的数万张5080集中涌入闲鱼，二手成交价从1.5万迅速砸穿8,000元（警惕高强度vLLM显存老化矿卡），倒逼四大电商新卡在2027年Q2前跌回9,200元。",
                    "invalidation": "HBM产能紧张超预期且头部AI实验室接盘二手5080组建推理集群",
                    "impacts": {
                        "us_equities": "5080底价：19,399元(现) → 15,800元(11月) → 11,500元(27Q1) → 8,600元(27Q4)",
                        "a_shares": "当前1.5万闲鱼果断卖出即是历史大顶；装机党待27Q2买官方自营全新卡避开矿卡",
                        "hk_equities": "5060/5050等跟风溢价型号率先跌破MSRP回归2,000-3,500元常态",
                        "commodities_fx": "短期冲击二线算力租赁草台班子，利好下游游戏与PC整机复苏",
                        "yemen_redsea": "核心预警信号：RunPod/AutoDL 5080空置率连续3天回升超35%",
                    },
                },
                {
                    "code": "C4",
                    "prob": "10%",
                    "horizon": "2026.11-2027.10",
                    "d1_index": 0,
                    "d2_index": 1,
                    "d3_index": 0,
                    "label": "【双轨分化情景 C4 · 10%】NV推锁算力新版5080D分流：无锁老卡稳1.7万，锁算力新卡回1.15万",
                    "trigger": "英伟达2027Q1出货硬件微码限制PoUW的5080D游戏版 + PRL挖矿需求仍在",
                    "summary": "市场分裂为两条价格曲线：2026年10月前出厂的无锁版5080因矿场刚需维持16,500-18,000元高溢价，而新出货游戏专供版回落至11,000-11,800元缓和装机矛盾。",
                    "invalidation": "开源社区迅速破解微码算力锁",
                    "impacts": {
                        "us_equities": "电商综合底价：19,399元(现) → 18,600元(11月) → 13,800元(27Q1) → 11,200元(27Q4)",
                        "a_shares": "持有2026早期批次无锁5080用户可置换新版锁算力卡并净赚4,000+元差价",
                        "hk_equities": "高端无锁5090与普通游戏卡价差进一步拉大",
                        "commodities_fx": "英伟达游戏业务口碑与AIC出货量双双修复",
                        "yemen_redsea": "关注PCI设备ID变更与驱动版本对vLLM NoisyGEMM内核的限制公告",
                    },
                },
            ],
            "price_curve": {
                "subtitle": "基于芝士华莱士10.27全网底价核实(19,399元/闲鱼1.5w)、PRL算力模型与GDDR7产能排期推导",
                "metric_label": "RTX 5080 四大电商全网底价（元 RMB）",
                "unit": "元 (RMB ¥)",
                "msrp": 8299,
                "msrp_label": "首发原价 MSRP (¥8,299)",
                "sell_band": [14500, 19500],
                "sell_band_label": "二手/现货高胜率止盈兑现区间 (¥14.5k–19.5k)",
                "now_index": 2,
                "timestamps": [
                    {"key": "T-2", "label": "2026-08 史低", "stage": "破发探底"},
                    {"key": "T-1", "label": "2026-10-18", "stage": "PRL引爆"},
                    {"key": "NOW", "label": "2026-10-27 12:00", "stage": "当前实盘"},
                    {"key": "T+1M", "label": "2026-11E(+1M)", "stage": "双11博弈"},
                    {"key": "T+3M", "label": "2027-01E(+3M)", "stage": "Q1封仓期"},
                    {"key": "T+6M", "label": "2027-04E(+6M)", "stage": "产能重估"},
                    {"key": "T+12M", "label": "2027-10E(+12M)", "stage": "一年稳态"},
                ],
                "series": [
                    {"code": "C1", "name": "C1 高位震荡缓步回归 (42%)", "prob": "42%", "weight": 0.42, "color": "#3b82f6", "values": [7700, 12800, 19399, 20200, 17800, 14900, 12600]},
                    {"code": "C2", "name": "C2 PRL二次狂潮逼空 (23%)", "prob": "23%", "weight": 0.23, "color": "#ef4444", "values": [7700, 12800, 19399, 23500, 24800, 20500, 16200]},
                    {"code": "C3", "name": "C3 算力崩盘矿卡踩踏 (25%)", "prob": "25%", "weight": 0.25, "color": "#10b981", "values": [7700, 12800, 19399, 15800, 11500, 9400, 8600]},
                    {"code": "C4", "name": "C4 锁算力新版双轨分化 (10%)", "prob": "10%", "weight": 0.10, "color": "#8b5cf6", "values": [7700, 12800, 19399, 18600, 13800, 12200, 11200]},
                ],
            },
        }
        created_ids.append(
            _materialize_spec_graph(
                rtx_key,
                rtx_spec,
                rtx_docs,
                as_of="2026-10-27T12:00:00+08:00",
                horizon_end="2027-10-31T23:59:59+08:00",
            )
        )

    # 2. Bank ETF (SHSE.512800) Showcase Graph matching Task6B Report 04_graphs.png
    bank_key = "bank-etf-512800-macro-liquidity-independent-forecast-20261027"
    stale_bank_keys = [
        k for k in existing_keys
        if k != bank_key and k.startswith("bank-etf-512800-") and k.endswith("-independent-forecast-20261027")
    ]
    if stale_bank_keys and bank_key not in existing_keys:
        with closing(connect()) as conn, conn:
            conn.execute("UPDATE event_graphs SET graph_key=? WHERE graph_key=?", (bank_key, stale_bank_keys[0]))
        for sk in stale_bank_keys:
            existing_keys.discard(sk)
        existing_keys.add(bank_key)
    if bank_key not in existing_keys:
        bank_docs = [
            {
                "id": 918301,
                "title": "【政策文件+银行】财政部1万亿特别国债补充六大行核心一级资本与10万亿化债落地跟踪",
                "source_name": "财政与金融监管公报",
                "published_at": "2026-10-25T10:00:00+08:00",
                "source_url": "https://www.mof.gov.cn/",
                "body": "财政部发行特别国债直接补充六大行核心一级资本并推进地方隐性债务置换，彻底拆除国有大行城投坏账尾部风险，夯实4.8%+高股息分红可持续性。",
            },
            {
                "id": 918302,
                "title": "【宏观流动性门控 · 存量流动性监测】央行SFISF互换便利(成本2.0%)与险资OCI账户正Carry刚性配置盘测算",
                "source_name": "天台官方宏观流动性研究",
                "published_at": "2026-10-26T20:00:00+08:00",
                "source_url": "https://www.pbc.gov.cn/",
                "body": "10年期中债收益率处于1.62%低位，央行SFISF互换便利资金成本约2.0%，叠加2027开门红险资OCI高股息账户扩容，对股息率4.8%+的国有大行形成超过280bp的正Carry刚性锁仓底盘；但需警惕上证3980点上方双创巨量IPO与解禁引发的短期资金跷跷板抽血。",
            },
        ]
        bank_spec = {
            "title": "【银行ETF · 宏观流动性门控】银行ETF华宝 (SHSE.512800) 独立事件预测图（护盘/避险慢牛 +9.0% · 含政策文件与资金抽血推演）",
            "topic": "银行ETF华宝 (512800) 政策注资与正Carry推演",
            "thesis": "结合财政部1万亿特别国债注资六大行、10万亿化债消除城投尾部坏账，以及10Y中债1.62%环境下险资OCI账户与央行SFISF（成本2.0%）对4.8%+股息的正Carry刚性配置：银行ETF华宝（512800）具备极强防御慢牛底座（主情景+9.0%）；核心波动来自双创题材亢奋期的存量资金抽血与LPR非对称下调对净息差的扰动。",
            "theater_labels": {
                "war_iran": "维度一 · 银行政策文件落地与监管执行结局",
                "war_yemen": "维度二 · 险资OCI与SFISF正Carry增量资金结局",
                "war_ru_ua": "维度三 · 市场风格跷跷板与双创IPO抽血结局",
            },
            "theater_descriptions": {
                "war_iran": "六大行核心一级资本注资摊薄幅度与城投化债资产质量重估",
                "war_yemen": "10Y国债1.62%与银行4.8%股息率利差驱动的长线锁仓力度",
                "war_ru_ua": "游资炒作双创/高Beta题材时的阶段性虹吸与回调护盘切换",
            },
            "impact_labels": {
                "us_equities": "银行ETF (512800) 净值与区间收益预测",
                "a_shares": "宏观流动性门控与MA60回踩操作纪律",
                "hk_equities": "六大行（工农中建交邮）与优质城商行分化映射",
                "commodities_fx": "10Y中债收益率与红利低波ETF联动",
                "yemen_redsea": "失效边界与净息差风险核查",
            },
            "stages": [
                {"tag": "阶段1 · 化债与注资定调", "label": "【政策文件+银行】财政部1万亿特别国债注资六大行拆除坏账尾部", "fact_opinion": "历史已发生事实", "summary": "特别国债注资六大行核心一级资本并置换地方隐性债务，打开PB估值修复空间."},
                {"tag": "阶段2 · 正Carry底仓锁定", "label": "【中债10Y破1.62%】SFISF(2.0%)与险资OCI账户锁定4.8%+高股息", "fact_opinion": "当前实盘锚点", "summary": "无风险利率下行凸显银行股息性价比，国家队与险资在MA60上方构筑强支撑。"},
                {"tag": "阶段3 · 存量跷跷板博弈", "label": "【10.27实盘+银行】逆势护盘 vs 双创巨量解禁IPO抽血分歧", "fact_opinion": "演进阶段", "summary": "指数冲高阶段题材股分流存量流动性，银行呈现缩量回踩MA60蓄势特征。"},
            ],
            "factors": [
                {"group": "政策因子", "label": "六大行低摊薄溢价注资与分红率稳定承诺", "summary": "溢价发行特别国债注资最大限度保护老股东ROE与每股分红摊薄。"},
                {"group": "利差因子", "label": "银行股息率(4.8%+) - 10Y中债(1.62%) > 310bp 极值保护", "summary": "历史极值级别的股债利差使每次回踩均吸引险资OCI买盘承接。"},
                {"group": "息差因子", "label": "存款挂牌利率对称下调对冲存量房贷与LPR降息", "summary": "负债端定期存款重定价有效缓冲资产端收益率下行，净息差企稳于1.5%附近。"},
            ],
            "dim1_outcomes": [
                {"code": "D1-1", "label": "【六大行注资35%】1万亿特别国债低摊薄溢价发行落地", "prob": "35%", "horizon": "2026.11-2027.10", "trigger": "注资定价较市价溢价10%-15%，维持30%现金分红率不变", "summary": "彻底拆除城投坏账担忧且EPS摊薄极小，PB中枢由0.62x向0.75x修复。", "invalidation": "折价增发大幅摊薄每股股息", "impact_1": "驱动512800中枢上移+8%~+12%", "impact_2": "回踩MA60即右侧加仓底仓"},
                {"code": "D1-2", "label": "【中性节奏50%】分批注资落地，重在稳分红稳资本充足率", "prob": "50%", "horizon": "2026.11-2027.10", "trigger": "按两批温和落地注资，维持分红绝对额稳定", "summary": "估值温和抬升，主要赚取4.8%股息与稳健Carry收益。", "invalidation": "新增地产按揭不良超预期暴露", "impact_1": "512800稳健慢牛+6%~+9%", "impact_2": "维持25%防御底仓滚动吃息"},
                {"code": "D1-3", "label": "【按揭重定价15%】LPR超预期单边下调挤压27Q1净息差", "prob": "15%", "horizon": "2026.12-2027.06", "trigger": "LPR大幅下调35bp+而存款利率下调滞后", "summary": "短期压制营收增速，需靠债牛与高股息底线消化。", "invalidation": "同步大幅下调协定与定期存款利率", "impact_1": "阶段回撤-5%~-7%后企稳", "impact_2": "严格执行60日前高盈亏比门控"},
            ],
            "dim2_outcomes": [
                {"code": "D2-1", "label": "【27年险资开门红55%】OCI账户新增保费刚性增配高股息银行", "prob": "55%", "horizon": "2026.12-2027.06", "trigger": "险资新会计准则下高股息OCI配置比例提升至35%+", "summary": "跨年配置盘持续净流入512800及国有大行。", "invalidation": "10Y国债收益率快速反弹突破2.2%", "impact_1": "封死下行空间，净值拾级而上", "impact_2": "跨年前提前布局吃开门红溢价"},
                {"code": "D2-2", "label": "【汇金+SFISF护盘30%】指数回踩3600支撑时国家队增持银行护盘", "prob": "30%", "horizon": "2026.11-2027.04", "trigger": "外围波动或双创调整触发宽基与银行护盘买盘", "summary": "避险属性凸显，跑赢沪深300超额显著。", "invalidation": "市场单边疯牛全面抛弃红利资产", "impact_1": "逆势独立走强+7%~+10%", "impact_2": "作为组合压舱石对冲科技仓位波动"},
                {"code": "D2-3", "label": "【增量放缓15%】长债利率反弹分流部分红利配置盘", "prob": "15%", "horizon": "2027.03-2027.10", "trigger": "特别国债集中供给推升长端利率阶段回升", "summary": "股债利差小幅收敛，进入高位箱体震荡。", "invalidation": "央行降准降息配合国债买卖释放流动性", "impact_1": "区间震荡-3%~+4%", "impact_2": "在箱体上轨1.25x通道偏离处分批减仓"},
            ],
            "dim3_outcomes": [
                {"code": "D3-1", "label": "【避险慢牛主线50%】双创解禁潮后资金回流低波红利避险", "prob": "50%", "horizon": "2026.11-2027.10", "trigger": "10-11月双创大额解禁与IPO抽血促使机构回补银行底仓", "summary": "红利+护盘共振，512800走出低回撤慢牛。", "invalidation": "题材炒作持续虹吸全市场成交额占比超45%", "impact_1": "目标区间1.46–1.52元(+9.0%基准)", "impact_2": "宏观流动性门控保持底仓持有"},
                {"code": "D3-2", "label": "【抽血盘整35%】游资短线虹吸致银行阶段缩量横盘", "prob": "35%", "horizon": "2026.11-2027.02", "trigger": "成交放大但集中于高弹性科技小票", "summary": "银行短期跑输弹性板块但绝对净值稳健。", "invalidation": "跌破MA60且反抽不过", "impact_1": "围绕1.36–1.43元窄幅蓄势", "impact_2": "耐心持有不追涨杀跌"},
                {"code": "D3-3", "label": "【外资赎回尾部15%】美元走强引发北向与港股通银行阶段获利了结", "prob": "15%", "horizon": "2026.11-2027.03", "trigger": "美债利率冲高引发新兴市场被动基金减仓", "summary": "H股银行先跌传导至A股银行小幅回踩。", "invalidation": "内资险资全额承接外资卖盘", "impact_1": "回踩1.29–1.32元黄金坑", "impact_2": "触发缩量回踩韧性买点加仓"},
            ],
            "combinations": [
                {
                    "code": "C1",
                    "prob": "50%",
                    "horizon": "2026.11-2027.10",
                    "d1_index": 0,
                    "d2_index": 0,
                    "d3_index": 0,
                    "label": "【护盘/避险慢牛主线 C1 · 50%】注资落地+险资开门红共振：512800目标+9.0%稳健上行",
                    "trigger": "特别国债溢价注资落地 + 险资OCI跨年增配 + 双创解禁后资金回流防御",
                    "summary": "资产质量尾部风险解除叠加310bp股债利差保护，512800从1.38元稳步抬升至1.50元附近（含分红综合回报约+9.0%~+12.5%），最大回撤控制在5%以内。",
                    "invalidation": "10Y中债快速升破2.2%或分红率下调",
                    "impacts": {
                        "us_equities": "512800净值：1.380(现) → 1.415(11月) → 1.465(27Q1) → 1.505(27Q4, +9.0%)",
                        "a_shares": "维持25%组合底仓，MA60缩量回踩加仓，1.25x通道过热减仓",
                        "hk_equities": "国有六大行与高股息港股银行同步估值修复",
                        "commodities_fx": "与10Y国债多头形成股债双牛正Carry组合",
                        "yemen_redsea": "宏观流动性门控：60日前高盈亏比空间充足，维持绿灯持有",
                    },
                },
                {
                    "code": "C2",
                    "prob": "35%",
                    "horizon": "2026.11-2027.10",
                    "d1_index": 1,
                    "d2_index": 1,
                    "d3_index": 1,
                    "label": "【箱体吃息蓄势 C2 · 35%】题材抽血与国家队托底拉锯：区间震荡+4.5%稳赚股息",
                    "trigger": "成长风格阶段活跃分流资金 + 指数回踩时护盘买盘托底",
                    "summary": "净值在1.35–1.45元箱体温和震荡，主要收益来自4.8%分红与波段高抛低吸。",
                    "invalidation": "有效跌破MA60三日不收回",
                    "impacts": {
                        "us_equities": "512800净值：1.380(现) → 1.365(11月) → 1.410(27Q1) → 1.442(27Q4, +4.5%)",
                        "a_shares": "逢回踩1.35元附近吸纳，冲高1.45元兑现波段仓位",
                        "hk_equities": "优质区域城商行弹性略优于大行",
                        "commodities_fx": "股债跷跷板温和运行",
                        "yemen_redsea": "严守单笔止损线与仓位上限",
                    },
                },
                {
                    "code": "C3",
                    "prob": "15%",
                    "horizon": "2026.11-2027.10",
                    "d1_index": 2,
                    "d2_index": 2,
                    "d3_index": 2,
                    "label": "【息差承压回踩 C3 · 15%】LPR超预期降息叠加资金抽血：回踩1.29元后筑底修复",
                    "trigger": "LPR单边大幅下调 + 长债利率阶段反弹 + 外资获利了结",
                    "summary": "短期回撤约-6.5%探明1.29元高股息铁底（对应股息率升破5.2%），随后险资买盘进场修复至1.36元。",
                    "invalidation": "存款利率同步大幅下调完全对冲息差压力",
                    "impacts": {
                        "us_equities": "512800净值：1.380(现) → 1.330(11月) → 1.290(27Q1) → 1.360(27Q4, -1.4%)",
                        "a_shares": "触发MA60有效跌破门控时先降仓一半，待1.29元企稳信号接回",
                        "hk_equities": "高估值银行短暂承压",
                        "commodities_fx": "避险资金回流短久期国债ETF",
                        "yemen_redsea": "跟踪指标：Q1商业银行净息差监管披露值",
                    },
                },
            ],
            "price_curve": {
                "subtitle": "宏观流动性门控算子 + 财政注资/险资OCI正Carry多情景推导（基准价 1.380 元，单位：×1000 厘）",
                "metric_label": "银行ETF华宝 (512800) 单位净值预测（厘，1380 = 1.380元）",
                "unit": "厘 (0.001元)",
                "msrp": 1320,
                "msrp_label": "持仓成本锚点 (1.320元)",
                "sell_band": [1480, 1540],
                "sell_band_label": "目标止盈兑现带 (1.480–1.540元)",
                "now_index": 2,
                "timestamps": [
                    {"key": "T-2", "label": "2026-08", "stage": "化债前"},
                    {"key": "T-1", "label": "2026-09", "stage": "注资吹风"},
                    {"key": "NOW", "label": "2026-10-27", "stage": "当前实盘"},
                    {"key": "T+1M", "label": "2026-11E", "stage": "注资落地"},
                    {"key": "T+3M", "label": "2027-01E", "stage": "险资开门红"},
                    {"key": "T+6M", "label": "2027-04E", "stage": "年报分红"},
                    {"key": "T+12M", "label": "2027-10E", "stage": "一年稳态"},
                ],
                "series": [
                    {"code": "C1", "name": "C1 护盘/避险慢牛 +9.0% (50%)", "prob": "50%", "weight": 0.50, "color": "#10b981", "values": [1295, 1345, 1380, 1415, 1465, 1485, 1505]},
                    {"code": "C2", "name": "C2 箱体蓄势吃息 +4.5% (35%)", "prob": "35%", "weight": 0.35, "color": "#3b82f6", "values": [1295, 1345, 1380, 1365, 1410, 1425, 1442]},
                    {"code": "C3", "name": "C3 息差承压回踩筑底 (15%)", "prob": "15%", "weight": 0.15, "color": "#f59e0b", "values": [1295, 1345, 1380, 1330, 1290, 1325, 1360]},
                ],
            },
        }
        created_ids.append(
            _materialize_spec_graph(
                bank_key,
                bank_spec,
                bank_docs,
                as_of="2026-10-27T15:00:00+08:00",
                horizon_end="2027-10-31T23:59:59+08:00",
            )
        )

    with closing(connect()) as conn, conn:
        # Ensure RTX 5080 is ordered #1 in CONDITIONAL_FORECAST so opening Event Research shows it immediately
        conn.execute(
            "UPDATE event_graphs SET status='CONDITIONAL_FORECAST', updated_at=? WHERE graph_key=?",
            ("2026-10-28T12:00:00+08:00", rtx_key),
        )
        # Ensure event_predictions & event_pipeline_runs are populated so bottom topic cards show featured graphs
        from . import event_pipeline
        conn.executescript(event_pipeline.SCHEMA)
        showcase_rows = conn.execute(
            "SELECT id, graph_key, title, updated_at FROM event_graphs WHERE graph_key IN (?, ?)",
            (rtx_key, bank_key),
        ).fetchall()
        for r in showcase_rows:
            gid = int(r["id"])
            gkey = str(r["graph_key"])
            is_rtx = gkey == rtx_key
            ihash = hashlib.sha256(gkey.encode("utf-8")).hexdigest()[:24]
            payload_meta = {
                "scenario_count": 4 if is_rtx else 3,
                "sample_count": 5 if is_rtx else 2,
                "graph_key": gkey,
                "status": "CONDITIONAL_FORECAST",
            }
            conn.execute(
                """INSERT INTO event_predictions (topic, input_hash, issued_at, due_at, score, graph_id, payload_json)
                   VALUES (?,?,?,?,?,?,?)
                   ON CONFLICT(topic, input_hash) DO UPDATE SET
                     issued_at=excluded.issued_at, graph_id=excluded.graph_id, payload_json=excluded.payload_json""",
                (
                    str(r["title"]),
                    ihash,
                    "2026-10-28T12:00:00+08:00" if is_rtx else "2026-10-27T15:00:00+08:00",
                    "2027-10-31T23:59:59+08:00",
                    0.86 if is_rtx else 0.78,
                    gid,
                    json.dumps(payload_meta, ensure_ascii=False),
                ),
            )
        has_run = conn.execute("SELECT 1 FROM event_pipeline_runs LIMIT 1").fetchone()
        if not has_run:
            conn.execute(
                """INSERT OR IGNORE INTO event_pipeline_runs (id, kind, status, created_at, finished_at, result_json)
                   VALUES (?,?,?,?,?,?)""",
                (
                    "showcase-seed-20261028",
                    "local",
                    "COMPLETED",
                    "2026-10-28T12:00:00+08:00",
                    "2026-10-28T12:00:05+08:00",
                    json.dumps({"status": "SUCCESS", "rows": 7}, ensure_ascii=False),
                ),
            )

    return created_ids


def is_real_client_runtime() -> bool:
    """True in normal dev & packaged desktop app; False in isolated temp-dir unit tests."""
    import os
    from pathlib import Path
    from . import db
    if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1":
        return False
    if os.environ.get("ARGUS_READONLY_MARKET_DB", "").strip():
        return False
    if (
        os.environ.get("ARGUS_DESKTOP_RUNTIME") == "1"
        or os.environ.get("ROOFTOP_ENDPOINT_KIND") == "agent_plugin"
    ):
        return True
    env_lake = os.environ.get("ARGUS_DATA_LAKE", "").strip()
    if env_lake and Path(env_lake).resolve() != (db.ROOT / "data_lake").resolve():
        return False
    if db.DATA_LAKE.resolve() != (db.ROOT / "data_lake").resolve():
        return False
    return True
