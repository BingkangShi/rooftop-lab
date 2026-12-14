# -*- coding: utf-8 -*-
"""ComfyUI-style workflow & Agent architecture graph definitions and per-node LLM API routing.

Supports two independent domains configured from dedicated Settings pages:
1. `event_graph`: Event Graph construction & prediction workflows (`事件图工作流配置`).
2. `agent_chat`: Agent Chat multi-agent / single-agent architectures (`Agent Chat 架构配置`).

Every LLM stage/node in any workflow or architecture can be independently bound to
any of the five supported LLM APIs:
- `deepseek-flash`  -> Data Backend route `creator-analysis-deepseek` (DeepSeek V4.1 Flash API)
- `gpt-6.2-sol`     -> Data Backend route `creator-review-gpt62sol`   (GPT-6.2 Sol API)
- `gpt-6.2-astra`   -> Data Backend route `llm-gpt-6.2-astra`         (GPT-6.2 Astra API)
- `gemini-4-argon`  -> Data Backend route `llm-gemini-4-argon`        (Gemini 4 Argon API)
- `gemini-4-carbon` -> Data Backend route `llm-gemini-4-carbon`       (Gemini 4 Carbon API)
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .db import DATA_LAKE
from . import data_backend_client as backend
from . import llm_budget

CONFIG_PATH = DATA_LAKE / "config" / "llm_workflows.json"

LEGACY_API_ID_MAP: dict[str, str] = {
    "gpt-6.1-sol": "gpt-6.2-sol",
    "gpt-6-astra": "gpt-6.2-astra",
}

LLM_API_CATALOG: list[dict[str, Any]] = [
    {
        "id": "deepseek-flash",
        "route_id": "creator-analysis-deepseek",
        "label": "DeepSeek V4.1 Flash API",
        "short_label": "DeepSeek API",
        "provider": "DeepSeek",
        "api_style": "chat_completions",
        "thinking_field": "reasoningEffort",
        "default_thinking_effort": "max",
        "supported_thinking_efforts": ["off", "low", "high", "max"],
        "max_output_tokens_by_effort": {
            "off": 8192,
            "low": 65536,
            "high": 65536,
            "max": 131072,
        },
        "official_max_output_tokens": 131072,
        "hard_max_output_tokens": 393216,
        "context_window": 1000000,
        "color": "#38bdf8",
        "description": "高速中文检索词扩展、长文本证据抽取与结构化因果生成",
    },
    {
        "id": "gpt-6.2-sol",
        "route_id": "creator-review-gpt62sol",
        "label": "GPT-6.2 Sol API",
        "short_label": "GPT-6.2 Sol",
        "provider": "OpenAI-Compatible",
        "api_style": "responses",
        "thinking_field": "reasoning.effort",
        "default_thinking_effort": "max",
        "supported_thinking_efforts": ["low", "medium", "high", "xhigh", "max"],
        "max_output_tokens_by_effort": {
            "low": 128000,
            "medium": 128000,
            "high": 128000,
            "xhigh": 128000,
            "max": 128000,
        },
        "official_max_output_tokens": 128000,
        "hard_max_output_tokens": 128000,
        "context_window": 1050000,
        "color": "#a78bfa",
        "description": "深度因果推理、反事实红蓝博弈、多维条件结局与贝叶斯概率校准",
    },
    {
        "id": "gpt-6.2-astra",
        "route_id": "llm-gpt-6.2-astra",
        "label": "GPT-6.2 Astra API",
        "short_label": "GPT-6.2 Astra",
        "provider": "OpenAI-Compatible",
        "api_style": "responses",
        "thinking_field": "reasoning.effort",
        "default_thinking_effort": "max",
        "supported_thinking_efforts": ["low", "medium", "high", "xhigh", "max"],
        "max_output_tokens_by_effort": {
            "low": 128000,
            "medium": 128000,
            "high": 128000,
            "xhigh": 128000,
            "max": 128000,
        },
        "official_max_output_tokens": 128000,
        "hard_max_output_tokens": 128000,
        "context_window": 1050000,
        "color": "#fbbf24",
        "description": "跨市场定量冲击映射、时间-价格预测曲线合成与首席风控终审裁决",
    },
    {
        "id": "gemini-4-argon",
        "route_id": "llm-gemini-4-argon",
        "label": "Gemini 4 Argon API",
        "short_label": "Gemini 4 Argon",
        "provider": "Google Gemini (经数据后端转发)",
        "api_style": "responses",
        "thinking_field": "reasoning.effort",
        "default_thinking_effort": "high",
        "supported_thinking_efforts": ["low", "medium", "high"],
        "max_output_tokens_by_effort": {
            "low": 65536,
            "medium": 65536,
            "high": 65536,
        },
        "official_max_output_tokens": 65536,
        "hard_max_output_tokens": 65536,
        "context_window": 1048576,
        "color": "#10b981",
        "description": "百万上下文多模态深度分析与长篇财报研报交叉核验",
    },
    {
        "id": "gemini-4-carbon",
        "route_id": "llm-gemini-4-carbon",
        "label": "Gemini 4 Carbon API",
        "short_label": "Gemini 4 Carbon",
        "provider": "Google Gemini (经数据后端转发)",
        "api_style": "responses",
        "thinking_field": "reasoning.effort",
        "default_thinking_effort": "high",
        "supported_thinking_efforts": ["low", "medium", "high"],
        "max_output_tokens_by_effort": {
            "low": 65536,
            "medium": 65536,
            "high": 65536,
        },
        "official_max_output_tokens": 65536,
        "hard_max_output_tokens": 65536,
        "context_window": 1048576,
        "color": "#ec4899",
        "description": "高吞吐多模态量化推理、跨市场快讯聚合与策略代码辅助",
    },
]

GPT6_REASONING_EFFORTS: tuple[str, ...] = ("low", "medium", "high", "xhigh", "max")
GEMINI4_REASONING_EFFORTS: tuple[str, ...] = ("low", "medium", "high")
DEEPSEEK_REASONING_EFFORTS: tuple[str, ...] = ("off", "low", "high", "max")
DEEPSEEK_THINKING_TYPES: tuple[str, ...] = ("disabled", "enabled", "off", "low", "high", "max")

# Official per-model × per-thinking-mode max_output_tokens defaults & hard caps:
# - DeepSeek V4.1 Flash (api-docs.deepseek.com):
#     off=8,192 (8K), low/high=65,536 (64K), max=131,072 (128K), hard max=393,216 (384K).
# - OpenAI GPT-6.2 Sol / GPT-6.2 Astra (Responses API):
#     128,000 (128K) across all reasoning.effort levels (low/medium/high/xhigh/max).
# - Google Gemini 4 Argon / Gemini 4 Carbon (Responses API via Data Backend):
#     65,536 (64K) across all reasoning.effort levels (low/medium/high).
OFFICIAL_MAX_OUTPUT_TOKENS_BY_EFFORT: dict[str, dict[str, int]] = {
    item["id"]: dict(item["max_output_tokens_by_effort"]) for item in LLM_API_CATALOG
}
OFFICIAL_HARD_MAX_OUTPUT_TOKENS: dict[str, int] = {
    item["id"]: int(item["hard_max_output_tokens"]) for item in LLM_API_CATALOG
}


def official_max_output_tokens(api_id: str, thinking_effort: str | None = None) -> int:
    """Return the official per-model × per-thinking-mode max_output_tokens ceiling."""
    return int(normalize_model_thinking_param(api_id, thinking_effort)["max_output_tokens"])


def normalize_model_thinking_param(api_id: str, raw_effort: str | None) -> dict[str, Any]:
    """Normalize thinking/reasoning parameter strictly per model API & DSH specification.
    All models default to their highest thinking tier and official per-mode max_output_tokens."""
    clean_id = str(api_id or "").strip()
    api_id = LEGACY_API_ID_MAP.get(clean_id, clean_id)
    raw = str(raw_effort or "").strip().lower()
    if api_id in ("gpt-6.2-sol", "gpt-6.2-astra"):
        default_effort = "max"
        if raw in GPT6_REASONING_EFFORTS:
            effort = raw
        elif raw in ("disabled", "off", "none"):
            effort = "low"
        elif raw == "enabled":
            effort = "max"
        else:
            effort = default_effort
        official_tokens = OFFICIAL_MAX_OUTPUT_TOKENS_BY_EFFORT[api_id][effort]
        hard_tokens = OFFICIAL_HARD_MAX_OUTPUT_TOKENS[api_id]
        return {
            "reasoning_effort": effort,
            "thinking": None,
            "normalized_effort": effort,
            "max_output_tokens": official_tokens,
            "hard_max_output_tokens": hard_tokens,
            "api_field": f'reasoning.effort="{effort}", max_output_tokens={official_tokens}',
        }
    if api_id in ("gemini-4-argon", "gemini-4-carbon"):
        default_effort = "high"
        if raw in GEMINI4_REASONING_EFFORTS:
            effort = raw
        elif raw in ("xhigh", "max", "enabled", "on", "true", "1"):
            effort = "high"
        elif raw in ("off", "disabled", "none", "false", "0", "minimal"):
            effort = "low"
        else:
            effort = default_effort
        official_tokens = OFFICIAL_MAX_OUTPUT_TOKENS_BY_EFFORT[api_id][effort]
        hard_tokens = OFFICIAL_HARD_MAX_OUTPUT_TOKENS[api_id]
        return {
            "reasoning_effort": effort,
            "thinking": None,
            "normalized_effort": effort,
            "max_output_tokens": official_tokens,
            "hard_max_output_tokens": hard_tokens,
            "api_field": f'reasoning.effort="{effort}", max_output_tokens={official_tokens}',
        }
    # DeepSeek V4.1 Flash via DSH (`reasoningEffort`: "off" | "low" | "high" | "max")
    if raw in ("off", "disabled", "none", "false", "0"):
        dsh_effort = "off"
        mode = "disabled"
    elif raw in ("low", "minimal"):
        dsh_effort = "low"
        mode = "enabled"
    elif raw in ("high", "medium"):
        dsh_effort = "high"
        mode = "enabled"
    elif raw in ("max", "xhigh", "enabled", "on", "true", "1"):
        dsh_effort = "max"
        mode = "enabled"
    else:
        dsh_effort = "max"
        mode = "enabled"
    official_tokens = OFFICIAL_MAX_OUTPUT_TOKENS_BY_EFFORT["deepseek-flash"][dsh_effort]
    hard_tokens = OFFICIAL_HARD_MAX_OUTPUT_TOKENS["deepseek-flash"]
    return {
        "reasoning_effort": None if dsh_effort == "off" else dsh_effort,
        "thinking": {"type": mode},
        "normalized_effort": dsh_effort,
        "max_output_tokens": official_tokens,
        "hard_max_output_tokens": hard_tokens,
        "api_field": (
            f'reasoningEffort="off" (thinking.type="disabled", max_tokens={official_tokens})'
            if dsh_effort == "off"
            else f'reasoningEffort="{dsh_effort}" (thinking.type="enabled", max_tokens={official_tokens})'
        ),
    }

API_BY_ID: dict[str, dict[str, Any]] = {item["id"]: item for item in LLM_API_CATALOG}
ROUTE_TO_API_ID: dict[str, str] = {
    **{item["route_id"]: item["id"] for item in LLM_API_CATALOG},
    "creator-review-gpt61sol": "gpt-6.2-sol",
    "llm-gpt-6-astra": "gpt-6.2-astra",
}

DEFAULT_WORKFLOW_TEMPLATES: dict[str, Any] = {
    "active_event_graph_workflow": "standard_causal_dag",
    "active_agent_chat_workflow": "deepseek_harness",
    "event_graph": {
        "standard_causal_dag": {
            "id": "standard_causal_dag",
            "name": "标准因果溯源与条件推演工作流",
            "subtitle": "Standard Causal & Scenario DAG · 5个可定制LLM环节",
            "description": "通用事件图标准管线：检索规划 → 灰色信源抽取 → 起因与三维驱动拆解 → 6种组合终局概率校准 → 时间-价格预测曲线合成。",
            "canvas_height": 510,
            "nodes": [
                {"id": "input_topic", "title": "事件主题与补充情报", "stage": "INPUT", "kind": "io", "configurable": False, "x": 24, "y": 156, "inputs": [], "outputs": ["TOPIC", "ANCHOR_TIME"], "summary": "接收用户输入的事件主题、当前时间锚点与补充实况文本"},
                {"id": "node_query_planner", "title": "1. 检索词扩展与时点锚定", "stage": "SEARCH PLAN", "kind": "llm", "configurable": True, "model": "deepseek-flash", "x": 288, "y": 32, "inputs": ["TOPIC", "ANCHOR_TIME"], "outputs": ["QUERIES", "KEYWORDS"], "summary": "将事件主题拆解为多维搜索词、核心实体与时间窗口"},
                {"id": "tool_hybrid_search", "title": "联网搜索 + 数据后端检索", "stage": "RETRIEVAL", "kind": "tool", "configurable": False, "x": 288, "y": 268, "inputs": ["QUERIES"], "outputs": ["RAW_DOCS"], "summary": "并行检索数据后端 MongoDB/SQLite 语料与实时网页新闻"},
                {"id": "node_evidence_extractor", "title": "2. 灰色信源过滤与论断抽取", "stage": "EVIDENCE", "kind": "llm", "configurable": True, "model": "deepseek-flash", "x": 584, "y": 32, "inputs": ["RAW_DOCS", "KEYWORDS"], "outputs": ["GRAY_SOURCES", "CLAIMS"], "summary": "剔除无关语料，构建灰色信源节点与带引用的原文事实论断"},
                {"id": "node_causal_architect", "title": "3. 起因溯源与三维因子构建", "stage": "CAUSAL DAG", "kind": "llm", "configurable": True, "model": "gpt-6.2-sol", "x": 584, "y": 268, "inputs": ["CLAIMS", "TOPIC"], "outputs": ["EVENTS", "DIMENSIONS"], "summary": "推导事件时间线演进阶段，并提炼三个正交的核心驱动维度"},
                {"id": "node_scenario_calibrator", "title": "4. 条件组合终局与概率校准", "stage": "SCENARIOS", "kind": "llm", "configurable": True, "model": "gpt-6.2-sol", "x": 884, "y": 32, "inputs": ["EVENTS", "DIMENSIONS"], "outputs": ["SCENARIOS", "PROBS"], "summary": "生成 6 种条件组合触发分支与终局预测，校准概率权重与失效边界"},
                {"id": "node_price_curve_synthesizer", "title": "5. 时间-价格预测曲线合成", "stage": "PRICE CURVE", "kind": "llm", "configurable": True, "model": "gpt-6.2-astra", "x": 884, "y": 268, "inputs": ["SCENARIOS", "PROBS", "CLAIMS"], "outputs": ["PRICE_CURVES", "IMPACTS"], "summary": "合成 10 时点多情景时间-价格曲线、概率期望路径与最佳操作窗口"},
                {"id": "output_graph", "title": "通用事件图与曲线入库", "stage": "OUTPUT", "kind": "io", "configurable": False, "x": 1184, "y": 156, "inputs": ["GRAY_SOURCES", "SCENARIOS", "PRICE_CURVES"], "outputs": [], "summary": "持久化全连通曲线有向图与时间-价格预测曲线并渲染至前端"},
            ],
            "wires": [
                ["input_topic", 0, "node_query_planner", 0],
                ["input_topic", 1, "node_query_planner", 1],
                ["node_query_planner", 0, "tool_hybrid_search", 0],
                ["node_query_planner", 1, "node_evidence_extractor", 1],
                ["tool_hybrid_search", 0, "node_evidence_extractor", 0],
                ["node_evidence_extractor", 1, "node_causal_architect", 0],
                ["input_topic", 0, "node_causal_architect", 1],
                ["node_causal_architect", 0, "node_scenario_calibrator", 0],
                ["node_causal_architect", 1, "node_scenario_calibrator", 1],
                ["node_scenario_calibrator", 0, "node_price_curve_synthesizer", 0],
                ["node_scenario_calibrator", 1, "node_price_curve_synthesizer", 1],
                ["node_evidence_extractor", 1, "node_price_curve_synthesizer", 2],
                ["node_evidence_extractor", 0, "output_graph", 0],
                ["node_scenario_calibrator", 0, "output_graph", 1],
                ["node_price_curve_synthesizer", 0, "output_graph", 2],
            ],
        },
        "multi_agent_debate_dag": {
            "id": "multi_agent_debate_dag",
            "name": "多智能体红蓝博弈与贝叶斯校准工作流",
            "subtitle": "Adversarial Debate & Bayesian Forecast · 6个可定制LLM环节",
            "description": "引入正向主升推演 Agent 与红军反事实证伪 Agent 交叉辩论，由贝叶斯仲裁官校准各结局后验概率并生成时间-价格曲线。",
            "canvas_height": 510,
            "nodes": [
                {"id": "input_topic", "title": "事件命题与实况锚点", "stage": "INPUT", "kind": "io", "configurable": False, "x": 24, "y": 156, "inputs": [], "outputs": ["TOPIC"], "summary": "输入待推演事件与当前实况"},
                {"id": "node_query_planner", "title": "1. 多维情报检索规划器", "stage": "SEARCH PLAN", "kind": "llm", "configurable": True, "model": "deepseek-flash", "x": 280, "y": 32, "inputs": ["TOPIC"], "outputs": ["QUERIES"], "summary": "生成正反双方所需的检索查询词"},
                {"id": "node_evidence_extractor", "title": "2. 灰色信源与分歧证据抽取", "stage": "EVIDENCE", "kind": "llm", "configurable": True, "model": "deepseek-flash", "x": 280, "y": 268, "inputs": ["QUERIES"], "outputs": ["EVIDENCE_PACK"], "summary": "检索并结构化支持与反对双方的事实论断"},
                {"id": "node_pro_causal_agent", "title": "3. 蓝军·顺势归因与主升推演", "stage": "BULL CASE", "kind": "llm", "configurable": True, "model": "gpt-6.2-sol", "x": 580, "y": 32, "inputs": ["EVIDENCE_PACK"], "outputs": ["PRO_BRANCHES"], "summary": "推导驱动强化的正向传导链与激进情景"},
                {"id": "node_counter_factual_agent", "title": "4. 红军·反事实证伪与黑天鹅", "stage": "BEAR CRITIC", "kind": "llm", "configurable": True, "model": "gpt-6.2-astra", "x": 580, "y": 268, "inputs": ["EVIDENCE_PACK"], "outputs": ["COUNTER_BRANCHES"], "summary": "寻找逻辑漏洞、监管/供需反转与踩踏崩盘分支"},
                {"id": "node_bayesian_judge", "title": "5. 贝叶斯后验概率仲裁官", "stage": "BAYES JUDGE", "kind": "llm", "configurable": True, "model": "gpt-6.2-sol", "x": 884, "y": 32, "inputs": ["PRO_BRANCHES", "COUNTER_BRANCHES"], "outputs": ["CALIBRATED_DAG"], "summary": "综合红蓝证据强度，校准 6 大组合结局概率权重"},
                {"id": "node_price_curve_synthesizer", "title": "6. 博弈均衡时间-价格曲线合成", "stage": "PRICE CURVE", "kind": "llm", "configurable": True, "model": "gpt-6.2-astra", "x": 884, "y": 268, "inputs": ["CALIBRATED_DAG", "EVIDENCE_PACK"], "outputs": ["PRICE_CURVES"], "summary": "生成含 90% 置信扇形带的时间-价格预测曲线"},
                {"id": "output_graph", "title": "博弈事件图入库渲染", "stage": "OUTPUT", "kind": "io", "configurable": False, "x": 1184, "y": 156, "inputs": ["CALIBRATED_DAG", "PRICE_CURVES"], "outputs": [], "summary": "保存事件图并展示至观测画布"},
            ],
            "wires": [
                ["input_topic", 0, "node_query_planner", 0],
                ["node_query_planner", 0, "node_evidence_extractor", 0],
                ["node_evidence_extractor", 0, "node_pro_causal_agent", 0],
                ["node_evidence_extractor", 0, "node_counter_factual_agent", 0],
                ["node_pro_causal_agent", 0, "node_bayesian_judge", 0],
                ["node_counter_factual_agent", 0, "node_bayesian_judge", 1],
                ["node_bayesian_judge", 0, "node_price_curve_synthesizer", 0],
                ["node_evidence_extractor", 0, "node_price_curve_synthesizer", 1],
                ["node_bayesian_judge", 0, "output_graph", 0],
                ["node_price_curve_synthesizer", 0, "output_graph", 1],
            ],
        },
        "supply_chain_shock_dag": {
            "id": "supply_chain_shock_dag",
            "name": "产业链拆解与现货/二手价格曲率工作流",
            "subtitle": "Supply-Chain & Primary/Secondary Price Curve · 5个可定制LLM环节",
            "description": "专为硬件/大宗商品/算力供应链暴涨暴跌设计：拆解上游产能、渠道囤货、替代需求（如挖矿/算力）及一手/二手价差收敛曲线。",
            "canvas_height": 510,
            "nodes": [
                {"id": "input_topic", "title": "标的报价表与产业链情报", "stage": "INPUT", "kind": "io", "configurable": False, "x": 24, "y": 156, "inputs": [], "outputs": ["PRICE_TABLE"], "summary": "输入多平台底价、二手实成交价与供应链线索"},
                {"id": "node_supply_scanner", "title": "1. 上游晶圆/产能与BOM扫描器", "stage": "SUPPLY BOM", "kind": "llm", "configurable": True, "model": "deepseek-flash", "x": 295, "y": 32, "inputs": ["PRICE_TABLE"], "outputs": ["SUPPLY_SHOCK"], "summary": "检索并量化上游排产转移、显存/原材料溢价与成本刚性"},
                {"id": "node_channel_tracker", "title": "2. 渠道锁货与套利需求追踪器", "stage": "CHANNEL DEMAND", "kind": "llm", "configurable": True, "model": "deepseek-flash", "x": 295, "y": 268, "inputs": ["PRICE_TABLE"], "outputs": ["DEMAND_SHOCK"], "summary": "识别矿潮回本周期、算力改装扫货与分销渠道惜售行为"},
                {"id": "node_spread_modeler", "title": "3. 一手底价 vs 二手实成交建模", "stage": "SPREAD MODEL", "kind": "llm", "configurable": True, "model": "gpt-6.2-sol", "x": 600, "y": 32, "inputs": ["SUPPLY_SHOCK", "DEMAND_SHOCK"], "outputs": ["SPREAD_DYNAMICS"], "summary": "建模电商标价虚高与闲鱼二手真实流动性折价的动态价差"},
                {"id": "node_turning_point_detector", "title": "4. 周期拐点与矿卡踩踏检测器", "stage": "INFLECTION", "kind": "llm", "configurable": True, "model": "gpt-6.2-sol", "x": 600, "y": 268, "inputs": ["SUPPLY_SHOCK", "DEMAND_SHOCK"], "outputs": ["TURN_SIGNALS"], "summary": "推演全网算力难度、币价阈值与二手抛盘集中涌出的时间拐点"},
                {"id": "node_holder_action_advisor", "title": "5. 持有人止盈窗口与价格曲线合成", "stage": "CURVE & ACTION", "kind": "llm", "configurable": True, "model": "gpt-6.2-astra", "x": 910, "y": 156, "inputs": ["SPREAD_DYNAMICS", "TURN_SIGNALS"], "outputs": ["PRICE_CURVES"], "summary": "输出多标的 10 时点时间-价格曲线与持卡/持仓最优变现区间"},
                {"id": "output_graph", "title": "供应链事件图与价格曲线", "stage": "OUTPUT", "kind": "io", "configurable": False, "x": 1190, "y": 156, "inputs": ["PRICE_CURVES"], "outputs": [], "summary": "持久化事件图与多Tab价格预测曲线"},
            ],
            "wires": [
                ["input_topic", 0, "node_supply_scanner", 0],
                ["input_topic", 0, "node_channel_tracker", 0],
                ["node_supply_scanner", 0, "node_spread_modeler", 0],
                ["node_channel_tracker", 0, "node_spread_modeler", 1],
                ["node_supply_scanner", 0, "node_turning_point_detector", 0],
                ["node_channel_tracker", 0, "node_turning_point_detector", 1],
                ["node_spread_modeler", 0, "node_holder_action_advisor", 0],
                ["node_turning_point_detector", 0, "node_holder_action_advisor", 1],
                ["node_holder_action_advisor", 0, "output_graph", 0],
            ],
        },
    },
    "agent_chat": {
        "deepseek_harness": {
            "id": "deepseek_harness",
            "name": "标准模式 (DSH Standard)",
            "subtitle": "DeepSeek Harness 0.2.2-rc.1 · 标准工具循环/本地证据检索/时点核验",
            "description": "处理代码、文件和投资研究资料，适合大多数任务。Agent 会按需使用检索 (local_research / platform_cli)、盯盘 (market_watch)、邮件 (email_notify) 和技能工具。",
            "canvas_height": 420,
            "nodes": [
                {"id": "chat_input", "title": "用户对话与研究问题", "stage": "INPUT", "kind": "io", "configurable": False, "x": 32, "y": 136, "inputs": [], "outputs": ["QUERY"], "summary": "接收多轮会话上下文与研究问题"},
                {"id": "tool_local_context", "title": "DSH 0.2.2-rc.1 标准工具循环", "stage": "STANDARD LOOP", "kind": "tool", "configurable": False, "x": 335, "y": 136, "inputs": ["QUERY"], "outputs": ["EVIDENCE"], "summary": "按需调用 local_research / platform_cli / market_watch / email_notify 检索本地证据与实时行情"},
                {"id": "dsh_agent_core", "title": "1. DSH 标准模式核心 Agent", "stage": "STANDARD AGENT", "kind": "llm", "configurable": True, "model": "deepseek-flash", "x": 665, "y": 136, "inputs": ["QUERY", "EVIDENCE"], "outputs": ["ANSWER"], "summary": "按所选模型与思考强度对本地证据进行金融分析与引用校验"},
                {"id": "chat_output", "title": "Agent Chat 终端回复", "stage": "OUTPUT", "kind": "io", "configurable": False, "x": 995, "y": 136, "inputs": ["ANSWER"], "outputs": [], "summary": "输出带精确证据编号 [1]..[N] 的金融分析结论"},
            ],
            "wires": [
                ["chat_input", 0, "tool_local_context", 0],
                ["chat_input", 0, "dsh_agent_core", 0],
                ["tool_local_context", 0, "dsh_agent_core", 1],
                ["dsh_agent_core", 0, "chat_output", 0],
            ],
        },
        "ptc": {
            "id": "ptc",
            "name": "PTC 模式 (Programmatic Tool Calling)",
            "subtitle": "DSH 0.2.2-rc.1 PTC · run_code 编程式批量工具调用与结果汇总",
            "description": "包含标准模式的所有能力，支持通过 run_code 编程式批量调用工具，并对多标的实时行情、国债利差、三类标的排名与财报证据进行筛选、去重、统计或汇总。",
            "canvas_height": 460,
            "nodes": [
                {"id": "chat_input", "title": "用户批量投研指令", "stage": "INPUT", "kind": "io", "configurable": False, "x": 24, "y": 146, "inputs": [], "outputs": ["QUERY"], "summary": "输入需要跨标的批量扫描、筛选或汇总的投研问题"},
                {"id": "ptc_code_planner", "title": "1. PTC 编程式批量调用规划器", "stage": "PTC PLANNER", "kind": "llm", "configurable": True, "model": "deepseek-flash", "x": 300, "y": 146, "inputs": ["QUERY"], "outputs": ["RUN_CODE_SPEC"], "summary": "编排 run_code 异步批量调用计划，设定筛选阈值与统计口径"},
                {"id": "tool_ptc_runtime", "title": "DSH PTC Runtime (run_code 沙箱)", "stage": "PTC EXECUTOR", "kind": "tool", "configurable": False, "x": 590, "y": 146, "inputs": ["RUN_CODE_SPEC"], "outputs": ["BATCH_DATA"], "summary": "并发执行 tools.market_watch / tools.local_research / tools.platform_cli 并去重汇总"},
                {"id": "ptc_result_synthesizer", "title": "2. PTC 批量数据综合分析官", "stage": "PTC SYNTHESIS", "kind": "llm", "configurable": True, "model": "gpt-6.2-sol", "x": 880, "y": 146, "inputs": ["QUERY", "BATCH_DATA"], "outputs": ["ANSWER"], "summary": "对 PTC 沙箱聚合后的定量快照、利差与证据输出结构化分析报告"},
                {"id": "chat_output", "title": "Agent Chat 终端回复", "stage": "OUTPUT", "kind": "io", "configurable": False, "x": 1165, "y": 146, "inputs": ["ANSWER"], "outputs": [], "summary": "展示 PTC 批量调用审计轨与带引用编号 [1]..[N] 的结论"},
            ],
            "wires": [
                ["chat_input", 0, "ptc_code_planner", 0],
                ["ptc_code_planner", 0, "tool_ptc_runtime", 0],
                ["chat_input", 0, "ptc_result_synthesizer", 0],
                ["tool_ptc_runtime", 0, "ptc_result_synthesizer", 1],
                ["ptc_result_synthesizer", 0, "chat_output", 0],
            ],
        },
        "dsh-superagent-router": {
            "id": "dsh-superagent-router",
            "name": "dsh-superagent 主 Session",
            "subtitle": "dsh-superagent Router · 实时盯盘调度 (rooftop-market-watch) + 邮件提醒 (rooftop-email-notify)",
            "description": "dsh-superagent 的主 Session（路由与调度），负责拆解多维度盯盘与投研指令、监控 2 秒高频行情与中债 1Y/10Y 利差、核验持仓止盈止损纪律线，并联动加密 SMTP 发送提醒邮件。",
            "canvas_height": 480,
            "nodes": [
                {"id": "chat_input", "title": "用户盯盘/发信/投研指令", "stage": "INPUT", "kind": "io", "configurable": False, "x": 24, "y": 156, "inputs": [], "outputs": ["QUERY"], "summary": "接收实时盯盘、国债利差监控、三类标的排名或发送邮件指令"},
                {"id": "sa_router_planner", "title": "1. dsh-superagent 路由与调度主控", "stage": "ROUTER SESSION", "kind": "llm", "configurable": True, "model": "deepseek-flash", "x": 300, "y": 156, "inputs": ["QUERY"], "outputs": ["WATCH_MAIL_PLAN"], "summary": "解析监控范围、异动阈值与邮件投递策略，调度盯盘与发信 Skill"},
                {"id": "tool_superagent_skills", "title": "本机盯盘 + 邮件通知双技能引擎", "stage": "WATCH & MAIL SKILLS", "kind": "tool", "configurable": False, "x": 590, "y": 156, "inputs": ["WATCH_MAIL_PLAN"], "outputs": ["LIVE_SNAPSHOT"], "summary": "执行 rooftop-market-watch (2s行情/1Y&10Y国债/纪律线) 与 rooftop-email-notify (SMTP发信)"},
                {"id": "sa_router_synthesizer", "title": "2. dsh-superagent 盯盘与风控决策官", "stage": "SUPERAGENT VERDICT", "kind": "llm", "configurable": True, "model": "gpt-6.2-sol", "x": 880, "y": 156, "inputs": ["QUERY", "LIVE_SNAPSHOT"], "outputs": ["ANSWER"], "summary": "汇总实时行情、国债期限利差、持仓纪律突破与邮件投递状态，生成终审汇报"},
                {"id": "chat_output", "title": "Agent Chat 终端回复", "stage": "OUTPUT", "kind": "io", "configurable": False, "x": 1165, "y": 156, "inputs": ["ANSWER"], "outputs": [], "summary": "输出实时盯盘面板摘要、邮件投递回执与 [1]..[N] 证据引用"},
            ],
            "wires": [
                ["chat_input", 0, "sa_router_planner", 0],
                ["sa_router_planner", 0, "tool_superagent_skills", 0],
                ["chat_input", 0, "sa_router_synthesizer", 0],
                ["tool_superagent_skills", 0, "sa_router_synthesizer", 1],
                ["sa_router_synthesizer", 0, "chat_output", 0],
            ],
        },
        "dsh-superagent-worker": {
            "id": "dsh-superagent-worker",
            "name": "dsh-superagent 执行器",
            "subtitle": "dsh-superagent Worker · 高频盯盘扫描与即时 SMTP 邮件投递执行器",
            "description": "dsh-superagent 的执行器 Session，精简无冗余交互，专注执行 2 秒级行情扫描、中国 1Y/10Y 国债利差核验、债基/ETF/个股排名拉取与加密 SMTP 邮件即时发送。",
            "canvas_height": 420,
            "nodes": [
                {"id": "chat_input", "title": "执行器任务指令", "stage": "INPUT", "kind": "io", "configurable": False, "x": 32, "y": 136, "inputs": [], "outputs": ["TASK"], "summary": "接收高频盯盘扫描或邮件即时投递原子任务"},
                {"id": "tool_worker_watch_mail", "title": "2秒盯盘快照 + SMTP 邮件执行器", "stage": "WORKER TOOLS", "kind": "tool", "configurable": False, "x": 340, "y": 136, "inputs": ["TASK"], "outputs": ["WORKER_DATA"], "summary": "直连 market_watch_snapshot 与 email_notify_action 完成毫秒级核验与投递"},
                {"id": "sa_worker_executor", "title": "1. dsh-superagent 专项执行器核心", "stage": "WORKER AGENT", "kind": "llm", "configurable": True, "model": "deepseek-flash", "x": 665, "y": 136, "inputs": ["TASK", "WORKER_DATA"], "outputs": ["REPORT"], "summary": "高效输出盯盘异动表、国债10Y-1Y利差、持仓止盈止损状态与邮件送达回执"},
                {"id": "chat_output", "title": "Agent Chat 终端回复", "stage": "OUTPUT", "kind": "io", "configurable": False, "x": 995, "y": 136, "inputs": ["REPORT"], "outputs": [], "summary": "输出紧凑结构化执行器结果"},
            ],
            "wires": [
                ["chat_input", 0, "tool_worker_watch_mail", 0],
                ["chat_input", 0, "sa_worker_executor", 0],
                ["tool_worker_watch_mail", 0, "sa_worker_executor", 1],
                ["sa_worker_executor", 0, "chat_output", 0],
            ],
        },
        "minimal": {
            "id": "minimal",
            "name": "极简模式 (Minimal mode)",
            "subtitle": "DSH 0.2.2-rc.1 Minimal · 精简工具集与模型基础表现对比",
            "description": "使用精简基础检索工具集，适合低延迟快速问答，或测试和对比不同模型本身的基础推理表现。",
            "canvas_height": 380,
            "nodes": [
                {"id": "chat_input", "title": "快速问答输入", "stage": "INPUT", "kind": "io", "configurable": False, "x": 48, "y": 126, "inputs": [], "outputs": ["QUERY"], "summary": "输入快速问答或基准测试问题"},
                {"id": "minimal_core", "title": "1. DSH 极简模式核心 Agent", "stage": "MINIMAL AGENT", "kind": "llm", "configurable": True, "model": "deepseek-flash", "x": 510, "y": 126, "inputs": ["QUERY"], "outputs": ["ANSWER"], "summary": "单节点极速响应，适合测试模型原生推理表现"},
                {"id": "chat_output", "title": "Agent Chat 终端回复", "stage": "OUTPUT", "kind": "io", "configurable": False, "x": 965, "y": 126, "inputs": ["ANSWER"], "outputs": [], "summary": "输出极简回答"},
            ],
            "wires": [
                ["chat_input", 0, "minimal_core", 0],
                ["minimal_core", 0, "chat_output", 0],
            ],
        },
        "cordis": {
            "id": "cordis",
            "name": "创造模式 (Cordis Creator mode)",
            "subtitle": "DSH 0.2.2-rc.1 Cordis · 用对话定制 DSH 插件、创作者方法论 Skill 与投研工作流",
            "description": "用对话定制 DSH：组合RoofTop Lab实时盯盘、邮件通知、内置投研方法论 Skill 与提示词，构建你自己的投研模式。",
            "canvas_height": 420,
            "nodes": [
                {"id": "chat_input", "title": "定制需求与投研场景", "stage": "INPUT", "kind": "io", "configurable": False, "x": 32, "y": 136, "inputs": [], "outputs": ["SPEC"], "summary": "输入需要定制或组合的 Skill、插件或自动化工作流需求"},
                {"id": "tool_skill_registry", "title": "Cordis 插件与平台 Skill 目录", "stage": "CORDIS REGISTRY", "kind": "tool", "configurable": False, "x": 340, "y": 136, "inputs": ["SPEC"], "outputs": ["SKILL_CATALOG"], "summary": "加载 rooftop-market-watch / rooftop-email-notify 与内置结构化投研 Skill"},
                {"id": "cordis_architect", "title": "1. Cordis 创造模式架构师 Agent", "stage": "CORDIS ARCHITECT", "kind": "llm", "configurable": True, "model": "gpt-6.2-sol", "x": 665, "y": 136, "inputs": ["SPEC", "SKILL_CATALOG"], "outputs": ["DESIGN"], "summary": "编排自定义投研工作流、Cordis 配置或复合 Skill 执行方案"},
                {"id": "chat_output", "title": "Agent Chat 终端回复", "stage": "OUTPUT", "kind": "io", "configurable": False, "x": 995, "y": 136, "inputs": ["DESIGN"], "outputs": [], "summary": "输出可复用的工作流方案与投研结论"},
            ],
            "wires": [
                ["chat_input", 0, "tool_skill_registry", 0],
                ["chat_input", 0, "cordis_architect", 0],
                ["tool_skill_registry", 0, "cordis_architect", 1],
                ["cordis_architect", 0, "chat_output", 0],
            ],
        },
    },
}


def load_workflow_state() -> dict[str, Any]:
    """Load persisted workflow definitions and merge with default ComfyUI templates."""
    state = copy.deepcopy(DEFAULT_WORKFLOW_TEMPLATES)
    saved = None
    if CONFIG_PATH.is_file():
        try:
            saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            saved = None
    else:
        try:
            from . import on_demand_remote
            if on_demand_remote.is_live_remote_enabled():
                saved = on_demand_remote.get_remote_default_workflows()
        except Exception:
            saved = None
    if isinstance(saved, dict):
        try:
            if saved.get("active_event_graph_workflow") in state["event_graph"]:
                state["active_event_graph_workflow"] = saved["active_event_graph_workflow"]
            if saved.get("active_agent_chat_workflow") in state["agent_chat"]:
                state["active_agent_chat_workflow"] = saved["active_agent_chat_workflow"]
            for domain in ("event_graph", "agent_chat"):
                saved_dom = saved.get(domain)
                if not isinstance(saved_dom, dict):
                    continue
                for wf_id, wf_def in state[domain].items():
                    saved_wf = saved_dom.get(wf_id)
                    if not isinstance(saved_wf, dict):
                        continue
                    node_models = saved_wf.get("node_models") or {}
                    if isinstance(node_models, dict):
                        for node in wf_def["nodes"]:
                            if node.get("configurable") and node["id"] in node_models:
                                raw_m = str(node_models[node["id"]]).strip()
                                m = LEGACY_API_ID_MAP.get(raw_m, raw_m)
                                if m in API_BY_ID:
                                    node["model"] = m
        except Exception:
            pass
    return {
        "apis": LLM_API_CATALOG,
        "active_event_graph_workflow": state["active_event_graph_workflow"],
        "active_agent_chat_workflow": state["active_agent_chat_workflow"],
        "event_graph": state["event_graph"],
        "agent_chat": state["agent_chat"],
        "api_policy": _get_api_policy(),
    }


def _get_api_policy() -> dict[str, Any]:
    from .event_forecast_cache import EVENT_FORECAST_API_POLICY
    return EVENT_FORECAST_API_POLICY


def save_workflow_state(payload: dict[str, Any]) -> dict[str, Any]:
    """Persist user-customized per-node LLM assignments for Event Graph & Agent Chat workflows."""
    from .event_forecast_cache import ANTI_REVERSE_PROXY_POLICY_ERROR, enforce_event_forecast_api_policy

    if not isinstance(payload, dict):
        raise ValueError("工作流配置格式无效")
    enforce_event_forecast_api_policy(payload, strict_workflow_models=True)
    current = load_workflow_state()
    if payload.get("active_event_graph_workflow") in current["event_graph"]:
        current["active_event_graph_workflow"] = payload["active_event_graph_workflow"]
    if payload.get("active_agent_chat_workflow") in current["agent_chat"]:
        current["active_agent_chat_workflow"] = payload["active_agent_chat_workflow"]

    for domain in ("event_graph", "agent_chat"):
        dom_in = payload.get(domain)
        if not isinstance(dom_in, dict):
            continue
        for wf_id, wf_in in dom_in.items():
            if wf_id not in current[domain] or not isinstance(wf_in, dict):
                continue
            target_wf = current[domain][wf_id]
            node_models = wf_in.get("node_models")
            if isinstance(node_models, dict):
                for node in target_wf["nodes"]:
                    if node.get("configurable") and node["id"] in node_models:
                        raw_chosen = str(node_models[node["id"]]).strip()
                        chosen = LEGACY_API_ID_MAP.get(raw_chosen, raw_chosen)
                        if chosen not in API_BY_ID:
                            raise ValueError(ANTI_REVERSE_PROXY_POLICY_ERROR)
                        node["model"] = chosen
            elif isinstance(wf_in.get("nodes"), list):
                by_id = {n.get("id"): n.get("model") for n in wf_in["nodes"] if isinstance(n, dict)}
                for node in target_wf["nodes"]:
                    if node.get("configurable") and node["id"] in by_id:
                        raw_chosen = str(by_id[node["id"]]).strip()
                        chosen = LEGACY_API_ID_MAP.get(raw_chosen, raw_chosen)
                        if chosen not in API_BY_ID:
                            raise ValueError(ANTI_REVERSE_PROXY_POLICY_ERROR)
                        node["model"] = chosen

    serializable = {
        "active_event_graph_workflow": current["active_event_graph_workflow"],
        "active_agent_chat_workflow": current["active_agent_chat_workflow"],
        "event_graph": {
            wf_id: {"node_models": {n["id"]: n["model"] for n in wf["nodes"] if n.get("configurable")}}
            for wf_id, wf in current["event_graph"].items()
        },
        "agent_chat": {
            wf_id: {"node_models": {n["id"]: n["model"] for n in wf["nodes"] if n.get("configurable")}}
            for wf_id, wf in current["agent_chat"].items()
        },
    }
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(serializable, ensure_ascii=False, indent=2), encoding="utf-8")
    return load_workflow_state()


save_workflow_configs = save_workflow_state


WORKFLOW_ID_ALIASES: dict[str, str] = {
    "standard": "deepseek_harness",
    "dsh": "deepseek_harness",
    "deepseek_harness": "deepseek_harness",
    "ptc": "ptc",
    "dsh-ptc": "ptc",
    "dsh-superagent": "dsh-superagent-router",
    "dsh_superagent": "dsh-superagent-router",
    "dsh-superagent-router": "dsh-superagent-router",
    "dsh_superagent_router": "dsh-superagent-router",
    "dsh-superagent-worker": "dsh-superagent-worker",
    "dsh_superagent_worker": "dsh-superagent-worker",
    "minimal": "minimal",
    "dsh-minimal": "minimal",
    "cordis": "cordis",
    "dsh-cordis": "cordis",
    "creator": "cordis",
}


def get_workflow_node_models(domain: str, workflow_id: str | None = None) -> tuple[str, dict[str, str], dict[str, Any]]:
    """Return `(resolved_workflow_id, {node_id: api_id}, workflow_dict)`."""
    state = load_workflow_state()
    dom = state.get(domain) or {}
    default_key = state["active_event_graph_workflow"] if domain == "event_graph" else state["active_agent_chat_workflow"]
    normalized = WORKFLOW_ID_ALIASES.get(str(workflow_id or "").strip().lower(), workflow_id) if domain == "agent_chat" else workflow_id
    wf_id = normalized if (normalized and normalized in dom) else default_key
    wf = dom[wf_id]
    mapping = {n["id"]: n["model"] for n in wf["nodes"] if n.get("configurable")}
    return wf_id, mapping, wf


def invoke_workflow_node(
    domain: str,
    workflow_id: str | None,
    node_id: str,
    messages: list[dict[str, str]],
    *,
    purpose: str = "chat",
    max_output_tokens: int | None = None,
    override_api_id: str | None = None,
    thinking_effort: str | None = None,
) -> dict[str, Any]:
    """Invoke the exact LLM API configured for `(domain, workflow_id, node_id)` via Data Backend."""
    from .event_forecast_cache import validate_backend_workflow_model_id

    if override_api_id is not None and str(override_api_id).strip():
        validate_backend_workflow_model_id(override_api_id, allow_modes=(domain != "event_graph"))
    wf_id, mapping, wf = get_workflow_node_models(domain, workflow_id)
    norm_override = LEGACY_API_ID_MAP.get(str(override_api_id).strip(), str(override_api_id).strip()) if override_api_id else None
    if norm_override and norm_override in ROUTE_TO_API_ID:
        norm_override = ROUTE_TO_API_ID[norm_override]
    mapped_id = mapping.get(node_id, "deepseek-flash")
    mapped_id = LEGACY_API_ID_MAP.get(mapped_id, mapped_id)
    api_id = norm_override if (norm_override and norm_override in API_BY_ID) else mapped_id
    api_spec = API_BY_ID.get(api_id, API_BY_ID["deepseek-flash"])
    route_id = api_spec["route_id"]
    node_obj = next((n for n in wf["nodes"] if n["id"] == node_id), {"id": node_id, "title": node_id})

    fallback_order = [route_id] + [item["route_id"] for item in LLM_API_CATALOG if item["route_id"] != route_id]
    if "default-deepseek-flash" not in fallback_order:
        fallback_order.append("default-deepseek-flash")
    last_exc: Exception | None = None
    for candidate_route in fallback_order:
        cand_api_id = ROUTE_TO_API_ID.get(candidate_route, "deepseek-flash")
        thinking_cfg = normalize_model_thinking_param(cand_api_id, thinking_effort)
        official_tokens = int(thinking_cfg["max_output_tokens"])
        hard_cap = int(thinking_cfg["hard_max_output_tokens"])
        if max_output_tokens is None:
            effective_max_tokens = official_tokens
        else:
            effective_max_tokens = min(hard_cap, max(official_tokens, int(max_output_tokens)))
        call_id = None
        settled = False
        if cand_api_id == "deepseek-flash":
            status = llm_budget.status()
            if status.get("available"):
                payload_bytes = json.dumps({
                    "model": "deepseek-flash",
                    "messages": messages,
                    "stream": False,
                    "thinking": thinking_cfg.get("thinking") or {"type": "disabled"},
                    "max_tokens": min(effective_max_tokens, llm_budget.HARD_MAX_OUTPUT_TOKENS),
                }, ensure_ascii=False).encode("utf-8")
                try:
                    call_id = llm_budget.reserve(payload_bytes)["id"]
                except Exception:
                    call_id = None
        try:
            invoke_kwargs: dict[str, Any] = {
                "model_ids": [candidate_route],
                "max_output_tokens": effective_max_tokens,
            }
            if thinking_cfg["reasoning_effort"] is not None:
                invoke_kwargs["reasoning_effort"] = thinking_cfg["reasoning_effort"]
            if thinking_cfg["thinking"] is not None:
                invoke_kwargs["thinking"] = thinking_cfg["thinking"]
            res = backend.invoke(purpose, messages, **invoke_kwargs)
            content = (res.get("content") or "").strip()
            if not content:
                if call_id:
                    settled = True
                    llm_budget.hold(call_id, "EMPTY_OUTPUT")
                continue
            accounting = {"provider_usage": res.get("usage") or {}, "provider_model": res.get("model"), "cost_cny": None}
            if call_id:
                settled = True
                try:
                    accounting = llm_budget.settle(call_id, res.get("usage") or {"prompt_tokens": 256, "completion_tokens": 256})
                except Exception:
                    pass
            try:
                from . import api_usage
                prompt_chars = sum(len(str(m.get("content") or "")) for m in messages)
                billed = api_usage.record_usage_event(
                    cand_api_id,
                    res.get("usage") or {},
                    preset=wf_id,
                    purpose=purpose,
                    prompt_chars=prompt_chars,
                    completion_chars=len(content),
                    status="SUCCESS",
                    server_billing=res.get("billing") if isinstance(res.get("billing"), dict) else None,
                )
                accounting["cost_cny"] = billed.get("cost_cny")
                accounting["balance_cny"] = billed.get("balance_cny")
                if accounting.get("cost_upper_bound_cny") is None:
                    accounting["cost_upper_bound_cny"] = billed.get("cost_cny")
            except Exception:
                pass
            actual_spec = API_BY_ID.get(cand_api_id, api_spec)
            return {
                "content": content,
                "model": actual_spec["id"],
                "model_label": actual_spec["label"],
                "short_label": actual_spec["short_label"],
                "route_id": candidate_route,
                "node_id": node_id,
                "node_title": node_obj.get("title", node_id),
                "workflow_id": wf_id,
                "thinking_effort": thinking_cfg["normalized_effort"],
                "thinking_api_field": thinking_cfg["api_field"],
                "max_output_tokens": effective_max_tokens,
                "usage": res.get("usage") or {},
                "accounting": accounting,
            }
        except Exception as exc:
            if call_id and not settled:
                try:
                    llm_budget.settle(call_id, {"prompt_tokens": 0, "completion_tokens": 0})
                except Exception:
                    pass
            last_exc = exc
            continue
    raise RuntimeError(f"节点 {node_obj.get('title', node_id)} 调用 {api_spec['label']} 失败: {last_exc}")


def execute_agent_chat_architecture(
    workflow_id: str | None,
    history: list[dict[str, str]],
    context: dict[str, Any],
    *,
    preferred_model: str | None = None,
    thinking_effort: str | None = None,
    permission_mode: str = "workspace-write",
    plan_mode: bool = False,
    lang: str = "zh",
) -> dict[str, Any]:
    """Execute a DSH 0.2.2-rc.1 preset or Agent Chat architecture with per-node LLM API routing."""
    from . import superagent_skills

    wf_id, mapping, wf_def = get_workflow_node_models("agent_chat", workflow_id)
    preset_id = "standard" if wf_id == "deepseek_harness" else wf_id
    query = history[-1]["content"] if history else ""
    sources = context.get("sources") or []
    evidence_text = "\n".join(
        f"[{s.get('id', i+1)}] {s.get('title','资料')} (时点:{s.get('as_of','未知')}, 引用:{s.get('ref','')}): {json.dumps(s.get('facts', {}), ensure_ascii=False)[:320]}"
        for i, s in enumerate(sources[:10])
    ) or "当前查询暂无匹配的本地数据库记录，请明确说明缺失并基于公开逻辑分析。"

    tool_results: list[dict[str, Any]] = []
    live_watch_md = ""
    mail_result_md = ""

    wants_watch = (
        wf_id in ("dsh-superagent-router", "dsh-superagent-worker", "ptc")
        or any(kw in query for kw in ("盯盘", "实时", "国债", "收益率", "利差", "持仓", "纪律", "止损", "止盈", "异动", "排名", "/watch"))
    )
    wants_mail = any(kw in query for kw in ("邮件", "发信", "邮箱", "发送提醒", "发送简报", "smtp", "SMTP", "/mail"))

    if wants_watch and wf_id != "minimal":
        try:
            snap = superagent_skills.market_watch_snapshot(
                include_yields=True,
                include_portfolio=True,
                include_alerts=True,
                include_rankings=(wf_id in ("ptc", "dsh-superagent-router", "dsh-superagent-worker")),
                threshold_pct=2.0,
            )
            tool_results.append({"tool": "market_watch", "summary": snap.get("summary")})
            live_watch_md = superagent_skills.format_market_digest(snap)
        except Exception as exc:
            live_watch_md = f"（实时盯盘快照读取提示：{exc}）"

    if wants_mail and wf_id != "minimal":
        send_requested = any(kw in query for kw in ("发送", "发邮件", "发信", "通知我", "发给我", "投递", "digest", "send"))
        try:
            if send_requested and not plan_mode and permission_mode != "read-only":
                m_res = superagent_skills.email_notify_action(action="market_digest", send_now=True)
                tool_results.append({"tool": "email_notify", "action": "market_digest", "queued": m_res.get("queued"), "delivery": m_res.get("delivery")})
                mail_result_md = (
                    f"【本机加密 SMTP 邮件通知执行回执】\n"
                    f"- 动作：`market_digest`（实时盯盘+国债利差+持仓纪律简报）\n"
                    f"- 入队状态：`{m_res.get('queued')}`（主题：{m_res.get('subject')}）\n"
                    f"- 投递结果：`{json.dumps(m_res.get('delivery', {}), ensure_ascii=False)}`\n"
                    f"- SMTP 状态：`configured={m_res.get('smtp', {}).get('configured')}, send_enabled={m_res.get('smtp', {}).get('send_enabled')}`"
                )
            else:
                st_res = superagent_skills.email_notify_action(action="status")
                tool_results.append({"tool": "email_notify", "action": "status", "smtp": st_res.get("smtp")})
                gate_reason = (
                    "当前处于 DSH 计划模式 (Plan Mode)，仅查询邮箱状态并生成发信计划，未直接执行外部发信。"
                    if plan_mode
                    else (
                        "当前权限模式为「仅可查看 (Read Only)」，已拦截外部发信操作；如需发送请切换为「工作区内修改」或「完全权限 (Full access)」。"
                        if (send_requested and permission_mode == "read-only")
                        else "已查询本机 SMTP 邮箱配置与发件箱队列状态。"
                    )
                )
                mail_result_md = (
                    f"【本机加密 SMTP 邮箱状态】\n"
                    f"- 说明：{gate_reason}\n"
                    f"- SMTP 配置：`{json.dumps(st_res.get('smtp', {}), ensure_ascii=False)}`\n"
                    f"- 最近发件箱记录数：`{len(st_res.get('outbox') or [])}`"
                )
        except Exception as exc:
            mail_result_md = f"（邮件服务状态提示：{exc}）"

    combined_context = evidence_text
    if live_watch_md:
        combined_context += f"\n\n【本机 2 秒级实时盯盘快照 (`rooftop-market-watch`)】\n{live_watch_md}"
    if mail_result_md:
        combined_context += f"\n\n{mail_result_md}"
    manual_excerpts_md = ""
    try:
        from . import user_manual
        manual_excerpts_md = user_manual.format_manual_excerpts_context(query)
        if manual_excerpts_md:
            combined_context += f"\n\n{manual_excerpts_md}"
    except Exception:
        manual_excerpts_md = ""

    raw_effort = str(thinking_effort or "max").strip().lower() or "max"
    effort_note = {
        "off": "【DSH reasoningEffort=off (关闭推理)】请直接聚焦核心结论，精简推导步骤，快速直达答案。",
        "disabled": "【DSH reasoningEffort=off (thinking.type=disabled)】请直接聚焦核心结论，精简推导步骤。",
        "enabled": "【DSH reasoningEffort=high (thinking.type=enabled)】已开启深度思考链，请展开因果推导与证据核对。",
        "low": "【DSH reasoningEffort=low（轻度推理）】请快速响应，聚焦核心结论与关键定量依据。",
        "medium": "【reasoning.effort=medium（中度推理）】请平衡速度与推理深度，保持完整证据核对。",
        "high": "【DSH reasoningEffort=high（均衡高强度推理）】请针对问题提供完整的因果传导、反事实检验与边界条件推导。",
        "xhigh": "【reasoning.effort=xhigh（极高推理）】请针对复杂问题提供极高推理深度，梳理二阶传导、资金博弈与尾部证伪条件。",
        "max": "【DSH reasoningEffort=max（Max 最大推理强度）】请以最高推理深度严谨推演核心逻辑、边界条件与风险纪律，但最终面向用户的正文需结构清晰、精炼直达要点（避免冗长重复）。",
    }.get(raw_effort, "")

    plan_prefix = (
        "【DSH Plan Mode（计划模式已启用）】请先输出结构化的分步【执行计划 (Execution Plan)】，列出：1. 研究/监控目标；2. 所需数据源与工具 (`market_watch` / `email_notify` / `local_research`)；3. 风险与纪律检查点；4. 待确认操作。不要直接执行未授权写操作。\n"
        if plan_mode
        else ""
    )
    perm_prefix = f"【DSH 0.2.2-rc.1 运行态：preset={preset_id}, permission={permission_mode}, plan_mode={plan_mode}】\n"

    is_en = str(lang or "zh").strip().lower() == "en"
    lang_directive = (
        "[OUTPUT LANGUAGE: ENGLISH]\n"
        "You MUST write your entire response in clear, natural, professional English. "
        "Use (Fact), (Opinion), or (Hypothesis) markers. "
        "Only keep original Chinese news/research-report titles/excerpts if quoting source [N] verbatim; "
        "translate all analysis, headings, metrics explanations, and conclusions into English.\n"
        if is_en
        else ""
    )

    calls: list[dict[str, Any]] = []
    try:
        from .chat import _purpose_prompt as _chat_purpose_prompt
        session_system_prompt = _chat_purpose_prompt("chat", lang=lang)
    except Exception:
        from . import user_manual
        session_system_prompt = user_manual.build_system_prompt_manual_block(lang=lang)

    def call_node(node_id: str, prompt_text: str) -> str:
        norm_pref = LEGACY_API_ID_MAP.get(str(preferred_model).strip(), str(preferred_model).strip()) if preferred_model else None
        override = norm_pref if (norm_pref in API_BY_ID) else None
        raw_mapped = mapping.get(node_id, "deepseek-flash")
        target_api_id = override or LEGACY_API_ID_MAP.get(raw_mapped, raw_mapped)
        node_thinking = normalize_model_thinking_param(target_api_id, raw_effort or None)
        full_prompt = f"{lang_directive}{perm_prefix}{plan_prefix}{effort_note}\n{prompt_text}".strip()
        node_messages = (
            [{"role": "system", "content": session_system_prompt}, {"role": "user", "content": full_prompt}]
            if session_system_prompt
            else [{"role": "user", "content": full_prompt}]
        )
        res = invoke_workflow_node(
            "agent_chat", wf_id, node_id,
            node_messages,
            purpose="chat", max_output_tokens=None,
            override_api_id=override,
            thinking_effort=node_thinking["normalized_effort"],
        )
        calls.append({
            "node_id": node_id,
            "node_title": res["node_title"],
            "model": res["model"],
            "model_label": res["model_label"],
            "short_label": res["short_label"],
            "thinking_effort": res.get("thinking_effort", node_thinking["normalized_effort"]),
            "thinking_api_field": res.get("thinking_api_field", node_thinking["api_field"]),
            "max_output_tokens": res.get("max_output_tokens", node_thinking["max_output_tokens"]),
            "accounting": res.get("accounting") or {},
        })
        return res["content"]

    if wf_id == "deepseek_harness":
        ans = call_node(
            "dsh_agent_core",
            f"你是RoofTop Lab DeepSeek Harness 0.2.2-rc.1 标准模式 Agent（只分析不下单，引用本地证据使用 [1] 编号，明确标注（事实）、（观点）或（待验证假设））。\n本地证据与实时快照：\n{combined_context}\n\n用户问题：{query}",
        )
    elif wf_id == "ptc":
        ptc_plan = call_node(
            "ptc_code_planner",
            f"作为 DSH 0.2.2-rc.1 PTC 模式（Programmatic Tool Calling）规划器，针对用户问题设计 `run_code` 编程式批量工具调用与数据筛选汇总方案（简明列出伪代码/TypeScript调用逻辑与筛选口径，3-5行）：\n问题：{query}\n已采集批量数据摘要：\n{combined_context[:1400]}",
        )
        ans = call_node(
            "ptc_result_synthesizer",
            f"作为 DSH PTC 模式综合分析官，基于 `run_code` 批量聚合后的行情、国债利差、持仓纪律与研究证据，输出去重筛选后的结构化定量分析报告（保留 [1] 证据编号）：\n【PTC 批量调用逻辑】\n{ptc_plan}\n\n【批量聚合数据与证据】\n{combined_context}\n\n用户问题：{query}",
        )
    elif wf_id == "dsh-superagent-router":
        router_plan = call_node(
            "sa_router_planner",
            f"作为 `dsh-superagent 主 Session` (`dsh-superagent-router`) 路由与调度主控，解析用户的盯盘/投研/邮件通知需求，明确 `rooftop-market-watch` 与 `rooftop-email-notify` 的调度指令与风控阈值（3-4句话）：\n用户指令：{query}\n实时盯盘与邮箱快照：\n{combined_context[:1500]}",
        )
        ans = call_node(
            "sa_router_synthesizer",
            f"作为 `dsh-superagent 主 Session` 决策官，综合路由计划、本机 2 秒实时行情、中债 1Y/10Y 收益率与利差、持仓止盈止损纪律线状态以及加密 SMTP 邮件通知回执，向用户输出完整、结构化的盯盘与投研汇报（保留 [1] 引用编号，如实报告邮件发送或权限状态）：\n【主 Session 调度计划】\n{router_plan}\n\n【本机实时盯盘与邮件回执】\n{combined_context}\n\n用户指令：{query}",
        )
    elif wf_id == "dsh-superagent-worker":
        ans = call_node(
            "sa_worker_executor",
            f"作为 `dsh-superagent 执行器` (`dsh-superagent-worker`)，直接基于 `rooftop-market-watch` 与 `rooftop-email-notify` 的本机执行结果，高效输出：1. 核心指数与自选实时行情；2. 中国国债 1Y/5Y/10Y/30Y 收益率及 10Y-1Y 期限利差；3. 持仓止盈止损纪律线触发情况；4. 邮件投递状态与投资建议（保留 [1] 引用编号，只分析不下单）：\n【执行器采集数据】\n{combined_context}\n\n任务指令：{query}",
        )
    elif wf_id == "minimal":
        minimal_ctx = evidence_text[:1500]
        if manual_excerpts_md:
            minimal_ctx += f"\n\n{manual_excerpts_md}"
        ans = call_node(
            "minimal_core",
            f"你是 DSH 0.2.2-rc.1 极简模式 (Minimal mode) Agent。请基于以下基础证据简洁直接回答问题（引用 [1] 编号）：\n{minimal_ctx}\n\n问题：{query}",
        )
    else:
        # cordis (Creator mode)
        from . import local_skills, skill_graph
        from .skill_catalogue import list_skills
        infra_names = [s["base_slug"] for s in local_skills.list_infra_skills().get("items", [])]
        if not infra_names:
            infra_names = [s["name"] for s in list_skills().get("skills", []) if s.get("kind") == "infra"]
        hub_items = skill_graph.list_unified_skills().get("items", [])
        official_names = [it["base_slug"] for it in hub_items if it.get("domain") == local_skills.OFFICIAL_DOMAIN]
        user_names = [local_skills.strip_domain_suffix(it["name"]) for it in hub_items if it.get("domain") == local_skills.USER_DOMAIN]
        official_clean = [local_skills.strip_domain_suffix(n) for n in official_names]
        infra_clean = [local_skills.strip_domain_suffix(n) for n in infra_names]
        skills_summary = (
            f"infra({', '.join(infra_clean)}); "
            f"official({', '.join(official_clean)}); "
            f"local({', '.join(user_names) or 'none'})"
        )
        ans = call_node(
            "cordis_architect",
            f"你是 DSH 0.2.2-rc.1 创造模式 (`cordis` Creator mode) 架构师。你可以组合RoofTop Lab内置与本地 Skill（{skills_summary}，含 `rooftop-market-watch`、`rooftop-email-notify` 及官方推荐策略/数据分析/工具类与本地 Skill）与 `@deepseek-ai/cordis` 插件，为用户定制专属投研模式或回答研究问题（保留 [1] 引用）：\n本地上下文：\n{combined_context}\n\n用户需求：{query}",
        )

    trace_md = "\n".join(f"- **{c['node_title']}**: `{c['model_label']}`" for c in calls) if is_en else "\n".join(f"- **{c['node_title']}**：`{c['model_label']}`" for c in calls)
    if is_en:
        mode_badge = f"DSH {preset_id} · Permission: {permission_mode}{' · Plan Mode' if plan_mode else ''}"
        final_content = f"### 🧩 Architecture Execution Audit: {wf_def['name']} (`{mode_badge}`)\n{trace_md}\n\n---\n\n{ans}"
    else:
        mode_badge = f"DSH {preset_id} · 权限:{permission_mode}{' · 计划模式' if plan_mode else ''}"
        final_content = f"### 🧩 架构执行审计轨：{wf_def['name']} (`{mode_badge}`)\n{trace_md}\n\n---\n\n{ans}"
    models_summary = " → ".join(f"{c['short_label']}" for c in calls)
    total_cost_cny = round(sum(float((c.get("accounting") or {}).get("cost_cny") or 0.0) for c in calls), 6)
    return {
        "content": final_content,
        "model": f"{wf_def['name']} ({models_summary})",
        "accounting": {"calls": len(calls), "cost_cny": total_cost_cny, "cost_upper_bound_cny": total_cost_cny},
        "harness": {
            "engine": "deepseek-harness",
            "version": "0.2.2-rc.1",
            "preset": preset_id,
            "permission_mode": permission_mode,
            "plan_mode": plan_mode,
            "workflow_id": wf_id,
            "workflow_name": wf_def["name"],
            "model_calls": calls,
            "tool_results": tool_results,
        },
    }


