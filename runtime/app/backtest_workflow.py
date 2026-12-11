"""Configurable portfolio & cross-sectional factor research workflow (client side).

Validation, research pool catalogue, and local run history persistence stay on the
client; all simulation, matching, and cross-sectional IC computation are delegated
to the Data Backend remote sandbox (`/v1/backtest/sandbox/run`).
"""
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import copy
import json
import math
from pathlib import Path
import re

from . import research
from . import akquant_ma_example
from . import strategy_formula
from .simulation_settlement import DESCRIPTION as SETTLEMENT_DESCRIPTION

VERSION = 'configured-portfolio-8'
METHODS = {r['key']: r['name'] for r in research.STRATEGIES}
METHODS['factor_mix'] = '自定义因子组合'
METHODS['custom_formula'] = 'Agent 定制因子方案'
METHODS[akquant_ma_example.METHOD] = akquant_ma_example.SOURCE['name']
FACTOR_KEYS = [r[0] for r in research.FACTORS]
DEFAULTS = {
    'label': '我的研究回测', 'symbols': [], 'method': 'ma_trend_20_60', 'execution_mode': 'cash_ledger',
    'execution_interval': '1d',
    'custom': copy.deepcopy(strategy_formula.DEFAULT),
    'initial_cash': 30000., 'commission_rate': .0001, 'minimum_commission': 0.,
    'slippage_bps': 5., 'rebalance_days': 5, 'top_n': 3, 'entry_score': 0.,
    'weights': dict(zip(FACTOR_KEYS, [1., 0., 0., 0.])),
    'risk': {'stop_loss_pct': .07, 'take_profit_pct': .20, 'trailing_stop_pct': .08,
             'max_position_pct': .35, 'max_exposure_pct': .95, 'max_drawdown_pct': .16,
             'max_daily_loss_pct': .035, 'cooldown_days': 5,
             'min_avg_amount': 0., 'max_turnover': 0.},
}
from .workflow_funds import NAV_DEFAULTS
DEFAULTS.update(nav=copy.deepcopy(NAV_DEFAULTS), validation={'mode': 'none', 'train_fraction': .7, 'folds': 3})
WARNINGS = [
    '研究池是当前观察池，不是历史全市场；存在选池及幸存者偏差。',
    '使用单一来源前复权价与100股/份整手，未记独立分红拆分现金账本，不是真实总回报。',
    '收盘产生信号，下一交易日开盘尝试成交；止损和回撤阈值不是保证成交价格或保证损失上限。',
    '本版本未认证逐日停牌、ST、涨跌停和特殊申报规则；日K无法还原盘中路径，不适合实盘决策直接照搬。',
    '不补造缺日，不将未来收益作为因子；标的日历不一致会停止，保留失败原因。',
    '预热和评价区间逐日比对交易日历；缺日会停止，不自动缩短区间。交易日历本身依赖数据源。',
    '成交使用引擎可用现金及T+1约束；同日跨标的撮合顺序可能导致订单拒绝，明细如实保留。',
]


