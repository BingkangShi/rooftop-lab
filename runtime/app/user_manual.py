"""Client User Manual Discovery, System-Prompt Relative-Path Injection & On-Demand Retrieval (RoofTop Lab).

All user manual Markdown documents live under the fixed relative directory `doc/user_manual/`
inside the client install folder (both in source checkout and in packaged macOS `.app` / Windows installs).

Every new Agent Chat session injects the relative paths of all manual documents into its system prompt
so the Agent knows exactly which document covers each feature, UI entry point, parameter, and billing rule,
and automatically loads matching excerpts whenever the user asks how to use the client.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import sys
from typing import Any

PRODUCT_NAME = "RoofTop Lab"
MANUAL_REL_DIR = "doc/user_manual"

# Keyword-to-manual-file routing hints for fast, accurate excerpt injection
DOC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "00_INDEX.md": ("目录", "快捷键", "find", "ctrl+k", "导航", "功能总览", "有哪些功能", "怎么用", "说明书", "手册"),
    "01_OVERVIEW_AND_AUTOWATCH.md": ("总览", "大盘", "行情条", "国债收益率", "自动盯盘", "运行中的策略", "策略总收益", "历史运行记录", "持仓市值", "浮动盈亏", "纪律线", "止损红线", "止盈线", "筹码分布", "持仓风控", "当前收益"),
    "02_INVESTMENT_TARGETS.md": ("投资标的分析", "标的分析", "债基", "底层资产穿透", "久期", "杠杆", "etf", "三风格", "赛道", "个股", "选股排名", "诊断档案"),
    "03_BACKTEST_SANDBOX.md": ("回测", "因子回测", "策略回测", "skill 回测", "skill回测", "因子skill回测", "数据分析方法", "策略参考库", "rank ic", "icir", "半衰期", "五分位", "夏普", "最大回撤", "止盈", "止损", "移动止损", "调仓", "滑点", "样本外", "walk_forward", "脏数据", "散点图"),
    "04_EVENT_RESEARCH_AND_LIBRARY.md": ("事件研究", "事件预测", "情景推演", "事件图", "时间-价格", "财经资料库", "知识图谱", "graph", "list", "filters", "直方图", "时间轴", "严格匹配", "语义匹配"),
    "05_AGENT_CHAT_GUIDE.md": ("agent chat", "对话", "标准模式", "ptc", "run_code", "superagent", "主 session", "执行器", "极简模式", "创造模式", "cordis", "模型", "deepseek", "gpt-6", "思考强度", "推理等级", "off", "low", "high", "max", "权限", "仅可查看", "工作区内修改", "完全权限", "自动审查", "计划模式", "plan", "快捷指令", "斜杠", "历史会话", "新会话", "归档", "回退", "前往回测"),
    "06_SKILLS_AND_WORKFLOWS.md": ("skill", "skills", "官方推荐", "本地", "工具类", "数据分析", "新建 skill", "导入文件夹", "编辑标签", "skill.md", "一键回测", "仅保存在本机"),
    "07_MANAGEMENT_AND_API_USAGE.md": ("管理", "研究池", "自选股", "持仓管理", "api 用量", "api用量", "余额", "剩余资金", "计费", "充值", "购买", "开发者", "微信", "支付宝", "信用卡", "柱状图", "token", "单价", "账单", "csv", "工作流配置", "架构配置"),
    "08_SETTINGS_AND_ACCOUNT.md": ("设置", "数据更新频率", "更新频率", "轮询", "外观", "主题", "暗色", "浅蓝", "语言", "english", "红涨绿跌", "绿涨红跌", "盯盘通知", "微信通知", "飞书", "邮件", "smtp", "软件更新", "新手教程", "新手引导", "账户", "会员", "订阅", "客服", "工单"),
}

USAGE_INTENT_RE = re.compile(
    r"(怎么|如何|在哪|哪里|入口|步骤|说明|手册|教程|介绍|区别|差异|作用|是什么|意思|开启|关闭|设置|配置|切换|导入|导出|购买|充值|余额|计费|费用|单价|支付|微信|支付宝|信用卡|快捷键|模式|思考强度|权限|计划|回测|盯盘|skill|资料库|工作流|总览|标的分析|事件图|研究池|持仓|通知|更新|客服|归档|回退)",
    re.IGNORECASE,
)


def install_root() -> Path:
    """Resolve the client install root directory cleanly in both frozen bundles and dev checkouts."""
    candidates: list[Path] = []
    overlay_env = os.environ.get("ARGUS_OTA_OVERLAY_DIR", "").strip()
    if overlay_env:
        candidates.append(Path(overlay_env).resolve())
    env_bundle = os.environ.get("ARGUS_BUNDLE_RESOURCES_DIR", "").strip()
    if env_bundle:
        candidates.append(Path(env_bundle).resolve())
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            mp = Path(meipass).resolve()
            candidates.append(mp)
            if mp.name == "Frameworks":
                candidates.append(mp.parent / "Resources")
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir)
        candidates.append(exe_dir.parent / "Resources")
        candidates.append(exe_dir.parent / "Frameworks")
    repo_root = Path(__file__).resolve().parents[1]
    candidates.append(repo_root)
    for root in candidates:
        if (root / MANUAL_REL_DIR).is_dir():
            return root
    return repo_root


def manual_root() -> Path:
    return install_root() / MANUAL_REL_DIR


def _extract_title(md_path: Path) -> str:
    try:
        for line in md_path.read_text(encoding="utf-8").splitlines()[:8]:
            s = line.strip()
            if s.startswith("# "):
                return s[2:].strip()
    except Exception:
        pass
    return md_path.stem


def list_manual_files() -> list[dict[str, str]]:
    """Return sorted list of all client manual docs with exact relative paths (`doc/user_manual/...`)."""
    root = manual_root()
    if not root.is_dir():
        return []
    out: list[dict[str, str]] = []
    for p in sorted(root.glob("*.md")):
        rel = f"{MANUAL_REL_DIR}/{p.name}"
        out.append({
            "filename": p.name,
            "relative_path": rel,
            "title": _extract_title(p),
        })
    return out


def read_manual_file(relative_path: str) -> str:
    """Read a single manual markdown document safely by relative path under `doc/user_manual/`."""
    norm = str(relative_path or "").replace("\\", "/").lstrip("./")
    if not norm.startswith(MANUAL_REL_DIR + "/") or ".." in norm:
        raise ValueError("仅允许读取 doc/user_manual/ 目录下的客户端使用手册文档")
    name = norm[len(MANUAL_REL_DIR) + 1 :]
    if "/" in name or not name.endswith(".md"):
        raise ValueError("无效的手册文档文件名")
    target = (manual_root() / name).resolve()
    if target.parent != manual_root().resolve() or not target.is_file():
        raise FileNotFoundError(f"未找到使用手册文档：{norm}")
    return target.read_text(encoding="utf-8")


def build_system_prompt_manual_block(*, lang: str = "zh") -> str:
    """Build the system-prompt manifest block listing ALL relative paths of client manual docs."""
    docs = list_manual_files()
    if not docs:
        return ""
    is_en = str(lang or "zh").strip().lower() == "en"
    if is_en:
        lines = [
            f"\n[Client User Manual Index ({PRODUCT_NAME} Install Directory)]",
            "All official user manuals are stored at fixed relative paths inside the client install folder. "
            "Whenever the user asks where a feature is, how to use a module, what parameters/charts mean, "
            "how Agent Chat modes/models/permissions work, or how API usage billing works, consult the matching manual file(s) below and cite accurate UI labels & steps:",
        ]
        for item in docs:
            lines.append(f"- `{item['relative_path']}` — {item['title']}")
        return "\n".join(lines)

    lines = [
        f"\n【{PRODUCT_NAME}客户端官方使用手册目录（固定相对路径，位于客户端安装目录）】",
        "当用户询问客户端任何功能入口、界面布局、按钮位置、回测参数与图表含义、Agent Chat 模式/模型/思考强度/权限/计划差异、Skills 用法、设置项或 API 用量计费规则时，请优先查阅以下对应相对路径的说明文档并严格按文档中的真实界面名称和步骤作答（切勿编造不存在的菜单或已移除的页面）：",
    ]
    for item in docs:
        lines.append(f"- `{item['relative_path']}`：{item['title']}")
    return "\n".join(lines)


def retrieve_relevant_manual_excerpts(query: str, *, max_files: int = 2, max_chars: int = 4200) -> list[dict[str, str]]:
    """Match user query against local client user manuals and return grounded excerpts."""
    q = str(query or "").strip()
    if not q:
        return []
    q_lower = q.lower()
    docs = list_manual_files()
    if not docs:
        return []

    scored: list[tuple[int, dict[str, str]]] = []
    explicit_path_hit = MANUAL_REL_DIR in q_lower
    has_usage_intent = explicit_path_hit or bool(USAGE_INTENT_RE.search(q))

    for item in docs:
        fname = item["filename"]
        rel = item["relative_path"]
        score = 0
        if rel.lower() in q_lower or fname.lower() in q_lower:
            score += 50
        for kw in DOC_KEYWORDS.get(fname, ()):
            if kw in q_lower:
                score += 6 if len(kw) >= 3 else 3
        if score > 0:
            scored.append((score, item))

    if not scored:
        if explicit_path_hit:
            scored = [(1, docs[0])]
        else:
            return []

    # Avoid polluting pure stock-price queries when score is tiny and there is no usage intent
    scored.sort(key=lambda pair: (-pair[0], pair[1]["filename"]))
    if not has_usage_intent and scored[0][0] < 9:
        return []

    selected = [item for _, item in scored[:max_files]]
    excerpts: list[dict[str, str]] = []
    remaining = max_chars
    for item in selected:
        if remaining <= 200:
            break
        try:
            body = read_manual_file(item["relative_path"]).strip()
        except Exception:
            continue
        snippet = body[:remaining]
        if len(body) > remaining:
            snippet = snippet.rstrip() + "\n...(文档节选已截断)"
        excerpts.append({
            "relative_path": item["relative_path"],
            "title": item["title"],
            "content": snippet,
        })
        remaining -= len(snippet)
    return excerpts


def format_manual_excerpts_context(query: str, *, max_files: int = 2, max_chars: int = 4200) -> str:
    excerpts = retrieve_relevant_manual_excerpts(query, max_files=max_files, max_chars=max_chars)
    if not excerpts:
        return ""
    blocks = [
        f"【已自动检索客户端使用手册（来自安装目录 `{MANUAL_REL_DIR}/`）】"
    ]
    for ex in excerpts:
        blocks.append(f"### 文档：`{ex['relative_path']}`（{ex['title']}）\n{ex['content']}")
    return "\n\n".join(blocks)


def manifest_payload() -> dict[str, Any]:
    return {
        "product_name": PRODUCT_NAME,
        "relative_dir": MANUAL_REL_DIR,
        "resolved_dir": str(manual_root()),
        "files": list_manual_files(),
        "system_prompt_block": build_system_prompt_manual_block(lang="zh"),
    }
