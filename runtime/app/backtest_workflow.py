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
import os
from pathlib import Path
import re
import threading
import time
import uuid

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
DEFAULT_RISK = {
    'stop_loss_pct': .07, 'take_profit_pct': .20, 'trailing_stop_pct': .08,
    'max_position_pct': .35, 'max_exposure_pct': 1.0, 'max_drawdown_pct': .15,
    'max_daily_loss_pct': .05, 'cooldown_days': 5,
    'min_avg_amount': 0., 'max_turnover': 0.,
}
DEFAULTS = {
    'label': '我的研究回测', 'symbols': [], 'method': 'ma_trend_20_60', 'execution_mode': 'cash_ledger',
    'execution_interval': '1d',
    'custom': copy.deepcopy(strategy_formula.DEFAULT),
    'initial_cash': 30000., 'commission_rate': .0001, 'minimum_commission': 0.,
    'slippage_bps': 5., 'rebalance_days': 5, 'top_n': 3, 'entry_score': 0.,
    'weights': dict(zip(FACTOR_KEYS, [1., 0., 0., 0.])),
    'risk': copy.deepcopy(DEFAULT_RISK),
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


MAX_BACKTEST_SYMBOLS = 10000

_FORBIDDEN_ASSET_TYPES = frozenset({
    'CRYPTO', 'INDEX', 'YIELD', 'SENTIMENT', 'COMMODITY', 'FX', 'FOREX', 'BOND', 'OPTION', 'FUTURES',
})
_FORBIDDEN_PROVIDERS = frozenset({
    'coinbase', 'pool_coinbase', 'yahoo_chart', 'pool_yahoo_chart', 'treasury',
    'chinabond', 'cnn', 'csindex', 'ths_index', 'em_index', 'em_global_index',
    'sina_hk', 'pool_sina_us', 'pool_sina_hk', 'pool_ths_index', 'pool_csindex',
})
_FORBIDDEN_SYMBOL_PREFIXES = (
    'CRYPTO.', 'US.', 'HK.', 'HKI.', 'USI.', 'CSI.', 'THS.', 'CNGB.', 'USGB.', 'UST.',
    'FX.', 'COM.', 'CNN.', 'GLOBAL.', 'JP.', 'DE.',
)
_FORBIDDEN_EXACT_SYMBOLS = frozenset({
    'BTC', 'ETH', 'SOL', 'XRP', 'DOGE', 'SPX', 'NDX', 'DJI', 'HSI', 'HSTECH', 'N225', 'DAX',
    'XAU', 'XAG', 'HG', 'VIX', 'MOVE', 'DXY', 'NVDA', 'AMZN', 'AAPL', 'MSFT', 'GOOGL', 'META',
    'ORCL', 'TSM', 'BABA', 'SOXX', '899050',
})
_FLAGSHIP_CORE_SYMBOLS = frozenset({
    '510300', '510050', '510500', '512100', '159915', '159949', '588000', '588200',
    '517520', '518880', '159937', '511260', '511010', '511380', '513100', '159941',
    '513050', '513500', '512800', '512880', '512480', '512760', '512400', '512690',
    '512010', '515050', '515880', '512890', '515180', '562500', '159985', '511990',
    '600519', '601318', '600036', '601398', '601899', '601088', '600900', '600276',
    '300750', '300059', '300308', '002594', '000858', '000333', '688981', '688041', '688256',
})
_BOARD_SORT_ORDER = {
    'etf_broad_sector': 0,
    'etf_gold_bond_qdii': 1,
    'mainboard': 2,
    'chinext': 3,
    'star_bjse': 4,
    'cn_fund': 5,
}
_UNIVERSE_CACHE_LOCK = threading.Lock()
_UNIVERSE_CACHE: dict[tuple, tuple[float, 'InvestableUniverseList']] = {}
_UNIVERSE_CACHE_TTL_SECONDS = 60.0
_CATALOGUE_SWR_INFLIGHT: set[tuple] = set()


class InvestableUniverseList(list):
    """List of investable assets that also exposes `['assets']` and `['universe_summary']`."""

    def __init__(self, items, summary: dict | None = None):
        super().__init__(items)
        self.universe_summary = summary or build_universe_summary(self)

    def __getitem__(self, key):
        if key == 'assets':
            return list(self)
        if key == 'universe_summary':
            return self.universe_summary
        return super().__getitem__(key)

    def get(self, key, default=None):
        if key == 'assets':
            return list(self)
        if key == 'universe_summary':
            return self.universe_summary
        return default


def normalize_cn_investable_symbol(raw_symbol: str) -> str:
    """Normalize a CN A-share stock, SHSE/SZSE ETF, or CN open-end FUND symbol; return '' if non-investable."""
    s = str(raw_symbol or '').strip().upper()
    if not s or s in _FORBIDDEN_EXACT_SYMBOLS:
        return ''
    if s.startswith(_FORBIDDEN_SYMBOL_PREFIXES) or s.startswith('^') or s.endswith(('.HK', '.US', '=F', '=X')):
        return ''
    if re.fullmatch(r'FUND\.[0-9]{6}', s):
        return s
    if s.startswith(('SHSE.', 'SZSE.', 'BJSE.')) and len(s) == 11 and s[5:].isdigit():
        ex, code6 = s[:4], s[5:]
        if (ex == 'SHSE' and code6.startswith('000')) or (ex == 'SZSE' and code6.startswith('399')) or (ex == 'BJSE' and code6.startswith('899')):
            return ''
        s = code6
    elif s.endswith(('.SH', '.SZ', '.BJ')) and len(s) == 9 and s[:6].isdigit():
        sfx, code6 = s[-2:], s[:6]
        if (sfx == 'SH' and code6.startswith('000')) or (sfx == 'SZ' and code6.startswith('399')) or (sfx == 'BJ' and code6.startswith('899')):
            return ''
        s = code6
    if not re.fullmatch(r'[0-9]{6}', s):
        return ''
    if s.startswith(('399', '899', '930', '931', '932', '880', '881', '882', '883', '884', '885', '886', '887', '888', '889')):
        return ''
    if s.startswith((
        '600', '601', '603', '605', '688', '689',
        '000', '001', '002', '003', '004', '300', '301', '302',
        '430', '830', '831', '832', '833', '834', '835', '836', '837', '838', '839',
        '870', '871', '872', '873', '920',
        '510', '511', '512', '513', '514', '515', '516', '517', '518', '519',
        '520', '526', '530', '551', '560', '561', '562', '563', '588', '589',
        '501', '502', '505', '506', '508',
        '158', '159', '160', '161', '162', '163', '164', '165', '166', '167', '168', '169', '180', '184',
    )):
        return s
    return ''


def is_cn_ashare_tradable_asset(
    item_or_symbol,
    *,
    asset_class: str | None = None,
    market: str | None = None,
    provider: str | None = None,
) -> bool:
    """Strictly verify whether an asset is tradable via a domestic CN A-share / fund account."""
    if isinstance(item_or_symbol, dict):
        it = item_or_symbol
        raw_sym = it.get('symbol') or it.get('local_symbol') or ''
        local_sym = it.get('local_symbol') or raw_sym
        ac = str(asset_class or it.get('asset_class') or it.get('asset_type') or '').strip().upper()
        mkt = str(market if market is not None else (it.get('market') or 'CN')).strip().upper()
        prov = str(provider if provider is not None else (it.get('provider') or '')).strip().lower()
        if ac in _FORBIDDEN_ASSET_TYPES:
            return False
        if ac and ac not in ('A_SHARE', 'EQUITY', 'STOCK', 'ETF', 'FUND'):
            return False
        if mkt and mkt != 'CN':
            return False
        if prov and prov in _FORBIDDEN_PROVIDERS:
            return False
        norm_raw = normalize_cn_investable_symbol(str(raw_sym))
        norm_loc = normalize_cn_investable_symbol(str(local_sym))
        if str(raw_sym).upper().startswith(('SHSE.000', 'SZSE.399', 'BJSE.899', 'CSI.', 'THS.', 'USI.', 'HKI.', 'US.', 'HK.', 'CRYPTO.', 'CNGB.', 'USGB.', 'FX.', 'COM.')):
            return False
        return bool(norm_raw or norm_loc)
    ac = str(asset_class or '').strip().upper()
    mkt = str(market or 'CN').strip().upper()
    prov = str(provider or '').strip().lower()
    if ac in _FORBIDDEN_ASSET_TYPES or (ac and ac not in ('A_SHARE', 'EQUITY', 'STOCK', 'ETF', 'FUND')):
        return False
    if mkt and mkt != 'CN':
        return False
    if prov and prov in _FORBIDDEN_PROVIDERS:
        return False
    return bool(normalize_cn_investable_symbol(str(item_or_symbol or '')))


def _cn_lot_size(symbol: str, asset_type: str = 'EQUITY') -> int:
    norm = normalize_cn_investable_symbol(symbol) or str(symbol or '').strip().upper()
    if asset_type == 'FUND' or norm.startswith('FUND.'):
        return 1
    if asset_type == 'ETF':
        return 100
    if norm.startswith(('688', '689')):
        return 200
    return 100


def _infer_cn_exchange(code: str, asset_type: str = 'EQUITY') -> str:
    if asset_type == 'FUND' or code.startswith('FUND.'):
        return 'CN_FUND'
    if code.startswith(('5', '6')):
        return 'SHSE'
    if code.startswith(('4', '8', '92')):
        return 'BJSE'
    return 'SZSE'


def _qualify_cn_symbol(code: str, exchange: str = '', asset_type: str = 'EQUITY') -> str:
    if asset_type == 'FUND' or code.startswith('FUND.'):
        return code
    ex = exchange if exchange in ('SHSE', 'SZSE', 'BJSE') else _infer_cn_exchange(code, asset_type)
    return f'{ex}.{code}'


def _classify_cn_board(code: str, asset_type: str, exchange: str = '', board_code: int | None = None, name: str = '') -> tuple[str, str]:
    nm = str(name or '')
    if asset_type == 'FUND' or code.startswith('FUND.'):
        return 'cn_fund', '公募基金'
    if asset_type == 'ETF':
        if board_code == 10200105 or code.startswith(('5116', '5117', '5118', '5119', '15900')) or any(k in nm for k in ('货币', '保证金', '日日鑫', '添益', '日利')):
            return 'etf_gold_bond_qdii', '货币ETF'
        if board_code == 10200102 or code.startswith(('511', '551')) or any(k in nm for k in ('国债', '政金债', '国开', '信用债', '公司债', '科创债', '转债', '城投债', '短融', '地方债')):
            return 'etf_gold_bond_qdii', '债券ETF'
        if board_code == 10200103 or code.startswith('518') or code in ('159934', '159937', '159812', '517520', '159562') or any(k in nm for k in ('黄金ETF', '上海金', '黄金股', '豆粕', '有色期货', '能源化工', '商品ETF')):
            return 'etf_gold_bond_qdii', '黄金/商品ETF'
        if board_code == 10200104 or code.startswith('513') or any(k in nm for k in ('QDII', '纳指', '纳斯达克', '标普', '道琼斯', '恒生', '港股', '中概', '日经', '德国', '法国', '沙特', '东南亚', '美国')):
            return 'etf_gold_bond_qdii', '跨境ETF'
        return 'etf_broad_sector', '股票ETF'
    if code.startswith(('688', '689')) or board_code == 10100103:
        return 'star_bjse', '科创板'
    if code.startswith(('4', '8', '92')) or exchange == 'BJSE':
        return 'star_bjse', '北交所'
    if code.startswith(('300', '301', '302')) or board_code == 10100102:
        return 'chinext', '创业板'
    return 'mainboard', '沪深主板'


def build_universe_summary(items: list[dict]) -> dict:
    by_group: dict[str, int] = {}
    by_label: dict[str, int] = {}
    by_class: dict[str, int] = {}
    eligible_count = 0
    core_count = 0
    for it in items:
        bg = str(it.get('board_group') or 'other')
        bl = str(it.get('board_label') or bg)
        ac = str(it.get('asset_class') or it.get('asset_type') or 'OTHER')
        by_group[bg] = by_group.get(bg, 0) + 1
        by_label[bl] = by_label.get(bl, 0) + 1
        by_class[ac] = by_class.get(ac, 0) + 1
        if it.get('eligible'):
            eligible_count += 1
        if it.get('is_core'):
            core_count += 1
    return {
        'total': len(items),
        'eligible_total': eligible_count,
        'core_total': core_count,
        'by_board_group': by_group,
        'by_board_label': by_label,
        'by_asset_class': by_class,
    }


def _db_cache_fingerprint(conn) -> tuple | None:
    from urllib.parse import unquote
    parts = []
    try:
        for row in conn.execute('PRAGMA database_list').fetchall():
            db_file = str(row[2] or '').strip()
            if not db_file:
                continue
            if db_file.startswith('file:'):
                db_file = unquote(db_file[5:].split('?', 1)[0])
                if db_file.startswith('///') and len(db_file) > 4 and db_file[4] == ':':
                    db_file = db_file[3:]
            p = Path(db_file)
            if not p.is_file():
                continue
            st = p.stat()
            wal = Path(db_file + '-wal')
            if wal.is_file():
                wst = wal.stat()
                wal_sig = (wst.st_mtime_ns, wst.st_size)
            else:
                wal_sig = (0, 0)
            parts.append((str(p.resolve()), st.st_mtime_ns, st.st_size, wal_sig))
    except Exception:
        return None
    return tuple(parts) if parts else None


def _table_exists(conn, name: str, schema: str = '') -> bool:
    prefix = f'{schema}.' if schema else ''
    try:
        return bool(conn.execute(f"SELECT 1 FROM {prefix}sqlite_master WHERE type IN ('table','view') AND name=?", (name,)).fetchone())
    except Exception:
        return False


def _load_full_ashare_investable_universe(conn, *, live_remote: bool = False) -> InvestableUniverseList:
    fp = _db_cache_fingerprint(conn)
    cache_key = ('local_universe', fp, bool(live_remote)) if fp is not None else None
    if cache_key is not None:
        now_m = time.monotonic()
        with _UNIVERSE_CACHE_LOCK:
            hit = _UNIVERSE_CACHE.get(cache_key)
            if hit is not None and (now_m - hit[0]) < _UNIVERSE_CACHE_TTL_SECONDS:
                cached = hit[1]
                return InvestableUniverseList([dict(x) for x in cached], copy.deepcopy(cached.universe_summary))

    dbs = set()
    try:
        dbs = {str(r[1]) for r in conn.execute('PRAGMA database_list').fetchall()}
    except Exception:
        pass

    snap_table = None
    if _table_exists(conn, 'market_security_snapshots', 'temp') or _table_exists(conn, 'market_security_snapshots'):
        snap_table = 'market_security_snapshots'
    elif 'mkt_ro' in dbs and _table_exists(conn, 'market_security_snapshots', 'mkt_ro'):
        snap_table = 'mkt_ro.market_security_snapshots'

    has_pool = _table_exists(conn, 'research_pool', 'temp') or _table_exists(conn, 'research_pool')
    has_bars = _table_exists(conn, 'market_daily_bars', 'temp') or _table_exists(conn, 'market_daily_bars')
    has_sources = _table_exists(conn, 'data_sources', 'temp') or _table_exists(conn, 'data_sources')
    has_funds = _table_exists(conn, 'fund_nav_observations', 'temp') or _table_exists(conn, 'fund_nav_observations')
    has_watch = _table_exists(conn, 'market_watchlist', 'temp') or _table_exists(conn, 'market_watchlist')
    has_docs = _table_exists(conn, 'source_documents', 'temp') or _table_exists(conn, 'source_documents')

    if not snap_table and not has_pool and not has_funds:
        return InvestableUniverseList([])

    watch_syms: set[str] = set()
    if has_watch:
        for w_row in conn.execute('SELECT symbol, local_symbol FROM market_watchlist'):
            for col in (w_row[0], w_row[1]):
                if col:
                    watch_syms.add(str(col))
                    ns = normalize_cn_investable_symbol(str(col))
                    if ns:
                        watch_syms.add(ns)

    reviews: dict[str, dict] = {}
    if has_docs:
        for row in conn.execute("SELECT metadata_json FROM source_documents WHERE document_type='workflow_cash_review' ORDER BY id DESC"):
            try:
                bundle = json.loads(row[0]).get('verified_bundle', {})
                for cover in bundle.get('coverage', []):
                    reviews.setdefault(cover['symbol'], {
                        'start': cover['start'],
                        'end': cover['end'],
                        'events': sum(e['symbol'] == cover['symbol'] for e in bundle.get('events', [])),
                    })
            except Exception:
                pass

    bar_cov_by_code: dict[str, dict] = {}
    if has_bars:
        if has_sources:
            bar_rows = conn.execute(
                """SELECT b.asset_symbol, b.adjust_mode, s.code AS source,
                          COUNT(*) AS rows,
                          MIN(b.trade_date) AS first,
                          MAX(b.trade_date) AS last
                   FROM market_daily_bars b JOIN data_sources s ON s.id = b.source_id
                   WHERE b.adjust_mode IN ('qfq', 'none') AND s.enabled = 1 AND s.code NOT LIKE 'tdx%'
                   GROUP BY b.asset_symbol, b.adjust_mode, s.code"""
            ).fetchall()
        else:
            bar_rows = conn.execute(
                """SELECT b.asset_symbol, b.adjust_mode, 'local' AS source,
                          COUNT(*) AS rows,
                          MIN(b.trade_date) AS first,
                          MAX(b.trade_date) AS last
                   FROM market_daily_bars b
                   WHERE b.adjust_mode IN ('qfq', 'none')
                   GROUP BY b.asset_symbol, b.adjust_mode"""
            ).fetchall()
        best_rank_by_code: dict[str, tuple] = {}
        for r in bar_rows:
            raw_asym = str(r['asset_symbol'] or '')
            code6 = normalize_cn_investable_symbol(raw_asym)
            if not code6 or code6.startswith('FUND.'):
                continue
            cnt = int(r['rows'] or 0)
            adj = str(r['adjust_mode'] or '')
            src = str(r['source'] or '')
            last_d = str(r['last'] or '')
            rank = (cnt >= 60, adj == 'qfq' and cnt >= 60, last_d, cnt, src == 'emquant', raw_asym == code6)
            if code6 not in best_rank_by_code or rank > best_rank_by_code[code6]:
                best_rank_by_code[code6] = rank
                bar_cov_by_code[code6] = {
                    'source': src,
                    'adjust_mode': adj,
                    'rows': cnt,
                    'first': r['first'],
                    'last': last_d,
                }

    fund_cov_by_sym: dict[str, dict] = {}
    if has_funds:
        for r in conn.execute("SELECT symbol, COUNT(*) AS rows, MIN(nav_date) AS first, MAX(nav_date) AS last FROM fund_nav_observations GROUP BY symbol"):
            fsym = normalize_cn_investable_symbol(str(r['symbol'] or ''))
            if fsym.startswith('FUND.'):
                fund_cov_by_sym[fsym] = {
                    'source': 'akshare_fund_nav',
                    'adjust_mode': 'unit_nav',
                    'rows': int(r['rows'] or 0),
                    'first': r['first'],
                    'last': r['last'],
                }

    pool_by_code: dict[str, dict] = {}
    if has_pool:
        for (item_json,) in conn.execute('SELECT item_json FROM research_pool ORDER BY rowid'):
            try:
                it = json.loads(item_json)
            except Exception:
                continue
            if not is_cn_ashare_tradable_asset(it):
                continue
            c_norm = normalize_cn_investable_symbol(str(it.get('local_symbol') or it.get('symbol') or ''))
            if not c_norm:
                continue
            pool_by_code[c_norm] = it

    entries_by_code: dict[str, dict] = {}
    now_iso = datetime.now(timezone(timedelta(hours=8))).date().isoformat()

    if snap_table:
        snap_rows = conn.execute(
            f"""SELECT symbol, asset_class, exchange, name, board, listed_date, delisted_date, is_st, trade_n, MAX(trade_date) AS snap_dt
                FROM {snap_table}
                WHERE asset_class IN ('A_SHARE', 'ETF')
                GROUP BY symbol"""
        ).fetchall()
        for r in snap_rows:
            delist_dt = str(r['delisted_date'] or '').strip()
            if delist_dt and delist_dt <= '2026-01-01':
                continue
            raw_sym = str(r['symbol'] or '').strip()
            code6 = normalize_cn_investable_symbol(raw_sym)
            if not code6 or code6.startswith('FUND.'):
                continue
            ac_raw = str(r['asset_class'] or 'A_SHARE').upper()
            asset_type = 'ETF' if ac_raw == 'ETF' else 'EQUITY'
            asset_class = 'ETF' if ac_raw == 'ETF' else 'A_SHARE'
            exch = str(r['exchange'] or _infer_cn_exchange(code6, asset_type)).upper()
            board_code = int(r['board']) if r['board'] is not None else None
            pool_it = pool_by_code.get(code6)
            sec_name = str(r['name'] or (pool_it or {}).get('name') or code6).strip()
            b_group, b_label = _classify_cn_board(code6, asset_type, exch, board_code, sec_name)
            sub_cat = str((pool_it or {}).get('group') or b_label)
            cov = bar_cov_by_code.get(code6)
            bars_n = int(cov['rows']) if cov else 0
            reason = None
            if bars_n < 60:
                if live_remote:
                    cov = cov or {'source': 'emquant', 'adjust_mode': 'qfq', 'rows': 500, 'first': '2024-09-10', 'last': now_iso}
                    bars_n = int(cov['rows'])
                else:
                    reason = f'本地日线不足60条（当前 {bars_n} 条）'
            is_core = bool(code6 in pool_by_code or code6 in _FLAGSHIP_CORE_SYMBOLS)
            q_sym = _qualify_cn_symbol(code6, exch, asset_type)
            entries_by_code[code6] = {
                'symbol': code6,
                'local_symbol': code6,
                'qualified_symbol': q_sym,
                'name': sec_name,
                'asset_type': asset_type,
                'asset_class': asset_class,
                'sub_category': sub_cat,
                'group': sub_cat,
                'board_group': b_group,
                'board_label': b_label,
                'market': 'CN',
                'exchange': exch,
                'trade_n': int(r['trade_n']) if r['trade_n'] is not None else (0 if b_group == 'etf_gold_bond_qdii' else 1),
                'tradable': True,
                'eligible': reason is None,
                'is_core': is_core,
                'in_watchlist': bool(code6 in watch_syms or q_sym in watch_syms),
                'bars': bars_n,
                'first_date': cov['first'] if cov else None,
                'last_date': cov['last'] if cov else None,
                'reason': reason,
                'coverage': cov,
                'accounting_coverage': reviews.get(code6),
            }

    for c_norm, it in pool_by_code.items():
        if c_norm in entries_by_code:
            continue
        kind = str(it.get('asset_type') or '').upper()
        if kind == 'FUND':
            cov = fund_cov_by_sym.get(c_norm)
            bars_n = int(cov['rows']) if cov else 0
            eligible = bars_n >= 60
            entries_by_code[c_norm] = {
                'symbol': c_norm,
                'local_symbol': c_norm,
                'qualified_symbol': c_norm,
                'name': str(it.get('name') or c_norm),
                'asset_type': 'FUND',
                'asset_class': 'FUND',
                'sub_category': str(it.get('group') or '公募基金'),
                'group': str(it.get('group') or '公募基金'),
                'board_group': 'cn_fund',
                'board_label': '公募基金',
                'market': 'CN',
                'exchange': 'CN_FUND',
                'trade_n': 1,
                'tradable': eligible,
                'eligible': eligible,
                'is_core': True,
                'in_watchlist': bool(c_norm in watch_syms),
                'bars': bars_n,
                'first_date': cov['first'] if cov else None,
                'last_date': cov['last'] if cov else None,
                'reason': None if eligible else '本地净值不足，请更新自选/研究池',
                'coverage': cov,
                'accounting_coverage': None,
            }
            continue
        if kind not in ('EQUITY', 'ETF') or it.get('provider') != 'emquant':
            continue
        exch = _infer_cn_exchange(c_norm, kind)
        sec_name = str(it.get('name') or c_norm)
        b_group, b_label = _classify_cn_board(c_norm, kind, exch, None, sec_name)
        cov = bar_cov_by_code.get(c_norm)
        bars_n = int(cov['rows']) if cov else 0
        reason = None
        min_req = 60 if snap_table else 63
        if bars_n < min_req:
            if live_remote:
                cov = cov or {'source': 'emquant', 'adjust_mode': 'qfq', 'rows': 500, 'first': '2024-09-10', 'last': now_iso}
                bars_n = int(cov['rows'])
            else:
                reason = f'本地单源原价/前复权日线不足{min_req}条（含预热）'
        q_sym = str(it.get('symbol') or _qualify_cn_symbol(c_norm, exch, kind))
        entries_by_code[c_norm] = {
            'symbol': c_norm,
            'local_symbol': c_norm,
            'qualified_symbol': q_sym,
            'name': sec_name,
            'asset_type': kind,
            'asset_class': 'ETF' if kind == 'ETF' else 'A_SHARE',
            'sub_category': str(it.get('group') or b_label),
            'group': str(it.get('group') or b_label),
            'board_group': b_group,
            'board_label': b_label,
            'market': 'CN',
            'exchange': exch,
            'trade_n': 0 if b_group == 'etf_gold_bond_qdii' else 1,
            'tradable': True,
            'eligible': reason is None,
            'is_core': True,
            'in_watchlist': bool(c_norm in watch_syms or q_sym in watch_syms),
            'bars': bars_n,
            'first_date': cov['first'] if cov else None,
            'last_date': cov['last'] if cov else None,
            'reason': reason,
            'coverage': cov,
            'accounting_coverage': reviews.get(c_norm),
        }

    if fund_cov_by_sym:
        asset_names: dict[str, str] = {}
        if _table_exists(conn, 'assets', 'temp') or _table_exists(conn, 'assets'):
            for r in conn.execute("SELECT symbol, name FROM assets WHERE symbol LIKE 'FUND.%'"):
                asset_names[str(r[0])] = str(r[1] or r[0])
        for fsym, cov in fund_cov_by_sym.items():
            if fsym in entries_by_code or int(cov['rows']) < 60:
                continue
            fname = asset_names.get(fsym, fsym)
            entries_by_code[fsym] = {
                'symbol': fsym,
                'local_symbol': fsym,
                'qualified_symbol': fsym,
                'name': fname,
                'asset_type': 'FUND',
                'asset_class': 'FUND',
                'sub_category': '公募基金',
                'group': '公募基金',
                'board_group': 'cn_fund',
                'board_label': '公募基金',
                'market': 'CN',
                'exchange': 'CN_FUND',
                'trade_n': 1,
                'tradable': True,
                'eligible': True,
                'is_core': True,
                'in_watchlist': bool(fsym in watch_syms),
                'bars': int(cov['rows']),
                'first_date': cov['first'],
                'last_date': cov['last'],
                'reason': None,
                'coverage': cov,
                'accounting_coverage': None,
            }

    sorted_items = sorted(
        entries_by_code.values(),
        key=lambda x: (
            0 if x.get('is_core') else 1,
            0 if x.get('eligible') else 1,
            _BOARD_SORT_ORDER.get(str(x.get('board_group')), 9),
            str(x.get('local_symbol') or ''),
        ),
    )
    summary = build_universe_summary(sorted_items)
    out = InvestableUniverseList(sorted_items, summary)
    if cache_key is not None:
        with _UNIVERSE_CACHE_LOCK:
            if len(_UNIVERSE_CACHE) > 32:
                _UNIVERSE_CACHE.clear()
            _UNIVERSE_CACHE[cache_key] = (
                time.monotonic(),
                InvestableUniverseList([dict(x) for x in sorted_items], copy.deepcopy(summary)),
            )
    return out


def _build_catalogue_uncached(*, is_default_runtime: bool, live_remote: bool) -> InvestableUniverseList:
    with closing(research.connect()) as db:
        local_cat = _load_full_ashare_investable_universe(db, live_remote=live_remote)
    if (
        len(local_cat) < 5000
        and is_default_runtime
        and os.environ.get('ROOFTOP_DISABLE_REMOTE_SANDBOX') != '1'
        and os.environ.get('ROOFTOP_HTTP_TEST_ISOLATED') != '1'
    ):
        try:
            from . import data_backend_client
            rem = data_backend_client.investable_universe(limit=12000, timeout=12.0, ttl_seconds=60.0)
            rem_assets = rem.get('assets') if isinstance(rem, dict) else None
            if isinstance(rem_assets, list) and len(rem_assets) > len(local_cat):
                merged_by_code = {a['local_symbol']: a for a in local_cat}
                for item in rem_assets:
                    if not isinstance(item, dict) or not is_cn_ashare_tradable_asset(item):
                        continue
                    ns = normalize_cn_investable_symbol(str(item.get('local_symbol') or item.get('symbol') or ''))
                    if ns and ns not in merged_by_code:
                        merged_by_code[ns] = {**item, 'symbol': ns, 'local_symbol': ns}
                sorted_merged = sorted(
                    merged_by_code.values(),
                    key=lambda x: (
                        0 if x.get('is_core') else 1,
                        0 if x.get('eligible') else 1,
                        _BOARD_SORT_ORDER.get(str(x.get('board_group')), 9),
                        str(x.get('local_symbol') or ''),
                    ),
                )
                return InvestableUniverseList(sorted_merged, build_universe_summary(sorted_merged))
        except Exception:
            pass
    return local_cat


def _refresh_catalogue_swr_async(swr_key: tuple, *, is_default_runtime: bool, live_remote: bool) -> None:
    if getattr(threading.Thread, '__module__', '') != 'threading':
        return
    with _UNIVERSE_CACHE_LOCK:
        if swr_key in _CATALOGUE_SWR_INFLIGHT:
            return
        _CATALOGUE_SWR_INFLIGHT.add(swr_key)

    def _bg() -> None:
        try:
            fresh = _build_catalogue_uncached(is_default_runtime=is_default_runtime, live_remote=live_remote)
            with _UNIVERSE_CACHE_LOCK:
                _UNIVERSE_CACHE[swr_key] = (
                    time.monotonic(),
                    InvestableUniverseList([dict(x) for x in fresh], copy.deepcopy(fresh.universe_summary)),
                )
        except Exception:
            pass
        finally:
            with _UNIVERSE_CACHE_LOCK:
                _CATALOGUE_SWR_INFLIGHT.discard(swr_key)

    threading.Thread(target=_bg, name='backtest-catalogue-swr', daemon=True).start()


def catalogue():
    """Return the full CN A-share investable universe (stocks, SHSE/SZSE ETFs, and CN open-end public funds)."""
    from .db import DATA_LAKE as _CUR_LAKE, connect as _default_connect
    live_remote = False
    is_default_runtime = research.connect is _default_connect
    if is_default_runtime:
        from . import on_demand_remote, skill_backtest
        skill_backtest.ensure_logged_in_user_backtest_skills()
        if on_demand_remote.is_live_remote_enabled():
            on_demand_remote.ensure_market_basics_hydrated()
            live_remote = bool(on_demand_remote.is_live_remote_enabled(need_market=True))

    use_swr = (
        is_default_runtime
        and os.environ.get('ROOFTOP_HTTP_TEST_ISOLATED') != '1'
    )
    swr_key = ('catalogue_swr', str(_CUR_LAKE), bool(live_remote))
    if use_swr:
        now_m = time.monotonic()
        with _UNIVERSE_CACHE_LOCK:
            hit = _UNIVERSE_CACHE.get(swr_key)
        if hit is not None:
            age = now_m - hit[0]
            cached = hit[1]
            if age >= _UNIVERSE_CACHE_TTL_SECONDS:
                _refresh_catalogue_swr_async(swr_key, is_default_runtime=is_default_runtime, live_remote=live_remote)
            return InvestableUniverseList([dict(x) for x in cached], copy.deepcopy(cached.universe_summary))

    result = _build_catalogue_uncached(is_default_runtime=is_default_runtime, live_remote=live_remote)
    if use_swr:
        with _UNIVERSE_CACHE_LOCK:
            _UNIVERSE_CACHE[swr_key] = (
                time.monotonic(),
                InvestableUniverseList([dict(x) for x in result], copy.deepcopy(result.universe_summary)),
            )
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
    core_eligible = [a['local_symbol'] for a in cat if a.get('eligible') and a.get('is_core')]
    default_syms = core_eligible if core_eligible else all_eligible[:140]
    defaults = copy.deepcopy(DEFAULTS)
    defaults.update(
        initial_cash=10000.,
        slippage_bps=1.,
        symbols=default_syms,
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
    summary = getattr(cat, 'universe_summary', None) or build_universe_summary(cat)
    return {
        'version': VERSION,
        'catalogue': cat,
        'universe_summary': summary,
        'core_symbols': default_syms,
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
    raw_syms = out['symbols']
    if not isinstance(raw_syms, list) or not 1 <= len(raw_syms) <= MAX_BACKTEST_SYMBOLS:
        raise ValueError('请选择至少1个不同的A股可投资股票/ETF/场外基金')
    norm_syms: list[str] = []
    for s in raw_syms:
        if not isinstance(s, str) or not is_cn_ashare_tradable_asset(s):
            raise ValueError('请选择至少1个不同的A股可投资股票/ETF/场外基金（不包含加密货币、海外个股或非交易指数）')
        ns = normalize_cn_investable_symbol(s)
        if not ns:
            raise ValueError('请选择至少1个不同的A股可投资股票/ETF/场外基金')
        norm_syms.append(ns)
    if len(set(norm_syms)) != len(norm_syms):
        raise ValueError('请选择至少1个不同的A股可投资股票/ETF/场外基金')
    out['symbols'] = sorted(norm_syms)
    syms = out['symbols']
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


def run_workflow(payload: dict | None = None, *, job_id: str | None = None, **kwargs):
    """High-level portfolio/factor workflow entrypoint supporting full A-share investable universe."""
    req = dict(payload) if isinstance(payload, dict) else {}
    req.update(kwargs)
    raw_syms = req.get('symbols')
    if not raw_syms:
        cat = catalogue()
        core_syms = [a['local_symbol'] for a in cat if a.get('eligible') and a.get('is_core') and a.get('asset_type') != 'FUND']
        raw_syms = core_syms[:24] if core_syms else [a['local_symbol'] for a in cat if a.get('eligible')][:24]
    norm_syms = []
    for s in raw_syms:
        if not isinstance(s, str) or not is_cn_ashare_tradable_asset(s):
            raise ValueError(f'不支持非A股可投资标的: {s}')
        ns = normalize_cn_investable_symbol(s)
        if ns and ns not in norm_syms:
            norm_syms.append(ns)
    if not norm_syms:
        raise ValueError('请选择至少1个A股可投资标的')
    req['symbols'] = norm_syms
    req.setdefault('request_key', uuid.uuid4().hex)
    resolved_job_id = str(job_id or req.pop('job_id', None) or f"bt-{req['request_key'][:16]}")
    req.pop('job_id', None)
    has_fund = any(s.startswith('FUND.') for s in norm_syms)
    if 'execution_mode' not in (payload or {}) and 'execution_mode' not in kwargs:
        req['execution_mode'] = 'price_only' if has_fund else 'qfq_approx'
    if 'initial_cash' not in (payload or {}) and 'initial_cash' not in kwargs:
        req['initial_cash'] = 500000.0
    if 'method' not in (payload or {}) and 'method' not in kwargs:
        req['method'] = 'factor_mix'
    if 'top_n' not in (payload or {}) and 'top_n' not in kwargs:
        req['top_n'] = min(5, max(1, len(norm_syms)))
    now_cn = datetime.now(timezone(timedelta(hours=8))).date()
    cat_map = {a['local_symbol']: a for a in catalogue()}
    last_dates = [str(cat_map[s]['last_date'])[:10] for s in norm_syms if s in cat_map and cat_map[s].get('last_date')]
    common_end = min(last_dates) if last_dates else (now_cn - timedelta(days=1)).isoformat()
    req['end_date'] = min(req['end_date'], common_end) if req.get('end_date') else common_end
    if not req.get('start_date') or req['start_date'] >= req['end_date']:
        req['start_date'] = (date.fromisoformat(req['end_date']) - timedelta(days=365)).isoformat()
    return run(job_id=resolved_job_id, **req)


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