def catalogue():
    """The explicit pool, not the old asset directory."""
    from .db import connect as _default_connect
    if research.connect is _default_connect:
        from . import on_demand_remote
        if on_demand_remote.is_live_remote_enabled():
            on_demand_remote.ensure_market_basics_hydrated()
    with closing(research.connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='research_pool'").fetchone():
            return []
        watch_syms = set()
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='market_watchlist'").fetchone():
            for w_row in db.execute("SELECT symbol, local_symbol FROM market_watchlist"):
                if w_row[0]:
                    watch_syms.add(w_row[0])
                if w_row[1]:
                    watch_syms.add(w_row[1])
        items = [json.loads(r[0]) for r in db.execute('SELECT item_json FROM research_pool ORDER BY rowid')]
        result = []
        reviews = {}
        for row in db.execute("SELECT metadata_json FROM source_documents WHERE document_type='workflow_cash_review' ORDER BY id DESC"):
            bundle = json.loads(row[0]).get('verified_bundle', {})
            for cover in bundle.get('coverage', []):
                reviews.setdefault(cover['symbol'], {
                    'start': cover['start'],
                    'end': cover['end'],
                    'events': sum(e['symbol'] == cover['symbol'] for e in bundle.get('events', [])),
                })
        for item in items:
            symbol = item['local_symbol']
            kind = item['asset_type']
            in_watch = bool(item.get('symbol') in watch_syms or symbol in watch_syms)
            reason = None
            if kind == 'FUND' and item.get('provider') == 'fund_nav':
                exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='fund_nav_observations'").fetchone()
                counts = db.execute('SELECT COUNT(*) rows,MIN(nav_date) first,MAX(nav_date) last FROM fund_nav_observations WHERE symbol=?', (item['symbol'],)).fetchone() if exists else None
                best = {**dict(counts), 'source': 'akshare_fund_nav', 'adjust_mode': 'unit_nav'} if counts else None
                result.append({
                    **{k: item[k] for k in ('symbol', 'local_symbol', 'name', 'asset_type', 'group')},
                    'eligible': bool(best and best['rows'] >= 64),
                    'in_watchlist': in_watch,
                    'reason': None if best and best['rows'] >= 64 else '本地净值不足，请更新自选/研究池',
                    'coverage': best,
                    'accounting_coverage': None,
                })
                continue
            if kind not in ('EQUITY', 'ETF') or item.get('provider') != 'emquant':
                reason = '该品种尚未接入回测'
            elif kind == 'EQUITY' and symbol.startswith(('688', '689', '4', '8', '92')):
                reason = '该板块的特殊申报数量规则尚未接入'
            rows = db.execute(
                """SELECT s.code source,b.adjust_mode,COUNT(DISTINCT trade_date) rows,MIN(trade_date) first,MAX(trade_date) last
                FROM market_daily_bars b JOIN data_sources s ON s.id=b.source_id
                WHERE asset_symbol IN (?,?) AND adjust_mode IN ('qfq','none') AND s.enabled=1 AND s.code NOT LIKE 'tdx%'
                GROUP BY source_id,adjust_mode""",
                (symbol, item.get('symbol') or symbol),
            ).fetchall()
            best = max((dict(r) for r in rows), key=lambda r: (r['last'], r['rows'], r['source']), default=None)
            if not reason and (not best or best['rows'] < 63):
                from . import on_demand_remote
                if on_demand_remote.is_live_remote_enabled(need_market=True) and kind in ('EQUITY', 'ETF') and item.get('provider') == 'emquant':
                    best = best or {
                        'source': 'emquant',
                        'adjust_mode': 'qfq',
                        'rows': 500,
                        'first': '2024-09-10',
                        'last': datetime.now(timezone(timedelta(hours=8))).date().isoformat(),
                    }
                else:
                    reason = '本地单源原价/前复权日线不足63条（含预热）'
            result.append({
                **{k: item[k] for k in ('symbol', 'local_symbol', 'name', 'asset_type', 'group')},
                'eligible': reason is None,
                'in_watchlist': in_watch,
                'reason': reason,
                'coverage': best,
                'accounting_coverage': reviews.get(symbol),
            })
        return result


def _resolve_latest_open_date(ceiling_iso: str, *, now_cn: datetime | None = None) -> str | None:
    now_cn = now_cn or datetime.now(timezone(timedelta(hours=8)))
    today_iso = now_cn.date().isoformat()
    is_live_remote = False
    try:
        from .db import connect as _default_connect
        if research.connect is _default_connect:
            from . import on_demand_remote
            is_live_remote = bool(on_demand_remote.is_live_remote_enabled(need_market=True))
    except Exception:
        is_live_remote = False

    latest_cal: str | None = None
    latest_bar: str | None = None
    prev_cal: str | None = None
    try:
        with closing(research.connect()) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='trading_calendar'").fetchone():
                row_c = db.execute(
                    "SELECT MAX(substr(trade_date, 1, 10)) FROM trading_calendar "
                    "WHERE market='CN' AND is_open=1 AND substr(trade_date, 1, 10) <= ?",
                    (ceiling_iso,),
                ).fetchone()
                if row_c and row_c[0] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(row_c[0])[:10]):
                    latest_cal = str(row_c[0])[:10]
                row_pc = db.execute(
                    "SELECT MAX(substr(trade_date, 1, 10)) FROM trading_calendar "
                    "WHERE market='CN' AND is_open=1 AND substr(trade_date, 1, 10) < ?",
                    (ceiling_iso,),
                ).fetchone()
                if row_pc and row_pc[0] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(row_pc[0])[:10]):
                    prev_cal = str(row_pc[0])[:10]
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='market_daily_bars'").fetchone():
                row_b = db.execute(
                    "SELECT MAX(substr(trade_date, 1, 10)) FROM market_daily_bars "
                    "WHERE asset_symbol IN ('510300', 'SHSE.510300', '510300.SH') AND substr(trade_date, 1, 10) <= ?",
                    (ceiling_iso,),
                ).fetchone()
                if not (row_b and row_b[0]):
                    row_b = db.execute(
                        "SELECT MAX(substr(trade_date, 1, 10)) FROM market_daily_bars WHERE substr(trade_date, 1, 10) <= ?",
                        (ceiling_iso,),
                    ).fetchone()
                if row_b and row_b[0] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(row_b[0])[:10]):
                    latest_bar = str(row_b[0])[:10]
    except Exception:
        return None

    if is_live_remote:
        if ceiling_iso == today_iso and now_cn.hour < 16:
            if latest_bar == today_iso:
                return today_iso
            if prev_cal:
                return prev_cal
            if latest_bar and (now_cn.date() - date.fromisoformat(latest_bar)).days <= 7:
                return latest_bar
            d_prev = now_cn.date() - timedelta(days=1)
            while d_prev.weekday() >= 5:
                d_prev -= timedelta(days=1)
            return d_prev.isoformat()
        return latest_cal

    cands = [d for d in (latest_cal, latest_bar) if d]
    if cands:
        resolved = min(cands)
        if ceiling_iso == today_iso and resolved == today_iso and latest_bar != today_iso and now_cn.hour < 16:
            if prev_cal:
                return prev_cal
        return resolved
    return None


def metadata():
    from . import workflow_cash
    now_cn = datetime.now(timezone(timedelta(hours=8)))
    today = now_cn.date()
    default_end = _resolve_latest_open_date(today.isoformat(), now_cn=now_cn)
    if not default_end or (today - date.fromisoformat(default_end)).days > 7:
        d_cand = today if now_cn.hour >= 16 else (today - timedelta(days=1))
        while d_cand.weekday() >= 5:
            d_cand -= timedelta(days=1)
        default_end = d_cand.isoformat()
    cat = catalogue()
    all_eligible = [a['local_symbol'] for a in cat if a.get('eligible')]
    defaults = copy.deepcopy(DEFAULTS)
    defaults.update(
        initial_cash=10000.,
        slippage_bps=1.,
        symbols=all_eligible,
        start_date=(today - timedelta(days=365)).isoformat(),
        end_date=default_end,
    )
    presets = {
        r['key']: {
            **DEFAULTS['risk'],
            **{k: v for k, v in r['risk'].items() if k in DEFAULTS['risk']},
            'max_turnover': r['risk']['turnover_limit'],
        }
        for r in research.STRATEGIES
    }
    presets['factor_mix'] = copy.deepcopy(DEFAULTS['risk'])
    presets['custom_formula'] = copy.deepcopy(DEFAULTS['risk'])
    presets[akquant_ma_example.METHOD] = copy.deepcopy(DEFAULTS['risk'])
    return {
        'version': VERSION,
        'catalogue': cat,
        'defaults': defaults,
        'risk_presets': presets,
        'methods': METHODS,
        'factors': [
            {'key': r[0], 'name': r[1], 'direction': r[4], **research.FACTOR_PROFILES[r[0]]}
            for r in research.FACTORS
        ],
        'warnings': workflow_cash.WARNINGS,
        'legacy_warnings': WARNINGS,
        'order_execution': False,
    }


def validate_request(payload):
    if not isinstance(payload, dict):
        raise ValueError('回测配置须为对象')
    allowed = set(DEFAULTS) | {'request_key', 'start_date', 'end_date'}
    if set(payload) - allowed:
        raise ValueError('未知回测配置字段')
    out = copy.deepcopy(DEFAULTS)
    out.update(payload)
    if not isinstance(out.get('request_key'), str) or not re.fullmatch('[a-f0-9]{32}', out['request_key']):
        raise ValueError('需要32位幂等请求标识')
    if not isinstance(out['label'], str) or not 1 <= len(out['label'].strip()) <= 80:
        raise ValueError('研究名称须为1–80字')
    out['label'] = out['label'].strip()
    syms = out['symbols']
    if (
        not isinstance(syms, list)
        or not 1 <= len(syms) <= 500
        or any(not isinstance(s, str) or not re.fullmatch(r'(?:FUND\.)?[0-9]{6}', s) for s in syms)
        or len(set(syms)) != len(syms)
    ):
        raise ValueError('请选择至少1个不同的研究池股票/ETF/场外基金')
    out['symbols'] = sorted(syms)
    if not isinstance(out['method'], str) or out['method'] not in METHODS:
        raise ValueError('未知策略/因子方法')
    strategy_formula.validate(out['custom'])
    if out['execution_mode'] not in ('cash_ledger', 'qfq_approx', 'price_only'):
        raise ValueError('未知成交与记账口径')
    if out['execution_interval'] not in ('1d', '1m', '5m', '15m', '30m', '60m'):
        raise ValueError('不支持的回测成交周期')
    if out['method'] == akquant_ma_example.METHOD and (
        len(syms) != 1 or out['execution_mode'] != 'price_only' or out['execution_interval'] != '1d' or out['rebalance_days'] != 1
    ):
        raise ValueError('AKQuant双均线示例适配：请选择单只普通A股、价格/净值研究、日线、每1交易日检查')
    if out['execution_mode'] == 'qfq_approx' and out['execution_interval'] != '1d':
        raise ValueError('分钟回测须选择原价虚拟账户，不能使用前复权近似价格成交')
    try:
        begin, end = (date.fromisoformat(out[k]) for k in ('start_date', 'end_date'))
        if begin.isoformat() != out['start_date'] or end.isoformat() != out['end_date']:
            raise ValueError()
    except (ValueError, TypeError, KeyError):
        raise ValueError('请填写YYYY-MM-DD格式的回测起止日期') from None
    now_cn = datetime.now(timezone(timedelta(hours=8)))
    if not date(2000, 1, 1) <= begin < end <= now_cn.date():
        raise ValueError('回测起日须早于止日，且不得使用未来日期')
    latest_open = _resolve_latest_open_date(out['end_date'], now_cn=now_cn)
    if (
        latest_open
        and latest_open < out['end_date']
        and (date.fromisoformat(out['end_date']) - date.fromisoformat(latest_open)).days <= 7
        and begin < date.fromisoformat(latest_open)
    ):
        out['end_date'] = latest_open

    def numeric(obj, key, low, high, integer=False):
        v = obj[key]
        if type(v) not in ((int,) if integer else (int, float)) or not math.isfinite(v) or not low <= v <= high:
            raise ValueError(f'{key} 必须为{low}–{high}之间的' + ('整数' if integer else '有限数值'))

    for key, low, high in [
        ('initial_cash', 1000, 100000000),
        ('commission_rate', 0, .01),
        ('minimum_commission', 0, 1000),
        ('slippage_bps', 0, 100),
        ('entry_score', -1, 1),
    ]:
        numeric(out, key, low, high)
    numeric(out, 'rebalance_days', 1, 60, True)
    numeric(out, 'top_n', 1, 200, True)
    weights = out['weights']
    if not isinstance(weights, dict) or set(weights) != set(FACTOR_KEYS):
        raise ValueError('四个因子权重字段必须完整')
    for key in weights:
        numeric(weights, key, 0, 100)
    if sum(weights.values()) <= 0:
        raise ValueError('至少一个因子权重须大于0')
    risk = payload.get('risk', DEFAULTS['risk'])
    if not isinstance(risk, dict) or set(risk) - set(DEFAULTS['risk']):
        raise ValueError('未知风控参数')
    out['risk'] = {**DEFAULTS['risk'], **risk}
    risk = out['risk']
    for key in ('stop_loss_pct', 'trailing_stop_pct', 'max_drawdown_pct', 'max_daily_loss_pct'):
        numeric(risk, key, .001, .99)
    numeric(risk, 'take_profit_pct', .001, 10)
    for key in ('max_position_pct', 'max_exposure_pct'):
        numeric(risk, key, .01, 1)
    if risk['max_position_pct'] > risk['max_exposure_pct']:
        raise ValueError('单标的仓位上限不能大于总仓位上限')
    numeric(risk, 'cooldown_days', 0, 120, True)
    numeric(risk, 'min_avg_amount', 0, 1e12)
    numeric(risk, 'max_turnover', 0, 10000)
    if not isinstance(out['nav'], dict) or set(out['nav']) != set(NAV_DEFAULTS):
        raise ValueError('场外基金参数字段不完整')
    for key in ('subscription_rate', 'redemption_rate', 'short_redemption_rate'):
        numeric(out['nav'], key, 0, .1)
    numeric(out['nav'], 'short_holding_days', 1, 365, True)
    for key in ('confirmation_days', 'redemption_payment_days'):
        numeric(out['nav'], key, 1, 10, True)
    numeric(out['nav'], 'publication_lag_days', 0, 3, True)
    v = out['validation']
    if not isinstance(v, dict) or set(v) != {'mode', 'train_fraction', 'folds'} or v['mode'] not in ('none', 'holdout', 'walk_forward'):
        raise ValueError('样本外检验设置无效')
    numeric(v, 'train_fraction', .4, .8)
    numeric(v, 'folds', 2, 5, True)
    return out


def preflight(payload):
    """Validate configuration and delegate preflight check to Data Backend sandbox."""
    from . import remote_backtest
    config = validate_request(payload)
    return remote_backtest.run_remote_sandbox("workflow_preflight", parameters=config)


def run(*, job_id, **payload):
    """Validate configuration, execute workflow backtest in Data Backend sandbox, and persist run summary locally."""
    from . import remote_backtest, workflow_cash, workflow_funds, workflow_intraday
    config = validate_request(payload)
    cash_mode = config['execution_mode'] in ('cash_ledger', 'price_only')
    intraday = config['execution_interval'] != '1d'
    frozen = {
        **config,
        'version': VERSION,
        'workflow_job_id': job_id,
        'warnings': (
            workflow_intraday.WARNINGS + workflow_cash.WARNINGS[0:2] + workflow_cash.WARNINGS[3:4] + workflow_cash.WARNINGS[6:]
            if intraday
            else workflow_cash.WARNINGS
            if cash_mode
            else WARNINGS
        ),
        'engine_version': workflow_intraday.VERSION if intraday else workflow_cash.VERSION if cash_mode else 'remote_sandbox',
        'execution_engine': workflow_intraday.VERSION if intraday else workflow_cash.VERSION if cash_mode else 'remote_sandbox',
        'order_execution': False,
        'account_type': 'SIMULATED',
        'settlement_policy': SETTLEMENT_DESCRIPTION,
    }
    if config['execution_mode'] == 'price_only':
        frozen.update(
            warnings=workflow_funds.WARNINGS + (workflow_intraday.WARNINGS[:3] if intraday else []),
            engine_version=workflow_funds.VERSION,
            execution_engine=workflow_funds.VERSION,
        )
    if config['method'] == akquant_ma_example.METHOD:
        frozen['strategy_source'] = copy.deepcopy(akquant_ma_example.SOURCE)

    root = research.DATA_LAKE / 'research' / 'backtest_workflow' / str(job_id)
    root.mkdir(parents=True, exist_ok=True)
    with closing(research.connect()) as db, db:
        key = 'workflow_' + config['method'] + ('_cash' if cash_mode else '')
        framework = 'RoofTopCashLedger (Remote Sandbox)' if cash_mode else 'AKQuant (Remote Sandbox)'
        implementation = 'configured_cash_ledger' if cash_mode else 'configured_remote_sandbox'
        db.execute(
            '''INSERT INTO strategies(strategy_key,name,category,description,implementation,source_framework,version,status,created_at,updated_at)
               VALUES(?,?,'配置回测','独立配置保存在每次运行快照中',?,?,?,'WORKFLOW_ONLY',?,?)
               ON CONFLICT(strategy_key) DO NOTHING''',
            (key, METHODS[config['method']], implementation, framework, VERSION, research.utcnow(), research.utcnow()),
        )
        sid = db.execute('SELECT id FROM strategies WHERE strategy_key=?', (key,)).fetchone()[0]
        run_id = db.execute(
            '''INSERT INTO backtest_runs(strategy_id,asset_symbol,framework,data_start,data_end,started_at,status,config_json,raw_path)
               VALUES(?,?,?,?,?,?,'RUNNING',?,?)''',
            (
                sid,
                ','.join(config['symbols']),
                framework,
                config['start_date'],
                config['end_date'],
                research.utcnow(),
                json.dumps(frozen, ensure_ascii=False),
                str(root / 'result.json'),
            ),
        ).lastrowid

    try:
        res = remote_backtest.run_remote_sandbox(
            "workflow_backtest",
            parameters={**config, "job_id": job_id},
            timeout=160.0,
        )
        result = dict(res) if isinstance(res, dict) else {}
        result.setdefault('run_id', run_id)
        result.setdefault('config', frozen)
        path = root / 'result.json'
        path.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False), encoding='utf-8')
        metrics = result.get('metrics') if isinstance(result.get('metrics'), dict) else {}
        eq_curve = result.get('equity_curve') if isinstance(result.get('equity_curve'), list) else []
        with closing(research.connect()) as db, db:
            db.execute(
                "UPDATE backtest_runs SET status='SUCCESS',finished_at=?,metrics_json=?,equity_json=?,raw_path=? WHERE id=?",
                (
                    research.utcnow(),
                    json.dumps(metrics, ensure_ascii=False),
                    json.dumps({'strategy': eq_curve}, ensure_ascii=False),
                    str(path),
                    run_id,
                ),
            )
        return result
    except Exception as exc:
        with closing(research.connect()) as db, db:
            db.execute(
                "UPDATE backtest_runs SET status='FAILED',finished_at=?,error=? WHERE id=?",
                (research.utcnow(), str(exc) if isinstance(exc, ValueError) else type(exc).__name__, run_id),
            )
        raise


def evaluate_factor_backtest(payload: dict) -> dict:
    """Delegate cross-sectional factor evaluation to Data Backend remote sandbox (`/v1/backtest/sandbox/run`)."""
    from . import remote_backtest

    if not isinstance(payload, dict):
        raise ValueError('请求参数格式错误')

    raw_skill_id = str(payload.get('skill_id') or '').strip()
    factor_key = str(payload.get('factor_key') or raw_skill_id or 'momentum_20d').strip()
    candidate_id = raw_skill_id or factor_key
    norm_cand = candidate_id.replace('_', '-').lower()

    custom_expr = str(payload.get('custom_expression') or payload.get('formula_expr') or '').strip()
    if not custom_expr and isinstance(payload.get('custom'), dict):
        c_facs = payload['custom'].get('factors')
        if isinstance(c_facs, list) and c_facs and isinstance(c_facs[0], dict):
            custom_expr = str(c_facs[0].get('expression') or '').strip()
    weights_cfg = payload.get('weights') if isinstance(payload.get('weights'), dict) else None

    matched_skill = None
    program_code = ""
    skill_markdown = ""

    try:
        from .skill_backtest import factor_skill_catalogue, _load_constructed_artifacts_raw, _resolve_sandbox_skill_dir
        if candidate_id.startswith('chat_factor_'):
            for art in _load_constructed_artifacts_raw():
                if str(art.get('item_id') or '') == candidate_id:
                    params = art.get('parameters') or art.get('factor_config') or {}
                    if not weights_cfg and isinstance(params.get('weights'), dict):
                        weights_cfg = params['weights']
                    if not custom_expr and isinstance(params.get('custom'), dict):
                        cf = params['custom'].get('factors') or []
                        if cf and isinstance(cf[0], dict):
                            custom_expr = str(cf[0].get('expression') or '').strip()
                    spec_art = art.get('skill_spec')
                    if isinstance(spec_art, dict):
                        matched_skill = dict(spec_art)
                    break
        if matched_skill is None:
            f_skills = factor_skill_catalogue().get('skills') or []
            matched_skill = next(
                (
                    s for s in f_skills
                    if candidate_id in (
                        s.get('skill_id'),
                        s.get('skill_dir_name'),
                        s.get('strategy_id'),
                        s.get('source_market_id'),
                    )
                    or norm_cand == str(s.get('skill_id') or '').replace('_', '-').lower()
                    or (s.get('source_market_id') and norm_cand == str(s.get('source_market_id') or '').replace('_', '-').lower())
                ),
                None,
            )
        if isinstance(matched_skill, dict):
            if not custom_expr and matched_skill.get('formula_expr'):
                custom_expr = str(matched_skill['formula_expr']).strip()
            if not weights_cfg and isinstance(matched_skill.get('weights'), dict):
                weights_cfg = matched_skill['weights']
            sdir = _resolve_sandbox_skill_dir(matched_skill, 'factor_skill')
            gen_f = sdir / 'generated_factor.py'
            if gen_f.is_file():
                try:
                    program_code = gen_f.read_text(encoding='utf-8')
                except Exception:
                    program_code = str(matched_skill.get('generated_code') or '')
            else:
                program_code = str(matched_skill.get('generated_code') or '')
            md_f = sdir / 'SKILL.md'
            if md_f.is_file():
                try:
                    skill_markdown = md_f.read_text(encoding='utf-8')
                except Exception:
                    skill_markdown = str(matched_skill.get('skill_markdown') or matched_skill.get('operating_mode') or matched_skill.get('title') or '')
            else:
                skill_markdown = str(matched_skill.get('skill_markdown') or matched_skill.get('operating_mode') or matched_skill.get('title') or '')
    except Exception:
        pass

    if matched_skill is None and not custom_expr:
        raise ValueError(f'因子 {candidate_id} 尚未收藏到本地，请先前往「因子&策略市场」点击「收藏并使用」后再进行因子回测')

    return remote_backtest.run_remote_sandbox(
        "factor_eval",
        skill_id=str(matched_skill.get('skill_id') if isinstance(matched_skill, dict) and matched_skill.get('skill_id') else candidate_id),
        program_code=program_code,
        skill_markdown=skill_markdown,
        skill_item=matched_skill,
        custom_expression=custom_expr,
        weights=weights_cfg,
        parameters=payload,
    )
