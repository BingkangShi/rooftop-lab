"""Read active simulation accounts for the overview without advancing them."""
from __future__ import annotations
from contextlib import closing
from datetime import datetime, timezone, timedelta
import json
import math
import re

from .db import connect

MAX_WATCH_STRATEGIES = 10
CN_TZ = timezone(timedelta(hours=8))
RESEND_INTERVAL_SECONDS = 1800.0

_WATCH_PRIORITY_UNIVERSE = (
    '510300', '510500', '512760', '588200', '159937', '512800', '511260', '512400',
    '600036', '601899', '601398', '601088', '600938', '518880', '510050', '159516',
    '562500', '516650', '517400', '517520', '512480', '515080', '600900',
)

_WATCH_DEFAULT_NAMES = {
    '510300': '沪深300ETF',
    '510500': '中证500ETF',
    '512760': '芯片ETF',
    '588200': '科创芯片ETF',
    '159937': '黄金ETF博时',
    '512800': '银行ETF',
    '511260': '十年国债ETF',
    '512400': '有色金属ETF',
    '600036': '招商银行',
    '601899': '紫金矿业',
    '601398': '工商银行',
    '601088': '中国神华',
    '600938': '中国海油',
    '518880': '黄金ETF',
    '510050': '上证50ETF',
    '159516': '半导体设备ETF',
    '562500': '机器人ETF',
    '516650': '有色ETF',
    '517400': '黄金股ETF国泰',
    '517520': '黄金股ETF永赢',
    '512480': '半导体ETF',
    '515080': '中证红利ETF',
    '600900': '长江电力',
    '688981': '中芯国际',
}
_LAST_WATCH_EVAL_MONO: dict[str, float] = {}
_WATCH_MARKET_SYNC_STATE: dict[str, float] = {'quotes_ts': 0.0, 'bars_ts': 0.0}
_WATCH_ONBOARD_TS: dict[str, float] = {}
import threading as _threading
_WATCH_MARKET_SYNC_LOCK = _threading.Lock()


def _current_watch_now_cn() -> datetime:
    return datetime.now(CN_TZ)


def _coerce_cn_dt(now_dt: datetime | None = None) -> datetime:
    if isinstance(now_dt, datetime):
        return now_dt.astimezone(CN_TZ) if now_dt.tzinfo else now_dt.replace(tzinfo=CN_TZ)
    return _current_watch_now_cn()


def _parse_utc_dt(value) -> datetime | None:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not value:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _to_us_eastern(dt: datetime) -> datetime:
    dt_utc = dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return dt_utc.astimezone(ZoneInfo('America/New_York'))
    except Exception:
        # Deterministic US DST fallback (2nd Sunday in March 07:00Z -> 1st Sunday in Nov 06:00Z)
        yr = dt_utc.year
        mar1_wd = datetime(yr, 3, 1, tzinfo=timezone.utc).weekday()
        dst_start = datetime(yr, 3, 8 + ((6 - mar1_wd) % 7), 7, 0, tzinfo=timezone.utc)
        nov1_wd = datetime(yr, 11, 1, tzinfo=timezone.utc).weekday()
        dst_end = datetime(yr, 11, 1 + ((6 - nov1_wd) % 7), 6, 0, tzinfo=timezone.utc)
        offset_hours = -4 if (dst_start <= dt_utc < dst_end) else -5
        return dt_utc.astimezone(timezone(timedelta(hours=offset_hours)))


def get_symbol_trading_session(
    symbols: list[str] | tuple[str, ...] | None,
    now_dt: datetime | None = None,
    conn=None,
) -> dict:
    """Classify each symbol's market and determine whether ALL target symbols are currently
    within their tradable session window, plus today's session closing timestamp (`session_end_dt`).
    """
    now_cn = _coerce_cn_dt(now_dt)
    today_iso = now_cn.strftime('%Y-%m-%d')
    clean_syms = [str(s).strip() for s in (symbols or []) if str(s or '').strip()]
    if not clean_syms:
        clean_syms = ['510300']

    cn_holiday_checked = False
    cn_is_holiday = False

    def _check_cn_holiday() -> bool:
        nonlocal cn_holiday_checked, cn_is_holiday
        if cn_holiday_checked:
            return cn_is_holiday
        cn_holiday_checked = True
        if conn is not None:
            try:
                has_cal = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='trading_calendar'"
                ).fetchone()
                if has_cal:
                    cal_row = conn.execute(
                        'SELECT is_open FROM trading_calendar WHERE trade_date=? LIMIT 1',
                        (today_iso,),
                    ).fetchone()
                    if cal_row is not None and int(cal_row[0] or 0) == 0:
                        cn_is_holiday = True
            except Exception:
                pass
        return cn_is_holiday

    per_symbol: list[dict] = []
    for raw_sym in clean_syms:
        s = raw_sym.upper()
        if s.startswith('CRYPTO.'):
            end_dt = now_cn.replace(hour=23, minute=59, second=59, microsecond=0)
            per_symbol.append({
                'market': 'CRYPTO',
                'is_open': True,
                'session_label': '加密货币 7×24小时',
                'session_end_dt': end_dt,
                'has_ended_today': now_cn >= end_dt,
            })
        elif s.startswith(('HK.', 'HKI.', 'HKEX.')) or s.endswith('.HK'):
            is_wd = now_cn.weekday() < 5
            t = (now_cn.hour, now_cn.minute, now_cn.second)
            in_window = ((9, 30, 0) <= t <= (12, 0, 0)) or ((13, 0, 0) <= t < (16, 0, 0))
            end_dt = now_cn.replace(hour=16, minute=0, second=0, microsecond=0)
            per_symbol.append({
                'market': 'HK',
                'is_open': bool(is_wd and in_window),
                'session_label': '港股交易日 09:30-12:00 / 13:00-16:00',
                'session_end_dt': end_dt,
                'has_ended_today': (not is_wd) or (now_cn >= end_dt),
            })
        elif s.startswith(('US.', 'USI.', 'NYSE.', 'NASDAQ.')) or s.endswith('.US'):
            now_et = _to_us_eastern(now_cn)
            is_us_wd = now_et.weekday() < 5
            t_et = (now_et.hour, now_et.minute, now_et.second)
            in_window = (9, 30, 0) <= t_et < (16, 0, 0)
            et_end = now_et.replace(hour=16, minute=0, second=0, microsecond=0)
            end_dt = et_end.astimezone(CN_TZ)
            per_symbol.append({
                'market': 'US',
                'is_open': bool(is_us_wd and in_window),
                'session_label': '美股交易日 09:30-16:00 (美东)',
                'session_end_dt': end_dt,
                'has_ended_today': (not is_us_wd) or (now_et >= et_end),
            })
        else:
            is_td = (now_cn.weekday() < 5) and (not _check_cn_holiday())
            t = (now_cn.hour, now_cn.minute, now_cn.second)
            in_window = ((9, 30, 0) <= t <= (11, 30, 0)) or ((13, 0, 0) <= t < (15, 0, 0))
            end_dt = now_cn.replace(hour=15, minute=0, second=0, microsecond=0)
            per_symbol.append({
                'market': 'CN',
                'is_open': bool(is_td and in_window),
                'session_label': 'A股交易日 09:30-11:30 / 13:00-15:00',
                'session_end_dt': end_dt,
                'has_ended_today': (not is_td) or (now_cn >= end_dt),
            })

    earliest_end = min(item['session_end_dt'] for item in per_symbol)
    all_open = all(item['is_open'] for item in per_symbol)
    any_ended = any(item['has_ended_today'] for item in per_symbol) or (now_cn >= earliest_end)
    labels = list(dict.fromkeys(item['session_label'] for item in per_symbol))
    return {
        'is_open': all_open,
        'session_label': ' & '.join(labels),
        'session_end_dt': earliest_end,
        'has_ended_today': any_ended,
        'trade_date': today_iso,
        'markets': list(dict.fromkeys(item['market'] for item in per_symbol)),
    }


def is_within_symbol_trading_hours(
    symbols: list[str] | tuple[str, ...] | None,
    now_dt: datetime | None = None,
    conn=None,
) -> bool:
    return bool(get_symbol_trading_session(symbols, now_dt=now_dt, conn=conn)['is_open'])


_A_SHARE_T0_ETF_PREFIXES = ('511', '513', '518', '520')
_A_SHARE_T0_EXACT_CODES = {
    '159934', '159937',  # 黄金ETF
    '159941', '159920', '159605', '159607', '159632', '159659',
    '159509', '159792', '159740', '159615', '159501', '159513',  # 跨境QDII ETF
    '159649', '159650', '159651', '159001', '159003', '159005',  # 债券/货币ETF
}


def is_t0_tradable_symbol(symbol: str | None) -> bool:
    """Return True only for genuinely T+0 tradable assets (US/HK equities, gold/QDII/bond/money ETFs).
    All A-share stocks (e.g. 600900) and A-share domestic equity/sector ETFs (e.g. 512800, 510300)
    are strictly T+1 and return False.
    """
    raw = str(symbol or '').strip().upper()
    if not raw:
        return False
    if raw.endswith(('.US', '.HK')) or any(ch.isalpha() for ch in raw.split('.', 1)[0]):
        return True
    code = raw.split('.', 1)[0]
    if len(code) == 5 and code.isdigit():
        return True  # HK stock
    if code in _A_SHARE_T0_EXACT_CODES or code.startswith(_A_SHARE_T0_ETF_PREFIXES):
        return True
    return False


def _compute_t1_locked_qty_map(state: dict, today_cn: str) -> dict[str, int]:
    """Compute shares locked by A-share T+1 rules (bought today on `today_cn`, non-T+0 symbols)
    from both per-position buy metadata and today's `confirmed_trades` audit log.
    """
    today = str(today_cn or '').strip()[:10]
    if not today:
        return {}
    pos_locked: dict[str, int] = {}
    cur_qty_map: dict[str, int] = {}
    for p in (state.get('positions') or []):
        sym = str((p or {}).get('symbol') or '').strip()
        if not sym:
            continue
        q = max(0, int((p or {}).get('quantity') or 0))
        cur_qty_map[sym] = q
        if is_t0_tradable_symbol(sym):
            continue
        buy_dt = str((p or {}).get('last_buy_trade_date') or '').strip()[:10]
        if buy_dt == today:
            bt_qty = max(0, int((p or {}).get('bought_today_qty') or 0))
            if bt_qty > 0:
                pos_locked[sym] = max(pos_locked.get(sym, 0), bt_qty)

    log_locked: dict[str, int] = {}
    for tr in (state.get('confirmed_trades') or []):
        if not isinstance(tr, dict):
            continue
        tr_dt = str(tr.get('trade_date') or tr.get('confirmed_at') or '').strip().replace('/', '-')[:10]
        if tr_dt != today:
            continue
        for lg in (tr.get('legs') or []):
            if not isinstance(lg, dict):
                continue
            if str(lg.get('action') or '').strip().upper() != 'BUY':
                continue
            sym = str(lg.get('symbol') or '').strip()
            if not sym or is_t0_tradable_symbol(sym):
                continue
            eq = max(0, int(lg.get('executed_quantity') or lg.get('quantity') or 0))
            if eq > 0:
                log_locked[sym] = log_locked.get(sym, 0) + eq

    locked: dict[str, int] = {}
    for sym, cur_q in cur_qty_map.items():
        if is_t0_tradable_symbol(sym) or cur_q <= 0:
            continue
        lk = max(pos_locked.get(sym, 0), log_locked.get(sym, 0))
        if lk > 0:
            locked[sym] = min(cur_q, lk)
    return locked


def expire_stale_trade_confirmations(conn=None, *, now_dt: datetime | None = None) -> list[str]:
    """Immediately mark any `AWAITING_CONFIRM` row in `trade_confirm_queue` as `EXPIRED`
    (`position_applied = 0`) when `expires_at <= now_utc` OR its CN calendar date `< today_cn`.
    Never mutates holdings (`positions`) or `cash`.
    """
    import sqlite3

    now_cn = _coerce_cn_dt(now_dt)
    now_utc = now_cn.astimezone(timezone.utc)
    today_cn = now_cn.strftime('%Y-%m-%d')
    own = conn is None
    db = connect() if own else conn
    try:
        has_tbl = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='trade_confirm_queue'"
        ).fetchone()
        if not has_tbl:
            return []
        cols = {r[1] for r in db.execute('PRAGMA table_info(trade_confirm_queue)')}
        td_sel = 'trade_date' if 'trade_date' in cols else 'NULL AS trade_date'
        rows = db.execute(
            f"SELECT confirm_id, created_at, expires_at, {td_sel} FROM trade_confirm_queue WHERE status='AWAITING_CONFIRM'"
        ).fetchall()
        to_expire: list[str] = []
        for r in rows:
            cid = str(r['confirm_id'] or '').strip()
            if not cid:
                continue
            exp_dt = _parse_utc_dt(r['expires_at'])
            td_str = str(r['trade_date'] or '').strip()[:10]
            if not td_str:
                cr_dt = _parse_utc_dt(r['created_at'])
                td_str = cr_dt.astimezone(CN_TZ).strftime('%Y-%m-%d') if cr_dt else ''
            if (exp_dt is not None and exp_dt <= now_utc) or (bool(td_str) and td_str < today_cn):
                to_expire.append(cid)
        if to_expire:
            ph = ','.join('?' for _ in to_expire)
            try:
                with db:
                    db.execute(
                        f"UPDATE trade_confirm_queue SET status='EXPIRED', position_applied=0 WHERE confirm_id IN ({ph}) AND status='AWAITING_CONFIRM'",
                        to_expire,
                    )
            except sqlite3.OperationalError:
                pass
        return to_expire
    finally:
        if own:
            db.close()


def _now_cn_str(now_dt: datetime | None = None):
    return _coerce_cn_dt(now_dt).strftime('%Y-%m-%d %H:%M:%S')


def _default_notify_channels() -> str:
    try:
        from . import mail_delivery
        return mail_delivery.active_channels_label()
    except Exception:
        return '未绑定通知通道'


def ensure_watch_tables(conn=None):
    own = conn is None
    db = connect() if own else conn
    try:
        has_both = (
            db.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('user_watch_strategies','user_strategy_history_logs')"
            ).fetchone()[0]
            == 2
        )
        if not has_both:
            with db:
                db.executescript('''
            CREATE TABLE IF NOT EXISTS user_watch_strategies(
                strategy_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                cluster_label TEXT,
                relative_path TEXT,
                initial_cash REAL NOT NULL DEFAULT 100000,
                stop_loss_pct REAL NOT NULL DEFAULT 10.0,
                fee_bps REAL NOT NULL DEFAULT 2.0,
                check_interval TEXT NOT NULL DEFAULT '实时 5 秒级盯盘',
                notify_channels TEXT NOT NULL DEFAULT '未绑定通知通道',
                started_at TEXT NOT NULL,
                state_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS user_strategy_history_logs(
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                strategy_id TEXT NOT NULL,
                title TEXT NOT NULL,
                cluster_label TEXT,
                relative_path TEXT,
                initial_cash REAL NOT NULL,
                final_cash REAL NOT NULL,
                realized_profit REAL NOT NULL,
                realized_return_pct REAL NOT NULL,
                stop_loss_pct REAL NOT NULL,
                fee_bps REAL NOT NULL,
                check_interval TEXT DEFAULT '实时 5 秒级盯盘',
                notify_channels TEXT DEFAULT '未绑定通知通道',
                started_at TEXT NOT NULL,
                archived_at TEXT NOT NULL,
                liquidation_summary TEXT NOT NULL,
                liquidated_positions_json TEXT NOT NULL
            );
            ''')
    finally:
        if own:
            db.close()


def _parse_cn_date_iso(raw_val: object) -> str:
    raw = str(raw_val or '').strip()
    m = re.search(r'(\d{4})[-/](\d{1,2})[-/](\d{1,2})', raw)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return datetime.now(CN_TZ).strftime('%Y-%m-%d')


def _require_bound_notify_channels(req: dict | None = None) -> str:
    """Enforce that at least one real notification channel (Official Email, Custom SMTP,
    Feishu, or WeChat) is bound and enabled before starting or updating auto-watch.
    Supports optional inline quick official-email binding via `quick_bind_email`.
    """
    from . import mail_delivery

    r = req or {}
    quick_email = str(r.get('quick_bind_email') or '').strip()
    if quick_email:
        try:
            mail_delivery.official_email_bind(True, quick_email)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(
                f'官方通知邮箱绑定失败：{exc}。请确认数据后端已连接，或前往「设置 → 盯盘通知设置」配置本机直连邮箱/飞书后再启动盯盘'
            ) from None

    st = mail_delivery.smtp_status(include_official=True)
    if not st.get('any_channel_enabled'):
        raise ValueError(
            '尚未绑定盯盘通知渠道（如官方通知邮箱、自定义邮箱或飞书），绑定后才能接收买卖调仓通知。请先绑定接收邮箱或前往「设置 → 盯盘通知设置」完成绑定后再启动自动盯盘'
        )
    return str(st.get('active_channels_label') or '已绑定通知通道')


def _normalize_initial_positions(
    raw_positions,
    initial_cash: float,
    stop_loss_pct: float,
    conn=None,
) -> tuple[list[dict], float]:
    """Validate optional user-entered initial base holdings (`录入已有初始底仓`).
    When omitted or empty, returns `([], 0.0)` so Day-1 starts strictly 100% cash, 0 holdings, ¥0.00 profit.
    """
    if not raw_positions:
        return [], 0.0
    if not isinstance(raw_positions, list):
        raise ValueError('初始底仓参数格式无效')

    asset_names: dict[str, str] = {}
    if conn is not None:
        try:
            has_assets = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='assets'"
            ).fetchone()
            if has_assets:
                asset_names = {
                    str(r['symbol']): str(r['name'])
                    for r in conn.execute('SELECT symbol, name FROM assets')
                }
        except Exception:
            asset_names = {}

    merged: dict[str, dict] = {}
    for row in raw_positions:
        if not isinstance(row, dict):
            continue
        sym = str(row.get('symbol') or '').strip().upper()
        raw_qty = row.get('quantity')
        raw_px = row.get('cost_price') if row.get('cost_price') not in (None, '') else row.get('price')
        if not sym and (raw_qty in (None, '', 0, '0')) and (raw_px in (None, '', 0, '0')):
            continue
        if not sym:
            raise ValueError('初始底仓请填写有效的标的代码（如 517520）')
        try:
            qty = int(round(float(raw_qty)))
            cost_px = float(raw_px)
        except (TypeError, ValueError):
            raise ValueError(f'初始底仓 {sym} 的持仓数量与单价必须为有效数字') from None
        if qty <= 0 or not math.isfinite(cost_px) or cost_px <= 0:
            raise ValueError(f'初始底仓 {sym} 的持仓数量与单价均须大于 0')

        base_code = sym.split('.', 1)[0]
        resolved_name = (
            str(row.get('name') or '').strip()
            or asset_names.get(sym)
            or asset_names.get(base_code)
            or sym
        )
        if sym in merged:
            prev = merged[sym]
            new_qty = prev['quantity'] + qty
            new_cost = ((prev['quantity'] * prev['cost_price']) + (qty * cost_px)) / new_qty
            prev['quantity'] = new_qty
            prev['cost_price'] = new_cost
            if resolved_name and prev['name'] == sym:
                prev['name'] = resolved_name
        else:
            merged[sym] = {
                'symbol': sym,
                'name': resolved_name,
                'quantity': qty,
                'cost_price': cost_px,
            }

    stop_r = max(0.005, float(stop_loss_pct or 10.0) / 100.0)
    positions: list[dict] = []
    invested_cost = 0.0
    for item in merged.values():
        qty = int(item['quantity'])
        px = round(float(item['cost_price']), 4)
        mv = round(qty * px, 2)
        invested_cost = round(invested_cost + mv, 2)
        positions.append({
            'symbol': item['symbol'],
            'name': item['name'],
            'quantity': qty,
            'cost_price': px,
            'current_price': px,
            'market_value': mv,
            'profit': 0.0,
            'return_pct': 0.0,
            'weight_pct': 0.0,
            'lines': {
                'cost': px,
                'stop_loss': round(px * (1.0 - stop_r), 4),
                'trailing_stop': round(px * (1.0 - stop_r * 0.6), 4),
                'take_profit': round(px * (1.0 + stop_r * 2.2), 4),
            },
        })

    if invested_cost > initial_cash + 0.01:
        raise ValueError(
            f'录入的初始底仓总市值（¥{invested_cost:,.2f}）不能超过策略初始总资金（¥{initial_cash:,.2f}），请调高初始资金量或核对底仓明细'
        )

    denom = max(initial_cash, 1.0)
    for p in positions:
        p['weight_pct'] = round((p['market_value'] / denom) * 100.0, 1)
    return positions, invested_cost


def _build_initial_watch_state(
    initial_cash: float,
    stop_loss_pct: float,
    *,
    initial_positions=None,
    started_at: str = '',
    conn=None,
) -> dict:
    """Create a strictly clean Day-1 watch account state:
    - Default (`initial_positions` omitted/empty): 100% cash, 0 positions, ¥0.00 profit (0.00%).
    - Optional user-entered `initial_positions`: booked at Day-1 baseline price so Day-1 profit is ¥0.00.
    Never fabricates simulated ETFs/stocks or fake multi-day profit curves.
    """
    positions, invested_cost = _normalize_initial_positions(
        initial_positions, initial_cash, stop_loss_pct, conn=conn
    )
    cash = round(max(0.0, initial_cash - invested_cost), 2)
    market_val = round(invested_cost, 2)
    equity = round(cash + market_val, 2)
    label_time = f'{started_at} 启动盯盘'.strip() if started_at else '启动盯盘'
    return {
        'cash': cash,
        'market_value': market_val,
        'equity': equity,
        'profit': 0.0,
        'return_pct': 0.0,
        'positions': positions,
        'curve': [{'time': label_time, 'value': equity}],
        'confirmed_trades': [],
        'user_initial_positions': bool(positions),
    }


def _sanitize_or_repair_watch_state(
    initial_cash: float,
    stop_loss_pct: float,
    state: dict,
    started_at: str = '',
) -> tuple[dict, bool]:
    """Sanitize legacy fabricated `_simulate_watch_state` states or corrupted states.
    Any unconfirmed non-user-entered positions or fake `T+1 盯盘` curve points are reset
    cleanly to 100% cash, 0 positions, and ¥0.00 profit. Legitimate user-confirmed trades
    and user-entered initial base holdings are preserved intact.
    """
    if not isinstance(state, dict) or initial_cash <= 0:
        return _build_initial_watch_state(initial_cash, stop_loss_pct, started_at=started_at), True

    has_confirmed = bool(state.get('confirmed_trades') or state.get('last_confirmed_trade_id'))
    has_user_init = bool(state.get('user_initial_positions'))
    has_legit_positions = has_confirmed or has_user_init
    positions = state.get('positions') if isinstance(state.get('positions'), list) else []
    curve = state.get('curve') if isinstance(state.get('curve'), list) else []
    has_fake_curve = any(
        isinstance(pt, dict) and str(pt.get('time') or '') in ('T+1 盯盘', 'T+2 盯盘', 'T+3 盯盘')
        for pt in curve
    )

    if not has_legit_positions:
        cash = _number(state.get('cash'))
        equity = _number(state.get('equity'))
        if (
            positions
            or has_fake_curve
            or cash is None
            or equity is None
            or abs(cash - initial_cash) > 0.05
            or abs(equity - initial_cash) > 0.05
        ):
            fresh = _build_initial_watch_state(initial_cash, stop_loss_pct, started_at=started_at)
            for meta_key in ('declined_trade_date', 'last_declined_confirm_id', 'last_confirmed_trade_date', 'last_confirmed_signal_sig'):
                if state.get(meta_key):
                    fresh[meta_key] = state[meta_key]
            return fresh, True
        return state, False

    if not _watch_state_needs_repair(initial_cash, state) and not has_fake_curve:
        return state, False

    stop_r = max(0.005, float(stop_loss_pct or 10.0) / 100.0)
    clean_positions = []
    market_val = 0.0
    invested_cost = 0.0
    for p in positions:
        if not isinstance(p, dict):
            continue
        qty = int(round(float(p.get('quantity') or 0)))
        cp = float(p.get('cost_price') or 0.0)
        cur = float(p.get('current_price') or cp or 0.0)
        if qty <= 0 or cp <= 0 or cur <= 0:
            continue
        mv = round(qty * cur, 2)
        invested_cost = round(invested_cost + qty * cp, 2)
        market_val = round(market_val + mv, 2)
        clean_positions.append({
            **p,
            'quantity': qty,
            'cost_price': round(cp, 4),
            'current_price': round(cur, 4),
            'market_value': mv,
            'profit': round(mv - qty * cp, 2),
            'return_pct': round(((cur / cp) - 1.0) * 100.0, 2),
            'lines': {
                'cost': round(cp, 4),
                'stop_loss': round(cp * (1.0 - stop_r), 4),
                'trailing_stop': round(cur * (1.0 - stop_r * 0.6), 4),
                'take_profit': round(cp * (1.0 + stop_r * 2.2), 4),
            },
        })

    raw_cash = _number(state.get('cash'))
    if raw_cash is None or raw_cash < 0 or (not has_confirmed and abs((initial_cash - invested_cost) - raw_cash) > 2.0):
        cash = round(max(0.0, initial_cash - invested_cost), 2)
    else:
        cash = round(max(0.0, raw_cash), 2)
    equity = round(cash + market_val, 2)
    denom = max(equity, initial_cash, 1.0)
    for p in clean_positions:
        p['weight_pct'] = round((p['market_value'] / denom) * 100.0, 1)
    profit = round(equity - initial_cash, 2)
    ret_pct = round((profit / initial_cash) * 100.0, 2) if initial_cash > 0 else 0.0
    clean_curve = [
        pt for pt in curve
        if isinstance(pt, dict) and str(pt.get('time') or '') not in ('T+1 盯盘', 'T+2 盯盘', 'T+3 盯盘')
    ]
    if not clean_curve:
        clean_curve = [{'time': f'{started_at} 启动盯盘'.strip() if started_at else '启动盯盘', 'value': equity}]
    repaired = {
        **state,
        'cash': cash,
        'market_value': market_val,
        'equity': equity,
        'profit': profit,
        'return_pct': ret_pct,
        'positions': clean_positions,
        'curve': clean_curve,
    }
    return repaired, True


def _watch_state_needs_repair(initial_cash: float, state: dict) -> bool:
    if not isinstance(state, dict) or initial_cash <= 0:
        return True
    positions = state.get('positions') or []
    cash = _number(state.get('cash'))
    equity = _number(state.get('equity'))
    if cash is None or equity is None or cash < -0.01:
        return True
    invested_cost = 0.0
    market_val = 0.0
    for p in positions:
        qty = float(p.get('quantity') or 0)
        cost_px = float(p.get('cost_price') or 0)
        cur_px = float(p.get('current_price') or cost_px or 0)
        if qty < 0 or cost_px < 0 or cur_px < 0:
            return True
        invested_cost += qty * cost_px
        market_val += qty * cur_px
    has_confirmed_trades = bool(state.get('confirmed_trades') or state.get('last_confirmed_trade_id'))
    has_user_init = bool(state.get('user_initial_positions'))
    if not has_confirmed_trades and not has_user_init:
        if positions:
            return True
        if abs(cash - initial_cash) > 0.05 or abs(equity - initial_cash) > 0.05:
            return True
    elif not has_confirmed_trades:
        if invested_cost > initial_cash + 1.0:
            return True
        if abs((initial_cash - invested_cost) - cash) > 2.0:
            return True
    if abs((cash + market_val) - equity) > 2.0:
        return True
    return False


def _row_to_watch_account(row_dict):
    state = json.loads(row_dict.get('state_json') or '{}')
    initial = float(row_dict.get('initial_cash') or 100000.0)
    stop_pct = float(row_dict.get('stop_loss_pct') or 10.0)
    fee_bps = float(row_dict.get('fee_bps') or 2.0)
    equity = float(state.get('equity', initial))
    cash = float(state.get('cash', initial))
    profit = round(equity - initial, 2)
    ret_pct = round((profit / initial) * 100.0, 2) if initial > 0 else 0.0
    return {
        'id': 'watch-' + str(row_dict['strategy_id']),
        'strategy_id': str(row_dict['strategy_id']),
        'name': str(row_dict['title']),
        'title': str(row_dict['title']),
        'cluster_label': str(row_dict.get('cluster_label') or '可回测策略'),
        'relative_path': str(row_dict.get('relative_path') or ''),
        'kind': 'AUTO_WATCH',
        'status': 'ACTIVE',
        'started_at': str(row_dict['started_at']),
        'as_of': str(row_dict.get('updated_at') or row_dict['started_at']),
        'initial_cash': initial,
        'equity': equity,
        'cash': cash,
        'market_value': float(state.get('market_value', max(0.0, equity - cash))),
        'profit': profit,
        'return_pct': ret_pct,
        'stop_loss_pct': stop_pct,
        'fee_bps': fee_bps,
        'check_interval': str(row_dict.get('check_interval') or '实时 5 秒级盯盘'),
        'notify_channels': str(row_dict.get('notify_channels') or _default_notify_channels()),
        'curve': state.get('curve') or [],
        'positions': state.get('positions') or [],
        'risk': [
            {'key': 'stop_loss', 'label': '波段硬止损', 'value': stop_pct, 'unit': '%'},
            {'key': 'fee_bps', 'label': '双边交易成本', 'value': fee_bps, 'unit': 'bps'},
        ],
        'price_basis': 'none',
        'error': None,
        'management_view': 'strategyrefs',
    }


def _compute_user_return_summary(watch_accounts, history_logs):
    active_initial = round(sum(float(a.get('initial_cash') or 0.0) for a in watch_accounts), 2)
    active_equity = round(sum(float(a.get('equity') or 0.0) for a in watch_accounts), 2)
    active_profit = round(active_equity - active_initial, 2)
    archived_initial = round(sum(float(h.get('initial_cash') or 0.0) for h in history_logs), 2)
    archived_final = round(sum(float(h.get('final_cash') or 0.0) for h in history_logs), 2)
    realized_profit = round(sum(float(h.get('realized_profit') or 0.0) for h in history_logs), 2)
    total_profit = round(active_profit + realized_profit, 2)
    total_capital_deployed = round(active_initial + archived_initial, 2)
    total_return_pct = round((total_profit / total_capital_deployed) * 100.0, 2) if total_capital_deployed > 0 else 0.0
    return {
        'active_count': len(watch_accounts),
        'max_watch_limit': MAX_WATCH_STRATEGIES,
        'archived_count': len(history_logs),
        'active_initial_cash': active_initial,
        'active_current_equity': active_equity,
        'active_floating_profit': active_profit,
        'archived_initial_cash': archived_initial,
        'archived_final_cash': archived_final,
        'archived_realized_profit': realized_profit,
        'total_capital_deployed': total_capital_deployed,
        'total_cumulative_profit': total_profit,
        'total_return_pct': total_return_pct,
    }


def _resolve_collected_user_watch_strategy(raw_strategy_id: str, fallback_title: str, fallback_rel_path: str) -> tuple[str, str, str]:
    """Ensure auto-watch strictly binds to a User-Domain strategy (`skills/user/*-user/` or Agent Chat artifact).
    If the caller passes an official market ID that has ALREADY been collected via `收藏并使用`,
    transparently bind to its user-domain copy (`user_<id>`). If not collected yet, raise ValueError.
    """
    from . import skill_backtest
    cat = skill_backtest.catalogue_payload()
    user_strategies = cat.get('strategies') or []
    clean_id = str(raw_strategy_id or '').strip().removeprefix('watch-')
    norm_id = clean_id.replace('-', '_').lower()

    matched = None
    for s in user_strategies:
        cands = (
            str(s.get('strategy_id') or ''),
            str(s.get('skill_id') or ''),
            str(s.get('skill_dir_name') or ''),
            str(s.get('source_market_id') or ''),
        )
        if clean_id in cands or any(c and c.replace('-', '_').lower() == norm_id for c in cands):
            matched = s
            break

    if matched is None:
        official_market = skill_backtest.official_market_catalogue_payload().get('strategies') or []
        is_market_uncollected = (
            norm_id.startswith(('rooftop_official_strategy_skill_', 'classic_strategy_'))
            or any(
                clean_id in (
                    str(ms.get('strategy_id') or ''),
                    str(ms.get('skill_id') or ''),
                    str(ms.get('skill_dir_name') or ''),
                )
                or any(
                    c and c.replace('-', '_').lower() == norm_id
                    for c in (
                        str(ms.get('strategy_id') or ''),
                        str(ms.get('skill_id') or ''),
                        str(ms.get('skill_dir_name') or ''),
                    )
                )
                for ms in official_market
            )
        )
        if is_market_uncollected:
            raise ValueError('该策略尚未收藏到本地，请先前往「因子&策略市场」点击「收藏并使用」后再启动自动盯盘')
        return clean_id, (fallback_title or clean_id), fallback_rel_path

    resolved_sid = str(matched['strategy_id'])
    resolved_title = str(matched.get('title') or fallback_title or resolved_sid).strip()
    resolved_rel = str(matched.get('relative_skill_path') or fallback_rel_path or '').strip()
    return resolved_sid, resolved_title, resolved_rel


def _migrate_legacy_official_watch_rows(conn) -> None:
    """If an upgraded client already had an active watch row pointing to an unprefixed official
    market strategy ID, auto-collect it to `skills/user/*-user/` once and rebind the row to the
    same-name user-domain copy so active positions and history are seamlessly preserved.
    """
    try:
        rows = conn.execute('SELECT strategy_id, title, relative_path FROM user_watch_strategies').fetchall()
    except Exception:
        return
    if not rows:
        return
    from . import strategy_references
    existing_ids = {str(r['strategy_id']) for r in rows}
    updates = []
    deletes = []
    for r in rows:
        sid = str(r['strategy_id'] or '').strip()
        if not sid or sid.startswith('user_'):
            continue
        if sid.startswith('rooftop_official_strategy_skill_') or sid.startswith('classic_strategy_'):
            try:
                col = strategy_references.collect_market_item({'item_id': sid})
                new_sid = str(col['user_strategy_id'])
                new_rel = str(col['user_relative_path'])
                new_title = str(col['title'] or r['title'])
                if new_sid in existing_ids and new_sid != sid:
                    deletes.append((sid,))
                else:
                    existing_ids.add(new_sid)
                    updates.append((new_sid, new_title, new_rel, sid))
            except Exception:
                continue
    if updates or deletes:
        with conn:
            if deletes:
                conn.executemany('DELETE FROM user_watch_strategies WHERE strategy_id=?', deletes)
            if updates:
                conn.executemany(
                    'UPDATE user_watch_strategies SET strategy_id=?, title=?, relative_path=? WHERE strategy_id=?',
                    updates,
                )


def add_or_update_watch_strategy(req: dict, *, now_dt: datetime | None = None):
    ensure_watch_tables()
    raw_strategy_id = str(req.get('strategy_id') or '').strip()
    if not raw_strategy_id:
        raise ValueError('请选择要加入自动盯盘的策略')
    req_title = str(req.get('title') or raw_strategy_id).strip()
    cluster_label = str(req.get('cluster_label') or '可回测策略').strip()
    req_relative_path = str(req.get('relative_path') or '').strip()
    strategy_id, title, relative_path = _resolve_collected_user_watch_strategy(
        raw_strategy_id, req_title, req_relative_path
    )
    initial_cash = float(req.get('initial_cash') or 100000.0)
    if not (1000.0 <= initial_cash <= 1000000000.0):
        raise ValueError('初始资金量须在 1,000 元至 10 亿元之间')
    stop_loss_pct = float(req.get('stop_loss_pct') or 10.0)
    if not (0.5 <= stop_loss_pct <= 50.0):
        raise ValueError('波段硬止损阈值须在 0.5% 至 50% 之间')
    fee_bps = float(req.get('fee_bps') or 2.0)
    check_interval = str(req.get('check_interval') or '实时 5 秒级盯盘').strip()
    notify_channels = _require_bound_notify_channels(req)
    now_str = _now_cn_str(now_dt)

    with closing(connect()) as conn, conn:
        existing = conn.execute(
            'SELECT strategy_id, started_at, initial_cash, stop_loss_pct, state_json FROM user_watch_strategies WHERE strategy_id=?',
            (strategy_id,),
        ).fetchone()
        count_row = conn.execute('SELECT COUNT(*) FROM user_watch_strategies').fetchone()
        current_count = int(count_row[0]) if count_row else 0
        if not existing and current_count >= MAX_WATCH_STRATEGIES:
            raise ValueError(f'最多可同时选择 {MAX_WATCH_STRATEGIES} 个策略进行自动盯盘，请先在「总览」归档停止部分策略')

        started_at = str(existing['started_at']) if existing else str(req.get('started_at') or now_str)
        if existing and 'initial_positions' not in req:
            try:
                prev_raw = json.loads(existing['state_json'] or '{}')
            except Exception:
                prev_raw = {}
            old_init = float(existing['initial_cash'] or initial_cash)
            prev_clean, _ = _sanitize_or_repair_watch_state(
                old_init,
                float(existing['stop_loss_pct'] or stop_loss_pct),
                prev_raw,
                started_at=started_at,
            )
            cash_delta = round(initial_cash - old_init, 2)
            next_cash = round(float(prev_clean.get('cash', old_init)) + cash_delta, 2)
            if next_cash < -0.01:
                raise ValueError('调整后的初始资金量低于当前已建仓占用资金，请调高初始资金量或先减仓')
            stop_r = max(0.005, stop_loss_pct / 100.0)
            positions = [dict(p) for p in (prev_clean.get('positions') or [])]
            mv_total = 0.0
            for p in positions:
                cp = float(p.get('cost_price') or 0.0)
                cur = float(p.get('current_price') or cp or 0.0)
                mv = round(int(p.get('quantity') or 0) * cur, 2)
                p['market_value'] = mv
                p['lines'] = {
                    'cost': round(cp, 4),
                    'stop_loss': round(cp * (1.0 - stop_r), 4),
                    'trailing_stop': round(cur * (1.0 - stop_r * 0.6), 4),
                    'take_profit': round(cp * (1.0 + stop_r * 2.2), 4),
                }
                mv_total = round(mv_total + mv, 2)
            next_cash = round(max(0.0, next_cash), 2)
            next_eq = round(next_cash + mv_total, 2)
            denom = max(next_eq, initial_cash, 1.0)
            for p in positions:
                p['weight_pct'] = round((p['market_value'] / denom) * 100.0, 1)
            next_profit = round(next_eq - initial_cash, 2)
            next_ret = round((next_profit / initial_cash) * 100.0, 2) if initial_cash > 0 else 0.0
            sim_state = {
                **prev_clean,
                'cash': next_cash,
                'market_value': mv_total,
                'equity': next_eq,
                'profit': next_profit,
                'return_pct': next_ret,
                'positions': positions,
            }
        else:
            sim_state = _build_initial_watch_state(
                initial_cash,
                stop_loss_pct,
                initial_positions=req.get('initial_positions'),
                started_at=started_at,
                conn=conn,
            )
        conn.execute(
            '''INSERT INTO user_watch_strategies(
                strategy_id, title, cluster_label, relative_path,
                initial_cash, stop_loss_pct, fee_bps, check_interval, notify_channels,
                started_at, state_json, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(strategy_id) DO UPDATE SET
                title=excluded.title,
                cluster_label=excluded.cluster_label,
                relative_path=excluded.relative_path,
                initial_cash=excluded.initial_cash,
                stop_loss_pct=excluded.stop_loss_pct,
                fee_bps=excluded.fee_bps,
                check_interval=excluded.check_interval,
                notify_channels=excluded.notify_channels,
                state_json=excluded.state_json,
                updated_at=excluded.updated_at
            ''',
            (
                strategy_id, title, cluster_label, relative_path,
                initial_cash, stop_loss_pct, fee_bps, check_interval, notify_channels,
                started_at, json.dumps(sim_state, ensure_ascii=False), now_str,
            ),
        )
    watch_eval = {'evaluated': 0, 'dispatched': []}
    try:
        from . import account_cloud_sync
        account_cloud_sync.clear_tombstone('watch_strategy', strategy_id)
        account_cloud_sync.trigger_account_sync_async(force=True)
    except Exception:
        pass
    try:
        from . import mail_delivery
        mail_delivery.service.wake.set()
        watch_eval = evaluate_watch_strategies_and_notify(strategy_id=strategy_id, force=False, now_dt=now_dt)
    except Exception:
        pass
    out = payload(now_dt=now_dt)
    out['watch_eval'] = watch_eval
    return out


def _clean_asset_display_name(symbol: str, raw_name: str) -> str:
    s = str(symbol or '').strip()
    nm = str(raw_name or '').strip()
    if not nm or nm == s or nm.upper().startswith(('SHSE.', 'SZSE.')):
        return _WATCH_DEFAULT_NAMES.get(s.split('.', 1)[0], nm or s)
    return nm


def _compute_classic_template_weights(template_key: str, close_df, high_df, low_df, vol_df):
    import numpy as np
    import pandas as pd

    eps = 1e-8
    tk = str(template_key or '').lower()
    ret_1d = close_df.pct_change(1).fillna(0.0)
    vol_20 = ret_1d.rolling(20, min_periods=5).std().clip(lower=0.004).fillna(0.015)
    ma_20 = close_df.rolling(20, min_periods=5).mean()
    ma_60 = close_df.rolling(60, min_periods=10).mean()
    if 'reversion' in tk:
        std_20 = close_df.rolling(20, min_periods=5).std().clip(lower=eps)
        z = (close_df - ma_20) / std_20
        score = (-z).clip(lower=0.0) * (close_df >= 0.94 * ma_60).astype(float)
    elif 'breakout' in tk:
        hi_20 = high_df.shift(1).rolling(20, min_periods=5).max().fillna(close_df)
        score = ((close_df / (hi_20 + eps)) - 0.98).clip(lower=0.0) / vol_20
    elif 'factor' in tk:
        mom_20 = close_df.pct_change(20).fillna(0.0)
        vol_acc = (vol_df.rolling(5, min_periods=2).mean() / (vol_df.rolling(20, min_periods=5).mean() + eps)).clip(0.4, 2.5)
        score = (mom_20.clip(lower=0.0) * vol_acc) / vol_20
    else:
        # MA trend template
        score = ((ma_20 / (ma_60 + eps)) - 0.995).clip(lower=0.0) * (close_df >= ma_20).astype(float) / vol_20

    score = pd.DataFrame(score, index=close_df.index, columns=close_df.columns).fillna(0.0).clip(lower=0.0)
    rs = score.sum(axis=1).replace(0.0, np.nan)
    return score.div(rs, axis=0).fillna(0.0).mul(0.88)


def sync_watch_market_data(candidate_syms=None, *, force: bool = False) -> dict:
    """Incrementally pull fresh live quotes (`quote_snapshots`) and daily OHLCV bars (`market_daily_bars`)
    from the connected Data Backend for active watch candidates & held symbols.
    Strictly no-op in offline/isolated unit tests (`is_live_remote_enabled(need_market=True) == False`).
    """
    import time
    from urllib.parse import urlencode
    from . import on_demand_remote

    if not on_demand_remote.is_live_remote_enabled(need_market=True):
        return {'status': 'SKIPPED', 'reason': 'OFFLINE_OR_ISOLATED'}

    syms = list(dict.fromkeys(str(s).strip() for s in (candidate_syms or _WATCH_PRIORITY_UNIVERSE) if str(s).strip()))
    if not syms:
        return {'status': 'EMPTY'}

    now_m = time.monotonic()
    need_quotes = force or (now_m - _WATCH_MARKET_SYNC_STATE.get('quotes_ts', 0.0) >= 8.0)
    need_bars_check = force or (now_m - _WATCH_MARKET_SYNC_STATE.get('bars_ts', 0.0) >= 90.0)
    if not need_quotes and not need_bars_check:
        return {'status': 'THROTTLED'}

    if not _WATCH_MARKET_SYNC_LOCK.acquire(blocking=force):
        return {'status': 'BUSY'}
    try:
        now_m = time.monotonic()
        quotes_synced = 0
        bars_upserted = 0
        if force or (now_m - _WATCH_MARKET_SYNC_STATE.get('quotes_ts', 0.0) >= 8.0):
            try:
                from . import remote_market
                q_res = remote_market.refresh_live_quotes(timeout=8.0, overview_only=True)
                quotes_synced = int((q_res or {}).get('quotes') or 0)
                _WATCH_MARKET_SYNC_STATE['quotes_ts'] = time.monotonic()
            except Exception:
                _WATCH_MARKET_SYNC_STATE['quotes_ts'] = time.monotonic() - 4.0

        if force or (now_m - _WATCH_MARKET_SYNC_STATE.get('bars_ts', 0.0) >= 90.0):
            from . import data_backend_client as backend
            today_cn = datetime.now(CN_TZ).strftime('%Y-%m-%d')
            cutoff_220 = (datetime.now(CN_TZ) - timedelta(days=220)).strftime('%Y-%m-%d')
            recent_14 = (datetime.now(CN_TZ) - timedelta(days=14)).strftime('%Y-%m-%d')

            pairs = []
            for s in syms:
                qsym, lsym, is_idx = on_demand_remote.resolve_symbol_pair(s)
                if lsym:
                    pairs.append((qsym, lsym, is_idx))

            cold_pairs = []
            stale_pairs = []
            missing_quote_pairs = []
            with closing(connect()) as conn:
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if 'market_daily_bars' in tables:
                    disabled_ids: set[int] = set()
                    if 'data_sources' in tables:
                        for s_id, s_code, s_en in conn.execute('SELECT id, code, enabled FROM data_sources'):
                            sc = str(s_code or '')
                            if not s_en or sc.startswith('tdx') or sc == 'local_cache':
                                disabled_ids.add(int(s_id))
                    for qsym, lsym, is_idx in pairs:
                        rows = conn.execute(
                            "SELECT trade_date, source_id FROM market_daily_bars WHERE asset_symbol=? AND adjust_mode='none' AND trade_date>=?",
                            (lsym, cutoff_220),
                        ).fetchall()
                        valid_dates = [str(r[0])[:10] for r in rows if int(r[1] or 0) not in disabled_ids]
                        if len(set(valid_dates)) < 45:
                            cold_pairs.append((qsym, lsym, is_idx))
                        elif max(valid_dates) < today_cn:
                            stale_pairs.append((qsym, lsym, is_idx))
                        if 'quote_snapshots' in tables:
                            q_row = conn.execute(
                                'SELECT observed_at FROM quote_snapshots WHERE asset_symbol=? ORDER BY observed_at DESC LIMIT 1',
                                (lsym,),
                            ).fetchone()
                            if not q_row or str(q_row[0] or '')[:10] < today_cn:
                                missing_quote_pairs.append((qsym, lsym, is_idx))

            def _persist_bars_map(by_lsym: dict[str, list[dict]]):
                nonlocal bars_upserted
                if not by_lsym:
                    return
                now_utc = datetime.now(timezone.utc).isoformat()
                with closing(connect()) as w_conn, w_conn:
                    tbl_set = {r[0] for r in w_conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    b_cols = {r[1] for r in w_conn.execute('PRAGMA table_info(market_daily_bars)')}
                    has_meta_cols = 'captured_at' in b_cols and 'raw_path' in b_cols
                    src_r = (
                        w_conn.execute("SELECT id FROM data_sources WHERE code='emquant'").fetchone()
                        or w_conn.execute('SELECT id FROM data_sources ORDER BY id ASC LIMIT 1').fetchone()
                    ) if 'data_sources' in tbl_set else None
                    sid = int(src_r[0]) if src_r else 1
                    rows_to_upsert = []
                    for lsym, b_list in by_lsym.items():
                        deduped = on_demand_remote._dedup_daily_bars(b_list)
                        if not deduped:
                            continue
                        present_keys = {(b['trade_date'], b['adjust_mode']) for b in deduped}
                        for b in deduped:
                            td, adj = b['trade_date'], b['adjust_mode']
                            o_f, h_f, l_f, c_f = float(b['open']), float(b['high']), float(b['low']), float(b['close'])
                            v_f, a_f = float(b.get('volume') or 0.0), float(b.get('amount') or 0.0)
                            if has_meta_cols:
                                rows_to_upsert.append((lsym, td, adj, o_f, h_f, l_f, c_f, v_f, a_f, sid, now_utc, 'data_backend:watch_sync'))
                            else:
                                rows_to_upsert.append((lsym, adj, sid, td, o_f, h_f, l_f, c_f, v_f, a_f))
                            other_adj = 'qfq' if adj == 'none' else 'none'
                            if (td, other_adj) not in present_keys:
                                present_keys.add((td, other_adj))
                                if has_meta_cols:
                                    rows_to_upsert.append((lsym, td, other_adj, o_f, h_f, l_f, c_f, v_f, a_f, sid, now_utc, 'data_backend:watch_sync'))
                                else:
                                    rows_to_upsert.append((lsym, other_adj, sid, td, o_f, h_f, l_f, c_f, v_f, a_f))
                        bars_upserted += len(deduped)
                    if rows_to_upsert:
                        if has_meta_cols:
                            w_conn.executemany(
                                '''INSERT OR REPLACE INTO market_daily_bars(
                                    asset_symbol, trade_date, adjust_mode, open, high, low, close, volume, amount, source_id, captured_at, raw_path
                                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
                                rows_to_upsert,
                            )
                        else:
                            w_conn.executemany(
                                '''INSERT OR REPLACE INTO market_daily_bars(
                                    asset_symbol, adjust_mode, source_id, trade_date, open, high, low, close, volume, amount
                                ) VALUES (?,?,?,?,?,?,?,?,?,?)''',
                                rows_to_upsert,
                            )

            def _upsert_envelopes(target_pairs, envelopes_list):
                if not envelopes_list:
                    return
                by_lsym: dict[str, list[dict]] = {}
                for qsym, lsym, is_idx in target_pairs:
                    for env in envelopes_list:
                        b = on_demand_remote._envelope_to_daily_bar(env, qsym, lsym, is_idx)
                        if b is not None:
                            by_lsym.setdefault(lsym, []).append(b)
                _persist_bars_map(by_lsym)

            # 1) Hydrate cold symbols (220d window in small chunks)
            for idx in range(0, len(cold_pairs), 3):
                chunk = cold_pairs[idx : idx + 3]
                tokens = []
                for qsym, lsym, _ in chunk:
                    if qsym and qsym not in tokens:
                        tokens.append(qsym)
                    if lsym and lsym not in tokens:
                        tokens.append(lsym)
                envs = []
                try:
                    res = backend.request(
                        '/v1/records?' + urlencode({'type': 'daily_bar', 'symbol': ','.join(tokens), 'since': cutoff_220, 'limit': 500}),
                        timeout=12,
                    )
                    envs.extend(res.get('items') or [])
                except Exception:
                    pass
                _upsert_envelopes(chunk, envs)
                fb_map: dict[str, list[dict]] = {}
                for qsym, lsym, is_idx in chunk:
                    try:
                        kb = on_demand_remote._fetch_backend_klines_daily(qsym, lsym, is_idx, cutoff_220, limit=240)
                        if kb:
                            fb_map[lsym] = kb
                    except Exception:
                        pass
                _persist_bars_map(fb_map)

            # 2) Fast single-batch delta pull for stale symbols (14d window across all stale watch symbols)
            if stale_pairs:
                for idx in range(0, len(stale_pairs), 24):
                    chunk = stale_pairs[idx : idx + 24]
                    tokens = []
                    for qsym, lsym, _ in chunk:
                        if qsym and qsym not in tokens:
                            tokens.append(qsym)
                        if lsym and lsym not in tokens:
                            tokens.append(lsym)
                    try:
                        res = backend.request(
                            '/v1/records?' + urlencode({'type': 'daily_bar', 'symbol': ','.join(tokens), 'since': recent_14, 'limit': 500}),
                            timeout=10,
                        )
                        _upsert_envelopes(chunk, res.get('items') or [])
                    except Exception:
                        pass

            # 3) Auto-onboard any custom symbol not yet tracked in Data Backend live poller (non-blocking, throttled 1h)
            to_onboard = [
                (qsym, lsym)
                for qsym, lsym, is_idx in missing_quote_pairs
                if not is_idx and qsym.startswith(('SHSE.', 'SZSE.', 'BJSE.'))
                and (now_m - _WATCH_ONBOARD_TS.get(qsym, 0.0) >= 3600.0)
            ][:4]
            if to_onboard and on_demand_remote._can_spawn_bg_thread():
                for qsym, _ in to_onboard:
                    _WATCH_ONBOARD_TS[qsym] = now_m

                def _bg_onboard(items):
                    for q_s, l_s in items:
                        kind = 'ETF' if l_s.startswith(('159', '510', '511', '512', '513', '515', '516', '517', '518', '56', '58')) else 'EQUITY'
                        try:
                            backend.request(
                                '/v1/domain/research-pool/ensure',
                                body={'symbol': q_s, 'local_symbol': l_s, 'name': _WATCH_DEFAULT_NAMES.get(l_s, l_s), 'asset_type': kind},
                                timeout=25,
                            )
                        except Exception:
                            pass

                _threading.Thread(target=_bg_onboard, args=(to_onboard,), name='watch-pool-ensure', daemon=True).start()

            _WATCH_MARKET_SYNC_STATE['bars_ts'] = time.monotonic()

        return {'status': 'OK', 'quotes_synced': quotes_synced, 'bars_upserted': bars_upserted}
    finally:
        _WATCH_MARKET_SYNC_LOCK.release()


def compute_watch_strategy_signal(
    row_dict: dict,
    conn=None,
    *,
    sync_remote: bool = False,
    now_dt: datetime | None = None,
) -> dict:
    """Evaluate a watched user-domain strategy against real SQLite OHLCV bars + latest quote_snapshots
    to produce concrete 100-share-lot BUY / SELL / REBALANCE legs.
    Never mutates `user_watch_strategies`. Gracefully returns `has_signal=False` when market bars are absent.
    """
    import numpy as np
    import pandas as pd

    own = conn is None
    if own or sync_remote:
        try:
            st_pre = json.loads(row_dict.get('state_json') or '{}')
            held_pre = [str(p.get('symbol') or '').strip() for p in (st_pre.get('positions') or []) if float(p.get('quantity') or 0) > 0 and p.get('symbol')]
            sync_watch_market_data([*held_pre, *_WATCH_PRIORITY_UNIVERSE], force=False)
        except Exception:
            pass
    db = connect() if own else conn
    try:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'market_daily_bars' not in tables:
            return {'has_signal': False, 'reason': 'NO_MARKET_TABLE'}

        strategy_id = str(row_dict.get('strategy_id') or '').strip()
        title = str(row_dict.get('title') or strategy_id).strip()
        initial_cash = float(row_dict.get('initial_cash') or 100000.0)
        stop_loss_pct = float(row_dict.get('stop_loss_pct') or 10.0)
        fee_bps = float(row_dict.get('fee_bps') or 2.0)
        stop_r = max(0.005, stop_loss_pct / 100.0)
        state = json.loads(row_dict.get('state_json') or '{}')
        cash = float(state.get('cash', initial_cash))
        cur_positions = [dict(p) for p in (state.get('positions') or []) if int(p.get('quantity') or 0) > 0]

        names = dict(_WATCH_DEFAULT_NAMES)
        if 'assets' in tables:
            for s_sym, s_nm in db.execute('SELECT symbol, name FROM assets'):
                if s_sym and s_nm:
                    base_s = str(s_sym).split('.', 1)[0]
                    cleaned = _clean_asset_display_name(base_s, str(s_nm))
                    names[str(s_sym)] = cleaned
                    names[base_s] = cleaned

        disabled_ids: set[int] = set()
        if 'data_sources' in tables:
            for s_id, s_code, s_en in db.execute('SELECT id, code, enabled FROM data_sources'):
                sc = str(s_code or '')
                if not s_en or sc.startswith('tdx') or sc == 'local_cache':
                    disabled_ids.add(int(s_id))

        held_syms = [str(p.get('symbol') or '').strip() for p in cur_positions if p.get('symbol')]
        candidate_syms = list(dict.fromkeys([*held_syms, *_WATCH_PRIORITY_UNIVERSE]))
        ph = ','.join('?' for _ in candidate_syms)
        eval_now_cn = _coerce_cn_dt(now_dt)
        eval_today_cn = eval_now_cn.strftime('%Y-%m-%d')
        cutoff_dt = (eval_now_cn - timedelta(days=220)).strftime('%Y-%m-%d')
        if now_dt is not None:
            bar_rows = db.execute(
                f'''SELECT asset_symbol, trade_date, open, high, low, close, volume, source_id
                    FROM market_daily_bars
                    WHERE asset_symbol IN ({ph}) AND adjust_mode='none' AND trade_date >= ? AND substr(trade_date, 1, 10) <= ?
                    ORDER BY trade_date''',
                [*candidate_syms, cutoff_dt, eval_today_cn],
            ).fetchall()
        else:
            bar_rows = db.execute(
                f'''SELECT asset_symbol, trade_date, open, high, low, close, volume, source_id
                    FROM market_daily_bars
                    WHERE asset_symbol IN ({ph}) AND adjust_mode='none' AND trade_date >= ?
                    ORDER BY trade_date''',
                [*candidate_syms, cutoff_dt],
            ).fetchall()

        by_sym: dict[str, dict[str, tuple[float, float, float, float, float]]] = {}
        all_dates: set[str] = set()
        for sym, dt, o, h, l, c, v, src_id in bar_rows:
            if int(src_id or 0) in disabled_ids or not c or float(c) <= 0:
                continue
            d_s = str(dt)[:10]
            px_c = float(c)
            all_dates.add(d_s)
            by_sym.setdefault(str(sym), {})[d_s] = (
                float(o or px_c),
                max(float(h or px_c), px_c),
                min(float(l or px_c), px_c),
                px_c,
                max(float(v or 1.0e5), 1.0),
            )

        if len(all_dates) < 20:
            return {'has_signal': False, 'reason': 'INSUFFICIENT_MARKET_BARS'}

        max_bar_dt = max(all_dates)
        if 'quote_snapshots' in tables:
            for sym in list(by_sym.keys()):
                if now_dt is not None:
                    q = db.execute(
                        'SELECT price, observed_at FROM quote_snapshots WHERE asset_symbol=? AND substr(observed_at, 1, 10) <= ? ORDER BY observed_at DESC, rowid DESC LIMIT 1',
                        (sym, eval_today_cn),
                    ).fetchone()
                else:
                    q = db.execute(
                        'SELECT price, observed_at FROM quote_snapshots WHERE asset_symbol=? ORDER BY observed_at DESC, rowid DESC LIMIT 1',
                        (sym,),
                    ).fetchone()
                if q and q[0] and float(q[0]) > 0:
                    px = float(q[0])
                    obs_d = str(q[1] or '')[:10] or max_bar_dt
                    if obs_d >= max_bar_dt and (now_dt is None or obs_d <= eval_today_cn):
                        prev = by_sym[sym].get(obs_d)
                        if prev:
                            by_sym[sym][obs_d] = (prev[0], max(prev[1], px), min(prev[2], px), px, prev[4])
                        else:
                            all_dates.add(obs_d)
                            by_sym[sym][obs_d] = (px, px, px, px, 1.0e5)

        dates = sorted(all_dates)[-120:]
        valid_syms = [s for s in candidate_syms if s in by_sym and len(by_sym[s]) >= 20]
        if len(valid_syms) < 3:
            return {'has_signal': False, 'reason': 'INSUFFICIENT_UNIVERSE'}

        close_df = pd.DataFrame(
            {s: [by_sym[s].get(d, (np.nan,) * 5)[3] for d in dates] for s in valid_syms}, index=dates, dtype=float
        ).ffill().bfill()
        high_df = pd.DataFrame(
            {s: [by_sym[s].get(d, (np.nan,) * 5)[1] for d in dates] for s in valid_syms}, index=dates, dtype=float
        ).ffill().bfill()
        low_df = pd.DataFrame(
            {s: [by_sym[s].get(d, (np.nan,) * 5)[2] for d in dates] for s in valid_syms}, index=dates, dtype=float
        ).ffill().bfill()
        vol_df = pd.DataFrame(
            {s: [by_sym[s].get(d, (np.nan,) * 5)[4] for d in dates] for s in valid_syms}, index=dates, dtype=float
        ).ffill().fillna(1.0e5)

        live_prices = {s: round(float(close_df[s].iloc[-1]), 4) for s in valid_syms if float(close_df[s].iloc[-1]) > 0}

        # 1. Check stop-loss / take-profit discipline triggers on existing positions (respecting A-share T+1)
        t1_locked_map = _compute_t1_locked_qty_map(state, eval_today_cn)
        forced_sell_syms: set[str] = set()
        stop_reasons: list[str] = []
        live_pos_val = 0.0
        for p in cur_positions:
            psym = str(p.get('symbol') or '').strip()
            pqty = int(p.get('quantity') or 0)
            pcost = float(p.get('cost_price') or 0.0)
            ppx = live_prices.get(psym) or float(p.get('current_price') or pcost or 0.0)
            if ppx > 0:
                live_prices[psym] = round(ppx, 4)
            live_pos_val += pqty * ppx
            sellable_pqty = max(0, pqty - t1_locked_map.get(psym, 0))
            sl_line = float((p.get('lines') or {}).get('stop_loss') or (pcost * (1.0 - stop_r)))
            if sellable_pqty > 0 and ppx > 0 and sl_line > 0 and ppx <= sl_line:
                forced_sell_syms.add(psym)
                stop_reasons.append(f"{_clean_asset_display_name(psym, p.get('name') or names.get(psym, psym))}({psym}) 现价 ¥{ppx:.4f} 触及止损线 ¥{sl_line:.4f}")

        live_equity = round(max(0.0, cash) + live_pos_val, 2)
        if live_equity < 500.0:
            return {'has_signal': False, 'reason': 'EQUITY_TOO_LOW'}

        # 2. Execute strategy's verified `generate_target_weights` (or classic template)
        weights_df = None
        norm_sid = strategy_id.replace('-', '_').lower()
        if 'classic_strategy_' in norm_sid:
            weights_df = _compute_classic_template_weights(norm_sid, close_df, high_df, low_df, vol_df)
        else:
            try:
                from . import skill_backtest, skill_code_harness
                cat = skill_backtest.catalogue_payload()
                sel = next(
                    (
                        s for s in (cat.get('strategies') or [])
                        if strategy_id in (s.get('strategy_id'), s.get('skill_id'), s.get('skill_dir_name'))
                        or str(s.get('strategy_id') or '').replace('-', '_').lower() == norm_sid
                    ),
                    None,
                )
                s_dir = skill_backtest._resolve_strategy_skill_dir(sel) if sel else None
                bundle = skill_code_harness.load_skill_code_bundle(
                    skill_dir=s_dir,
                    skill_kind='strategy_skill',
                    skill_id=strategy_id,
                    title=title,
                    auto_materialize=False,
                )
                code_str = str(bundle.get('generated_code') or '').strip()
                if code_str and skill_code_harness.validate_skill_code_ast(code_str, 'strategy_skill').get('ok'):
                    b_src = __builtins__ if isinstance(__builtins__, dict) else vars(__builtins__)
                    safe_b = {
                        k: b_src[k]
                        for k in (
                            'abs', 'min', 'max', 'sum', 'len', 'range', 'enumerate', 'zip',
                            'float', 'int', 'bool', 'str', 'dict', 'list', 'tuple', 'set',
                            'round', 'sorted', 'isinstance', '__import__',
                        )
                        if k in b_src
                    }
                    ns = {'__builtins__': safe_b, 'np': np, 'numpy': np, 'pd': pd, 'pandas': pd, 'math': math}
                    exec(compile(code_str, '<watch_strategy_operator>', 'exec'), ns)
                    fn = ns.get('generate_target_weights')
                    if callable(fn):
                        weights_df = fn(
                            close_df,
                            high_df,
                            low_df,
                            vol_df,
                            {
                                'stop_loss_pct': round(stop_r, 4),
                                'fee_bps': fee_bps,
                                'rebalance_days': 1,
                                'top_n': 4,
                                'max_gross_exposure': 0.88,
                            },
                        )
            except Exception:
                weights_df = None

        if weights_df is None or getattr(weights_df, 'empty', True):
            weights_df = _compute_classic_template_weights('ma', close_df, high_df, low_df, vol_df)

        last_row = weights_df.iloc[-1].fillna(0.0).clip(lower=0.0)
        raw_positive = [
            (str(sym), float(w))
            for sym, w in last_row.sort_values(ascending=False).items()
            if float(w) >= 0.025 and str(sym) not in forced_sell_syms and live_prices.get(str(sym), 0) > 0
        ]
        # Filter to symbols whose 100-share lot fits reasonably inside the user's capital (<= 48% of total equity, or <= 88% if single affordable target)
        max_single_lot = live_equity * 0.48
        affordable = [
            (sym, w) for sym, w in raw_positive
            if (live_prices[sym] * 100.0 * (1.0 + fee_bps / 10000.0)) <= max_single_lot
        ]
        if not affordable:
            affordable = [
                (sym, w) for sym, w in raw_positive
                if (live_prices[sym] * 100.0 * (1.0 + fee_bps / 10000.0)) <= live_equity * 0.90
            ]

        top_targets = affordable[:4]
        raw_total_w = sum(w for _, w in last_row.items() if float(w) > 0)
        desired_gross = min(0.88, max(0.55, float(raw_total_w or 0.82)))
        sub_sum = sum(w for _, w in top_targets)
        target_weights: dict[str, float] = {}
        if sub_sum > 1e-8:
            for sym, w in top_targets:
                target_weights[sym] = round((w / sub_sum) * desired_gross, 4)

        cur_qty_map = {str(p['symbol']): int(p.get('quantity') or 0) for p in cur_positions if p.get('symbol')}
        target_qty_map: dict[str, int] = {}
        for sym, tw in target_weights.items():
            px = live_prices.get(sym, 0.0)
            lot_cost = px * 100.0 * (1.0 + fee_bps / 10000.0)
            if lot_cost > 0:
                target_qty_map[sym] = int((live_equity * tw) // lot_cost) * 100

        sell_legs: list[dict] = []
        projected_sell_cash = 0.0
        for sym, c_qty in cur_qty_map.items():
            sellable_qty = max(0, c_qty - t1_locked_map.get(sym, 0))
            if sellable_qty <= 0:
                continue  # A-share T+1 locked: cannot sell shares bought today
            t_qty = 0 if sym in forced_sell_syms else target_qty_map.get(sym, 0)
            if t_qty < c_qty:
                raw_diff = c_qty - t_qty
                diff_qty = min(raw_diff, sellable_qty)
                if diff_qty < sellable_qty:
                    diff_qty = (diff_qty // 100) * 100
                px = live_prices.get(sym) or float(next((p.get('current_price') or p.get('cost_price') for p in cur_positions if p.get('symbol') == sym), 0.0))
                if px <= 0 or diff_qty <= 0:
                    continue
                # Skip tiny partial trim noise unless exiting all sellable shares or stop-loss triggered
                if t_qty > 0 and diff_qty < sellable_qty and sym not in forced_sell_syms and (diff_qty * px) < max(500.0, live_equity * 0.05):
                    continue
                sell_legs.append({
                    'action': 'SELL',
                    'symbol': sym,
                    'name': _clean_asset_display_name(sym, names.get(sym, sym)),
                    'price': round(px, 4),
                    'quantity': int(diff_qty),
                })
                projected_sell_cash += round(diff_qty * px * (1.0 - fee_bps / 10000.0), 2)

        avail_buy_cash = round(max(0.0, cash) + projected_sell_cash, 2)
        buy_legs: list[dict] = []
        for sym, t_qty in target_qty_map.items():
            c_qty = cur_qty_map.get(sym, 0)
            if t_qty > c_qty:
                diff_qty = ((t_qty - c_qty) // 100) * 100
                px = live_prices.get(sym, 0.0)
                if px <= 0 or diff_qty < 100:
                    continue
                unit_lot = px * 100.0 * (1.0 + fee_bps / 10000.0)
                max_lots = int(avail_buy_cash // unit_lot) if unit_lot > 0 else 0
                exec_qty = min(diff_qty, max_lots * 100)
                if exec_qty < 100:
                    continue
                if c_qty > 0 and (exec_qty * px) < max(500.0, live_equity * 0.05):
                    continue
                avail_buy_cash = round(max(0.0, avail_buy_cash - exec_qty * px * (1.0 + fee_bps / 10000.0)), 2)
                buy_legs.append({
                    'action': 'BUY',
                    'symbol': sym,
                    'name': _clean_asset_display_name(sym, names.get(sym, sym)),
                    'price': round(px, 4),
                    'quantity': int(exec_qty),
                })

        ordered_legs = sell_legs + buy_legs
        if not ordered_legs:
            return {'has_signal': False, 'reason': 'ALREADY_ALIGNED', 'as_of_date': dates[-1]}

        # When positions already exist and no stop-loss fired, require meaningful portfolio turnover (>= 8% equity or >= ¥600)
        if cur_positions and not stop_reasons:
            turnover_val = sum(lg['price'] * lg['quantity'] for lg in ordered_legs)
            if turnover_val < max(600.0, live_equity * 0.08):
                return {'has_signal': False, 'reason': 'BELOW_REBALANCE_BAND', 'as_of_date': dates[-1]}

        if len(ordered_legs) == 1:
            action = ordered_legs[0]['action']
        else:
            action = 'REBALANCE'

        if stop_reasons:
            reason_text = f"盯盘风控触发：{'；'.join(stop_reasons)}，同步执行组合再平衡"
        elif not cur_positions:
            reason_text = f"策略启动首日建仓调仓信号（基于截至 {dates[-1]} 最新行情截面计算目标权重，回复「收到」后自动同步建仓）"
        else:
            reason_text = f"盯盘截面调仓信号（截至 {dates[-1]} 目标权重偏离超过调仓阈值，回复「收到」后自动同步调仓）"

        sig_parts = ','.join(f"{lg['action']}:{lg['symbol']}:{lg['quantity']}" for lg in ordered_legs)
        signature = f"{dates[-1]}|{action}|{sig_parts}"
        return {
            'has_signal': True,
            'strategy_id': strategy_id,
            'strategy_title': title,
            'action': action,
            'legs': ordered_legs,
            'reason': reason_text,
            'as_of_date': dates[-1],
            'signature': signature,
            'stop_loss_triggered': bool(stop_reasons),
            't1_locked_symbols': {k: v for k, v in t1_locked_map.items() if v > 0},
        }
    finally:
        if own:
            db.close()


def _interval_seconds(label: str) -> float:
    s = str(label or '')
    if '15' in s and '分' in s:
        return 900.0
    if '日线' in s or '收盘' in s:
        return 3600.0
    return 10.0


def evaluate_watch_strategies_and_notify(
    strategy_id: str | None = None,
    *,
    force: bool = False,
    respect_interval: bool = False,
    now_dt: datetime | None = None,
) -> dict:
    """Evaluate active watch strategies and dispatch BUY/SELL/REBALANCE notifications via `mail_delivery`.
    - Strictly enforces target symbol trading-hours windows (never sends/resends outside tradable hours).
    - Re-sends unconfirmed alerts every 30 minutes (`RESEND_INTERVAL_SECONDS = 1800`) during tradable hours
      with the exact same `confirm_id` until user confirms, rejects, or today's trading session ends.
    - Auto-expires unconfirmed alerts at session end / next day without replaying yesterday's unfinished order.
    - Respects same-day `'不接受调仓内容'` (`DECLINED_TODAY`) silence and resumes fresh evaluation next trading day.
    Positions remain 100% untouched until user replies '收到'.
    """
    import time
    from . import mail_delivery

    ensure_watch_tables()
    mail_delivery.setup()
    st = mail_delivery.smtp_status(include_official=True)
    if not st.get('any_channel_enabled'):
        if force:
            raise ValueError('当前尚未绑定或启用任何盯盘通知渠道，请先在「盯盘通知设置」绑定邮箱/飞书后再推送调仓通知')
        return {'ok': False, 'evaluated': 0, 'dispatched': [], 'skipped_reason': 'NO_ACTIVE_CHANNEL'}

    eval_now_cn = _coerce_cn_dt(now_dt)
    eval_now_utc = eval_now_cn.astimezone(timezone.utc)
    today_cn = eval_now_cn.strftime('%Y-%m-%d')
    now_cn_str = eval_now_cn.strftime('%Y-%m-%d %H:%M:%S')
    clean_target = str(strategy_id or '').strip().removeprefix('watch-')
    now_mono = time.monotonic()
    dispatched = []
    skipped = []

    with closing(connect()) as conn:
        expire_stale_trade_confirmations(conn, now_dt=eval_now_cn)

        if clean_target:
            rows = [
                dict(r)
                for r in conn.execute(
                    'SELECT * FROM user_watch_strategies WHERE strategy_id=?', (clean_target,)
                ).fetchall()
            ]
        else:
            rows = [
                dict(r)
                for r in conn.execute('SELECT * FROM user_watch_strategies ORDER BY started_at ASC').fetchall()
            ]

        if not rows and clean_target and force:
            raise ValueError('未找到该运行中的盯盘策略')

        if rows:
            try:
                held_all = []
                for rd_item in rows:
                    st_item = json.loads(rd_item.get('state_json') or '{}')
                    for wp in (st_item.get('positions') or []):
                        if float(wp.get('quantity') or 0) > 0 and wp.get('symbol'):
                            held_all.append(str(wp['symbol']).strip())
                sync_watch_market_data([*held_all, *_WATCH_PRIORITY_UNIVERSE], force=force)
            except Exception:
                pass

        evaluated_count = 0
        for rd in rows:
            sid = str(rd['strategy_id'])
            if respect_interval and not force:
                min_gap = _interval_seconds(rd.get('check_interval') or '')
                last_ts = _LAST_WATCH_EVAL_MONO.get(sid, 0.0)
                if (now_mono - last_ts) < min_gap:
                    skipped.append({'strategy_id': sid, 'reason': 'INTERVAL_THROTTLED'})
                    continue
            _LAST_WATCH_EVAL_MONO[sid] = now_mono
            evaluated_count += 1

            state = json.loads(rd.get('state_json') or '{}')

            # 1) Active same-day AWAITING_CONFIRM row -> check trading window & 30-min re-send timer
            pending_row = conn.execute(
                "SELECT * FROM trade_confirm_queue WHERE strategy_id=? AND status='AWAITING_CONFIRM' ORDER BY created_at DESC LIMIT 1",
                (sid,),
            ).fetchone()
            if pending_row is not None:
                prow = dict(pending_row)
                cid = str(prow['confirm_id'])
                p_legs = None
                if prow.get('rebalance_legs_json'):
                    try:
                        p_legs = json.loads(prow['rebalance_legs_json'])
                    except Exception:
                        p_legs = None
                if isinstance(p_legs, list) and p_legs:
                    pending_syms = [
                        str(lg.get('symbol') or '').strip()
                        for lg in p_legs
                        if isinstance(lg, dict) and lg.get('symbol')
                    ]
                else:
                    pending_syms = [str(prow.get('symbol') or '').strip()] if prow.get('symbol') else []

                sess = get_symbol_trading_session(pending_syms, now_dt=eval_now_cn, conn=conn)
                if not sess['is_open']:
                    if sess['has_ended_today']:
                        with conn:
                            conn.execute(
                                "UPDATE trade_confirm_queue SET status='EXPIRED', position_applied=0 WHERE confirm_id=? AND status='AWAITING_CONFIRM'",
                                (cid,),
                            )
                    skipped.append({
                        'strategy_id': sid,
                        'reason': 'OUTSIDE_TRADING_HOURS',
                        'trading_session': sess['session_label'],
                        'confirm_id': cid,
                    })
                    continue

                last_sent_raw = prow.get('last_sent_at') or prow.get('created_at')
                last_sent_dt = _parse_utc_dt(last_sent_raw) or eval_now_utc
                elapsed = max(0.0, (eval_now_utc - last_sent_dt).total_seconds())
                if elapsed < RESEND_INTERVAL_SECONDS and not force:
                    skipped.append({
                        'strategy_id': sid,
                        'reason': 'AWAITING_USER_CONFIRM',
                        'confirm_id': cid,
                        'next_resend_in_sec': max(1, int(RESEND_INTERVAL_SECONDS - elapsed)),
                    })
                    continue

                resent = mail_delivery.resend_trade_alert(cid, now_dt=eval_now_cn)
                if resent.get('resent'):
                    out_legs = p_legs or [{
                        'action': prow['action'],
                        'symbol': prow['symbol'],
                        'name': prow['name'],
                        'price': prow['price'],
                        'quantity': prow['quantity'],
                    }]
                    dispatched.append({
                        'strategy_id': sid,
                        'confirm_id': cid,
                        'action': prow['action'],
                        'legs': out_legs,
                        'channels_dispatched': resent.get('channels_dispatched') or [],
                        'resent': True,
                        'send_count': int(resent.get('send_count') or 2),
                    })
                else:
                    skipped.append({
                        'strategy_id': sid,
                        'reason': resent.get('reason') or 'RESEND_SKIPPED',
                        'confirm_id': cid,
                    })
                continue

            # 2) Same-day user rejection ("不接受调仓内容") -> keep holdings unchanged & stay silent today
            if not force and str(state.get('declined_trade_date') or '') == today_cn:
                skipped.append({
                    'strategy_id': sid,
                    'reason': 'DECLINED_TODAY',
                    'trade_date': today_cn,
                })
                continue

            # 3) Compute fresh strategy signal on latest bars/quotes against current holdings
            sig_res = compute_watch_strategy_signal(rd, conn=conn, now_dt=eval_now_cn)
            if not sig_res.get('has_signal'):
                ref_syms = [
                    str(p.get('symbol') or '').strip()
                    for p in (state.get('positions') or [])
                    if p.get('symbol')
                ] or ['510300']
                ref_sess = get_symbol_trading_session(ref_syms, now_dt=eval_now_cn, conn=conn)
                if not ref_sess['is_open']:
                    skipped.append({
                        'strategy_id': sid,
                        'reason': 'OUTSIDE_TRADING_HOURS',
                        'trading_session': ref_sess['session_label'],
                    })
                else:
                    skipped.append({'strategy_id': sid, 'reason': sig_res.get('reason') or 'NO_SIGNAL'})
                continue

            legs = sig_res['legs']
            leg_syms = [str(lg.get('symbol') or '').strip() for lg in legs if lg.get('symbol')]
            sess = get_symbol_trading_session(leg_syms, now_dt=eval_now_cn, conn=conn)
            if not sess['is_open']:
                skipped.append({
                    'strategy_id': sid,
                    'reason': 'OUTSIDE_TRADING_HOURS',
                    'trading_session': sess['session_label'],
                })
                continue

            if (
                str(state.get('last_confirmed_trade_date') or '') == today_cn
                and not sig_res.get('stop_loss_triggered')
            ):
                skipped.append({
                    'strategy_id': sid,
                    'reason': 'ALREADY_REBALANCED_TODAY',
                    'trade_date': today_cn,
                })
                continue

            first = legs[0]
            expires_utc_iso = sess['session_end_dt'].astimezone(timezone.utc).isoformat()
            alert_req = {
                'strategy_id': sid,
                'strategy_title': sig_res['strategy_title'],
                'action': sig_res['action'],
                'symbol': first['symbol'],
                'name': first['name'],
                'price': first['price'],
                'quantity': first['quantity'],
                'reason': sig_res['reason'],
                'expires_at': expires_utc_iso,
                'trade_date': sess['trade_date'],
            }
            if sig_res['action'] == 'REBALANCE' or len(legs) > 1:
                alert_req['action'] = 'REBALANCE'
                alert_req['rebalance_legs'] = legs

            alert = mail_delivery.dispatch_trade_alert(alert_req, now_dt=eval_now_cn)
            state['last_dispatched_signal_sig'] = sig_res['signature']
            state['last_dispatched_trade_date'] = today_cn
            state['last_auto_signal_at'] = now_cn_str
            state['last_auto_confirm_id'] = alert.get('confirm_id')
            with conn:
                conn.execute(
                    'UPDATE user_watch_strategies SET state_json=?, updated_at=? WHERE strategy_id=?',
                    (json.dumps(state, ensure_ascii=False), now_cn_str, sid),
                )
            dispatched.append({
                'strategy_id': sid,
                'confirm_id': alert.get('confirm_id'),
                'action': alert_req['action'],
                'legs': legs,
                'channels_dispatched': alert.get('channels_dispatched') or [],
                'resent': False,
                'send_count': 1,
                'expires_at': alert.get('expires_at'),
                'trade_date': sess['trade_date'],
            })

    return {
        'ok': True,
        'evaluated': evaluated_count,
        'dispatched_count': len(dispatched),
        'dispatched': dispatched,
        'skipped': skipped,
    }


def archive_watch_strategy(req: dict):
    ensure_watch_tables()
    raw_id = str(req.get('strategy_id') or req.get('id') or '').strip()
    strategy_id = raw_id.removeprefix('watch-')
    if not strategy_id:
        raise ValueError('请指定要归档的运行中策略')
    now_str = _now_cn_str()
    with closing(connect()) as conn, conn:
        row = conn.execute(
            'SELECT * FROM user_watch_strategies WHERE strategy_id=?',
            (strategy_id,),
        ).fetchone()
        if not row:
            raise ValueError('未找到该运行中的策略，可能已归档')
        item = dict(row)
        state = json.loads(item.get('state_json') or '{}')
        initial_cash = float(item['initial_cash'])
        fee_bps = float(item.get('fee_bps') or 2.0)
        positions = state.get('positions') or []
        cash = float(state.get('cash') or 0.0)
        sell_details = []
        total_proceeds = 0.0
        for p in positions:
            qty = int(p.get('quantity') or 0)
            px = float(p.get('current_price') or p.get('cost_price') or 0.0)
            gross = round(qty * px, 2)
            fee = round(gross * (fee_bps / 10000.0), 2)
            net_val = round(gross - fee, 2)
            total_proceeds += net_val
            sell_details.append({
                'symbol': p.get('symbol'),
                'name': p.get('name'),
                'sold_quantity': qty,
                'sell_price': px,
                'net_proceeds': net_val,
                'realized_profit': round(net_val - float(p.get('cost_price') or px) * qty, 2),
            })
        final_cash = round(cash + total_proceeds, 2) if positions else float(state.get('equity') or initial_cash)
        realized_profit = round(final_cash - initial_cash, 2)
        realized_return_pct = round((realized_profit / initial_cash) * 100.0, 2) if initial_cash > 0 else 0.0
        summary_parts = [f"卖出 {d['symbol']} {d['name']} {d['sold_quantity']} 股（成交 ¥{d['net_proceeds']:,.2f}）" for d in sell_details]
        liquidation_summary = (
            f"策略已停止并全仓卖出全部持有资产（{'；'.join(summary_parts) if summary_parts else '无持仓标的'}），"
            f"全部转为现金结算 ¥{final_cash:,.2f}。"
        )
        conn.execute(
            '''INSERT INTO user_strategy_history_logs(
                strategy_id, title, cluster_label, relative_path,
                initial_cash, final_cash, realized_profit, realized_return_pct,
                stop_loss_pct, fee_bps, check_interval, notify_channels,
                started_at, archived_at, liquidation_summary, liquidated_positions_json
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (
                strategy_id,
                item['title'],
                item.get('cluster_label') or '',
                item.get('relative_path') or '',
                initial_cash,
                final_cash,
                realized_profit,
                realized_return_pct,
                float(item.get('stop_loss_pct') or 10.0),
                fee_bps,
                item.get('check_interval') or '实时 5 秒级盯盘',
                item.get('notify_channels') or _default_notify_channels(),
                item['started_at'],
                now_str,
                liquidation_summary,
                json.dumps(sell_details, ensure_ascii=False),
            ),
        )
        conn.execute('DELETE FROM user_watch_strategies WHERE strategy_id=?', (strategy_id,))
    try:
        from . import account_cloud_sync
        account_cloud_sync.record_tombstone('watch_strategy', strategy_id)
        account_cloud_sync.trigger_account_sync_async(force=True)
    except Exception:
        pass
    return payload()


def apply_confirmed_trade(
    strategy_id,
    action,
    symbol,
    name,
    price,
    quantity,
    legs=None,
    confirm_id='',
    conn=None,
) -> dict:
    """Apply a user-confirmed ('收到') BUY/SELL/REBALANCE trade to an active watch strategy.
    Never guesses a strategy when strategy_id is empty.
    """
    sid = str(strategy_id or '').strip().removeprefix('watch-')
    if not sid:
        return {'applied': False, 'reason': 'NO_STRATEGY_LINKED'}

    own = conn is None
    db = connect() if own else conn
    try:
        has_table = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_watch_strategies'"
        ).fetchone()
        if not has_table:
            return {'applied': False, 'reason': 'STRATEGY_NOT_FOUND', 'strategy_id': sid}
        row = db.execute(
            'SELECT * FROM user_watch_strategies WHERE strategy_id=?',
            (sid,),
        ).fetchone()
        if not row:
            return {'applied': False, 'reason': 'STRATEGY_NOT_FOUND', 'strategy_id': sid}

        item = dict(row)
        state = json.loads(item.get('state_json') or '{}')
        initial_cash = float(item.get('initial_cash') or 100000.0)
        stop_loss_pct = float(item.get('stop_loss_pct') or 10.0)
        fee_bps = float(item.get('fee_bps') or 2.0)
        stop_r = max(0.005, stop_loss_pct / 100.0)

        cash = float(state.get('cash') or 0.0)
        positions = [dict(p) for p in (state.get('positions') or [])]
        curve = list(state.get('curve') or [])

        before = {
            'cash': round(cash, 2),
            'market_value': round(float(state.get('market_value') or 0.0), 2),
            'equity': round(float(state.get('equity') or initial_cash), 2),
            'positions_count': len(positions),
            'positions': [
                {'symbol': p.get('symbol'), 'quantity': int(p.get('quantity') or 0), 'cost_price': float(p.get('cost_price') or 0.0)}
                for p in positions
            ],
        }

        act = str(action or '').strip().upper()
        if act == 'REBALANCE' and isinstance(legs, list) and legs:
            sell_legs = [lg for lg in legs if str((lg or {}).get('action') or '').strip().upper() == 'SELL']
            buy_legs = [lg for lg in legs if str((lg or {}).get('action') or '').strip().upper() != 'SELL']
            ordered_legs = sell_legs + buy_legs
        else:
            ordered_legs = [{
                'action': act if act in ('BUY', 'SELL') else 'BUY',
                'symbol': symbol,
                'name': name,
                'price': price,
                'quantity': quantity,
            }]

        confirmed_td = str(state.get('last_dispatched_trade_date') or '') or _current_watch_now_cn().strftime('%Y-%m-%d')
        executed_legs = []
        for leg in ordered_legs:
            la = str((leg or {}).get('action') or '').strip().upper()
            lsym = str((leg or {}).get('symbol') or '').strip()
            lname = str((leg or {}).get('name') or lsym).strip()
            lpx = float((leg or {}).get('price') or 0.0)
            lqty = int((leg or {}).get('quantity') or 0)
            if not lsym or lpx <= 0 or lqty <= 0:
                continue

            if la == 'BUY':
                unit_total = lpx * (1.0 + fee_bps / 10000.0)
                total_cost = round(lqty * unit_total, 2)
                exec_qty = lqty
                if total_cost > cash + 1e-6:
                    exec_qty = int(max(0.0, cash) // unit_total) if unit_total > 0 else 0
                    total_cost = round(exec_qty * unit_total, 2)
                if exec_qty <= 0:
                    executed_legs.append({
                        'action': 'BUY',
                        'symbol': lsym,
                        'name': lname,
                        'requested_quantity': lqty,
                        'executed_quantity': 0,
                        'price': round(lpx, 4),
                        'note': '可用现金不足，未买入',
                    })
                    continue
                cash = round(max(0.0, cash - total_cost), 2)
                existing = next((p for p in positions if str(p.get('symbol')) == lsym), None)
                if existing is not None:
                    old_qty = int(existing.get('quantity') or 0)
                    old_cost = float(existing.get('cost_price') or lpx)
                    new_qty = old_qty + exec_qty
                    new_cost = round(((old_qty * old_cost) + (exec_qty * lpx)) / new_qty, 4)
                    prev_today_qty = (
                        int(existing.get('bought_today_qty') or 0)
                        if str(existing.get('last_buy_trade_date') or '')[:10] == confirmed_td
                        else 0
                    )
                    existing['quantity'] = new_qty
                    existing['cost_price'] = new_cost
                    existing['current_price'] = round(lpx, 4)
                    existing['last_buy_trade_date'] = confirmed_td
                    existing['bought_today_qty'] = prev_today_qty + exec_qty
                    if lname and not existing.get('name'):
                        existing['name'] = lname
                else:
                    positions.append({
                        'symbol': lsym,
                        'name': lname,
                        'quantity': exec_qty,
                        'cost_price': round(lpx, 4),
                        'current_price': round(lpx, 4),
                        'market_value': 0.0,
                        'profit': 0.0,
                        'return_pct': 0.0,
                        'weight_pct': 0.0,
                        'last_buy_trade_date': confirmed_td,
                        'bought_today_qty': exec_qty,
                        'lines': {},
                    })
                executed_legs.append({
                    'action': 'BUY',
                    'symbol': lsym,
                    'name': lname,
                    'requested_quantity': lqty,
                    'executed_quantity': exec_qty,
                    'price': round(lpx, 4),
                    'cash_delta': round(-total_cost, 2),
                })
            elif la == 'SELL':
                existing = next((p for p in positions if str(p.get('symbol')) == lsym), None)
                if existing is None or int(existing.get('quantity') or 0) <= 0:
                    executed_legs.append({
                        'action': 'SELL',
                        'symbol': lsym,
                        'name': lname,
                        'requested_quantity': lqty,
                        'executed_quantity': 0,
                        'price': round(lpx, 4),
                        'note': '未持有该标的，未卖出',
                    })
                    continue
                old_qty = int(existing.get('quantity') or 0)
                sold_qty = min(old_qty, lqty)
                net_proceeds = round(sold_qty * lpx * (1.0 - fee_bps / 10000.0), 2)
                cash = round(cash + net_proceeds, 2)
                rem_qty = old_qty - sold_qty
                if rem_qty <= 0:
                    positions = [p for p in positions if str(p.get('symbol')) != lsym]
                else:
                    existing['quantity'] = rem_qty
                    existing['current_price'] = round(lpx, 4)
                executed_legs.append({
                    'action': 'SELL',
                    'symbol': lsym,
                    'name': lname,
                    'requested_quantity': lqty,
                    'executed_quantity': sold_qty,
                    'price': round(lpx, 4),
                    'cash_delta': round(net_proceeds, 2),
                })

        market_value = 0.0
        for p in positions:
            q = int(p.get('quantity') or 0)
            cp = float(p.get('cost_price') or 0.0)
            cur = float(p.get('current_price') or cp or 0.0)
            mv = round(q * cur, 2)
            p['market_value'] = mv
            p['profit'] = round(mv - q * cp, 2)
            p['return_pct'] = round(((cur / cp) - 1.0) * 100.0, 2) if cp > 0 else 0.0
            p['lines'] = {
                'cost': round(cp, 4),
                'stop_loss': round(cp * (1.0 - stop_r), 4),
                'trailing_stop': round(cur * (1.0 - stop_r * 0.6), 4),
                'take_profit': round(cp * (1.0 + stop_r * 2.2), 4),
            }
            market_value = round(market_value + mv, 2)

        equity = round(cash + market_value, 2)
        denom = max(equity, initial_cash, 1.0)
        for p in positions:
            p['weight_pct'] = round((p['market_value'] / denom) * 100.0, 1)
        profit = round(equity - initial_cash, 2)
        return_pct = round((profit / initial_cash) * 100.0, 2) if initial_cash > 0 else 0.0

        now_str = _now_cn_str()
        curve.append({'time': f'{now_str} 收到确认', 'value': equity})
        confirmed_log = list(state.get('confirmed_trades') or [])
        confirmed_log.append({
            'confirm_id': confirm_id,
            'action': act,
            'trade_date': confirmed_td,
            'confirmed_at': now_str,
            'legs': executed_legs,
        })
        state['cash'] = cash
        state['market_value'] = market_value
        state['equity'] = equity
        state['profit'] = profit
        state['return_pct'] = return_pct
        state['positions'] = positions
        state['curve'] = curve
        state['last_confirmed_trade_id'] = confirm_id
        state['confirmed_trades'] = confirmed_log[-50:]
        state['last_confirmed_trade_date'] = confirmed_td
        if state.get('last_dispatched_signal_sig'):
            state['last_confirmed_signal_sig'] = state['last_dispatched_signal_sig']
        if state.get('declined_trade_date') == confirmed_td:
            state.pop('declined_trade_date', None)

        state_json = json.dumps(state, ensure_ascii=False)
        if own:
            with db:
                db.execute(
                    'UPDATE user_watch_strategies SET state_json=?, updated_at=? WHERE strategy_id=?',
                    (state_json, now_str, sid),
                )
            try:
                from . import account_cloud_sync
                account_cloud_sync.trigger_account_sync_async(force=True)
            except Exception:
                pass
        else:
            db.execute(
                'UPDATE user_watch_strategies SET state_json=?, updated_at=? WHERE strategy_id=?',
                (state_json, now_str, sid),
            )

        after = {
            'cash': cash,
            'market_value': market_value,
            'equity': equity,
            'profit': profit,
            'return_pct': return_pct,
            'positions_count': len(positions),
            'positions': [
                {'symbol': p.get('symbol'), 'quantity': int(p.get('quantity') or 0), 'cost_price': float(p.get('cost_price') or 0.0)}
                for p in positions
            ],
        }
        return {
            'applied': True,
            'strategy_id': sid,
            'confirm_id': confirm_id,
            'action': act,
            'executed_legs': executed_legs,
            'before': before,
            'after': after,
        }
    finally:
        if own:
            db.close()


def record_declined_trade(
    strategy_id: str,
    *,
    confirm_id: str = '',
    trade_date: str = '',
    conn=None,
) -> dict:
    """Record a user rejection ('不接受调仓内容') for `trade_date` so same-day auto-watch remains
    silent while leaving `positions`, `cash`, `market_value`, and `equity` 100% unchanged.
    On the next trading day (`today_cn > declined_trade_date`), strategy evaluation resumes fresh.
    """
    sid = str(strategy_id or '').strip().removeprefix('watch-')
    if not sid:
        return {'recorded': False, 'reason': 'NO_STRATEGY_LINKED'}

    own = conn is None
    db = connect() if own else conn
    try:
        has_table = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_watch_strategies'"
        ).fetchone()
        if not has_table:
            return {'recorded': False, 'reason': 'STRATEGY_NOT_FOUND', 'strategy_id': sid}
        row = db.execute(
            'SELECT * FROM user_watch_strategies WHERE strategy_id=?',
            (sid,),
        ).fetchone()
        if not row:
            return {'recorded': False, 'reason': 'STRATEGY_NOT_FOUND', 'strategy_id': sid}

        item = dict(row)
        state = json.loads(item.get('state_json') or '{}')
        td = (
            str(trade_date or '').strip()[:10]
            or str(state.get('last_dispatched_trade_date') or '').strip()[:10]
            or _current_watch_now_cn().strftime('%Y-%m-%d')
        )
        state['declined_trade_date'] = td
        state['last_declined_confirm_id'] = str(confirm_id or '')
        state_json = json.dumps(state, ensure_ascii=False)
        now_str = _now_cn_str()
        if own:
            with db:
                db.execute(
                    'UPDATE user_watch_strategies SET state_json=?, updated_at=? WHERE strategy_id=?',
                    (state_json, now_str, sid),
                )
            try:
                from . import account_cloud_sync
                account_cloud_sync.trigger_account_sync_async(force=True)
            except Exception:
                pass
        else:
            db.execute(
                'UPDATE user_watch_strategies SET state_json=?, updated_at=? WHERE strategy_id=?',
                (state_json, now_str, sid),
            )
        return {
            'recorded': True,
            'strategy_id': sid,
            'confirm_id': str(confirm_id or ''),
            'declined_trade_date': td,
            'position_applied': False,
        }
    finally:
        if own:
            db.close()


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def _risk_rows(risk):
    labels = [('stop_loss', '止损', 'stop_loss_pct'), ('take_profit', '止盈', 'take_profit_pct'),
              ('trailing_stop', '移动止损', 'trailing_stop_pct'), ('max_drawdown', '最大回撤', 'max_drawdown_pct'),
              ('max_position', '单标的仓位上限', 'max_position_pct'), ('max_exposure', '总仓位上限', 'max_exposure_pct'),
              ('max_daily_loss', '单日亏损上限', 'max_daily_loss_pct')]
    rows = [{'key': key, 'label': label, 'value': risk.get(key, risk.get(alias)), 'unit': '%'}
            for key, label, alias in labels if _number(risk.get(key, risk.get(alias))) is not None]
    for item in rows:
        item['value'] *= 100
    if _number(risk.get('cooldown_days')) is not None:
        rows.append({'key': 'cooldown_days', 'label': '退出后冷静期', 'value': risk['cooldown_days'], 'unit': '个交易日'})
    return rows


def _holdings(positions, names, risk):
    result = []
    for symbol, item in positions.items():
        quantity = _number(item.get('quantity', item.get('entry_quantity')))
        cost = _number(item.get('cost', item.get('entry_price')))
        if quantity is None or quantity <= 0:
            continue
        peak = _number(item.get('peak', item.get('peak_price')))
        stop, trailing, profit = (risk.get(key, risk.get(alias)) for key, alias in
                                 [('stop_loss', 'stop_loss_pct'), ('trailing_stop', 'trailing_stop_pct'),
                                  ('take_profit', 'take_profit_pct')])
        lines = {'cost': cost, 'stop_loss': cost * (1 - stop) if cost and _number(stop) is not None else None,
                 'trailing_stop': peak * (1 - trailing) if peak and _number(trailing) is not None else None,
                 'take_profit': cost * (1 + profit) if cost and _number(profit) is not None else None}
        result.append({'symbol': symbol, 'name': names.get(symbol, symbol), 'quantity': quantity,
                       'cost_price': cost, 'lines': lines})
    return result


def _mark_watch_account_to_live_market(acct_obj: dict, raw_state: dict, conn, tables: set[str]) -> None:
    """Project live market prices from `quote_snapshots` / `market_daily_bars` onto confirmed watch positions
    without mutating share quantities, cash, or Day-1 zero-holding baseline.
    """
    positions = acct_obj.get('positions') or []
    if not positions:
        return
    started_date = _parse_cn_date_iso(acct_obj.get('started_at') or acct_obj.get('as_of'))
    is_untraded_initial = bool(raw_state.get('user_initial_positions')) and not bool(raw_state.get('confirmed_trades'))
    stop_r = max(0.005, float(acct_obj.get('stop_loss_pct') or 10.0) / 100.0)
    initial_cash = float(acct_obj.get('initial_cash') or 100000.0)
    cash = float(acct_obj.get('cash') or 0.0)

    disabled_ids: set[int] = set()
    if 'data_sources' in tables:
        for s_id, s_code, s_en in conn.execute('SELECT id, code, enabled FROM data_sources'):
            sc = str(s_code or '')
            if not s_en or sc.startswith('tdx') or sc == 'local_cache':
                disabled_ids.add(int(s_id))

    new_positions = []
    mv_total = 0.0
    latest_dt = ''
    any_marked = False
    for p in positions:
        p_copy = dict(p)
        qty = float(p_copy.get('quantity') or 0.0)
        cp = float(p_copy.get('cost_price') or 0.0)
        cur = float(p_copy.get('current_price') or cp or 0.0)
        sym = str(p_copy.get('symbol') or '').strip()
        best_px = None
        best_dt = ''

        if sym and 'market_daily_bars' in tables:
            b_rows = conn.execute(
                "SELECT trade_date, close, source_id FROM market_daily_bars WHERE asset_symbol=? AND adjust_mode='none' ORDER BY trade_date DESC LIMIT 5",
                (sym,),
            ).fetchall()
            for b_dt, b_cl, b_sid in b_rows:
                if int(b_sid or 0) not in disabled_ids and b_cl and float(b_cl) > 0:
                    best_dt = str(b_dt)[:10]
                    best_px = float(b_cl)
                    break

        if sym and 'quote_snapshots' in tables:
            q_row = conn.execute(
                'SELECT price, observed_at FROM quote_snapshots WHERE asset_symbol=? ORDER BY observed_at DESC, rowid DESC LIMIT 1',
                (sym,),
            ).fetchone()
            if q_row and q_row[0] and float(q_row[0]) > 0:
                q_dt = str(q_row[1] or '')[:10]
                if not best_dt or q_dt >= best_dt:
                    best_dt = q_dt or best_dt
                    best_px = float(q_row[0])

        allow_mark = False
        if best_px and best_px > 0 and best_dt:
            if is_untraded_initial:
                allow_mark = best_dt > started_date
            else:
                allow_mark = best_dt >= started_date

        if allow_mark:
            cur = round(best_px, 4)
            any_marked = True
            if best_dt > latest_dt:
                latest_dt = best_dt

        mv = round(qty * cur, 2)
        cost_val = round(qty * cp, 2)
        p_profit = round(mv - cost_val, 2)
        p_ret = round(((cur / cp) - 1.0) * 100.0, 2) if cp > 0 else 0.0
        old_lines = dict(p_copy.get('lines') or {})
        peak_px = max(cp, cur)
        p_copy.update({
            'current_price': cur,
            'market_value': mv,
            'profit': p_profit,
            'return_pct': p_ret,
            'lines': {
                'cost': round(cp, 4),
                'stop_loss': round(float(old_lines.get('stop_loss') or (cp * (1.0 - stop_r))), 4),
                'trailing_stop': round(max(float(old_lines.get('trailing_stop') or 0.0), peak_px * (1.0 - stop_r * 0.6)), 4),
                'take_profit': round(float(old_lines.get('take_profit') or (cp * (1.0 + stop_r * 2.2))), 4),
            },
        })
        mv_total = round(mv_total + mv, 2)
        new_positions.append(p_copy)

    if not any_marked:
        return

    live_eq = round(cash + mv_total, 2)
    denom = max(live_eq, initial_cash, 1.0)
    for p_copy in new_positions:
        p_copy['weight_pct'] = round((float(p_copy['market_value']) / denom) * 100.0, 1)
    live_profit = round(live_eq - initial_cash, 2)
    live_ret = round((live_profit / initial_cash) * 100.0, 2) if initial_cash > 0 else 0.0

    curve = [dict(c) for c in (acct_obj.get('curve') or [])]
    if latest_dt:
        if curve and str(curve[-1].get('time') or '')[:10] == latest_dt and '实时估值' in str(curve[-1].get('time') or ''):
            curve[-1] = {'time': f'{latest_dt} 实时估值', 'value': live_eq}
        elif not curve or abs(float(curve[-1].get('value') or 0.0) - live_eq) >= 0.01 or str(curve[-1].get('time') or '')[:10] < latest_dt:
            curve.append({'time': f'{latest_dt} 实时估值', 'value': live_eq})

    acct_obj.update({
        'positions': new_positions,
        'market_value': mv_total,
        'equity': live_eq,
        'profit': live_profit,
        'return_pct': live_ret,
        'curve': curve,
    })


def _live_mark_to_market(conn, tables, cash, positions, curve, initial, use_live):
    equity = _number(curve[-1].get('value')) if curve else (_number(cash) if _number(cash) is not None else initial)
    if not use_live or 'quote_snapshots' not in tables or not positions or _number(cash) is None:
        return equity, curve
    total_pos = 0.0
    latest_obs = None
    for sym, pos in positions.items():
        qty = _number(pos.get('quantity') if isinstance(pos, dict) else None)
        if not qty or qty <= 0:
            continue
        q = conn.execute(
            "SELECT price, observed_at FROM quote_snapshots WHERE asset_symbol=? ORDER BY observed_at DESC, rowid DESC LIMIT 1",
            (sym,),
        ).fetchone()
        price = _number(q['price']) if q else None
        if price is None or price <= 0:
            return equity, curve
        total_pos += qty * price
        if q and q['observed_at']:
            latest_obs = max(latest_obs or '', str(q['observed_at'])[:10])
    live_eq = round(float(cash) + total_pos, 2)
    if abs(live_eq - float(initial or 0)) < 1e-6 and equity is not None and abs(equity - float(initial or 0)) > 1e-6:
        return equity, curve
    updated_curve = list(curve)
    if updated_curve and latest_obs and str(updated_curve[-1].get('time', ''))[:10] == latest_obs:
        updated_curve[-1] = {**updated_curve[-1], 'value': live_eq}
    elif latest_obs:
        updated_curve.append({'time': latest_obs, 'value': live_eq})
    return live_eq, updated_curve


def payload(connection_factory=None, *, now_dt: datetime | None = None):
    use_live = connection_factory is None or connection_factory is connect
    if connection_factory is None:
        connection_factory = connect
    if use_live:
        ensure_watch_tables()
    with closing(connection_factory()) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if use_live and 'user_watch_strategies' in tables:
            _migrate_legacy_official_watch_rows(conn)
        names = {row['symbol']: row['name'] for row in conn.execute('SELECT symbol,name FROM assets')} if 'assets' in tables else {}
        watch_accounts = []
        history_logs = []
        if 'user_watch_strategies' in tables:
            live_ch_label = _default_notify_channels() if use_live else ''
            pending_by_sid: dict[str, list[dict]] = {}
            if 'trade_confirm_queue' in tables:
                expired_set = set(expire_stale_trade_confirmations(conn, now_dt=now_dt))
                tc_cols = {r[1] for r in conn.execute('PRAGMA table_info(trade_confirm_queue)')}
                sc_sel = 'send_count' if 'send_count' in tc_cols else '1 AS send_count'
                ls_sel = 'last_sent_at' if 'last_sent_at' in tc_cols else 'created_at AS last_sent_at'
                td_sel = 'trade_date' if 'trade_date' in tc_cols else 'NULL AS trade_date'
                for prow in conn.execute(
                    f"SELECT confirm_id, strategy_id, action, symbol, name, price, quantity, rebalance_legs_json, reason, channels_dispatched_json, created_at, expires_at, {sc_sel}, {ls_sel}, {td_sel} FROM trade_confirm_queue WHERE status='AWAITING_CONFIRM' ORDER BY created_at DESC"
                ):
                    if str(prow['confirm_id'] or '') in expired_set:
                        continue
                    psid = str(prow['strategy_id'] or '').strip()
                    if not psid:
                        continue
                    try:
                        p_legs = json.loads(prow['rebalance_legs_json']) if prow['rebalance_legs_json'] else None
                    except Exception:
                        p_legs = None
                    if not p_legs and prow['symbol']:
                        p_legs = [{
                            'action': prow['action'],
                            'symbol': prow['symbol'],
                            'name': prow['name'] or prow['symbol'],
                            'price': prow['price'],
                            'quantity': prow['quantity'],
                        }]
                    try:
                        p_ch = json.loads(prow['channels_dispatched_json'] or '[]')
                    except Exception:
                        p_ch = []
                    pending_by_sid.setdefault(psid, []).append({
                        'confirm_id': prow['confirm_id'],
                        'action': prow['action'],
                        'legs': p_legs or [],
                        'reason': prow['reason'] or '',
                        'channels_dispatched': p_ch,
                        'created_at': prow['created_at'] or '',
                        'expires_at': prow['expires_at'] or '',
                        'last_sent_at': prow['last_sent_at'] or prow['created_at'] or '',
                        'send_count': int(prow['send_count'] or 1),
                        'trade_date': prow['trade_date'] or '',
                    })
            repaired_rows = []
            for row in conn.execute("SELECT * FROM user_watch_strategies ORDER BY started_at DESC, strategy_id"):
                rd = dict(row)
                try:
                    st = json.loads(rd.get('state_json') or '{}')
                except Exception:
                    st = {}
                init_c = float(rd.get('initial_cash') or 100000.0)
                stop_c = float(rd.get('stop_loss_pct') or 10.0)
                fixed, did_repair = _sanitize_or_repair_watch_state(
                    init_c,
                    stop_c,
                    st,
                    started_at=str(rd.get('started_at') or ''),
                )
                if did_repair:
                    fixed_json = json.dumps(fixed, ensure_ascii=False)
                    rd['state_json'] = fixed_json
                    repaired_rows.append((fixed_json, _now_cn_str(), str(rd['strategy_id'])))
                if use_live and live_ch_label:
                    rd['notify_channels'] = live_ch_label
                acct_obj = _row_to_watch_account(rd)
                if use_live:
                    _mark_watch_account_to_live_market(acct_obj, fixed, conn, tables)
                acct_obj['pending_confirmations'] = pending_by_sid.get(str(rd['strategy_id']), [])
                watch_accounts.append(acct_obj)
            if use_live and watch_accounts:
                try:
                    from . import on_demand_remote
                    on_demand_remote.refresh_live_quotes_async(ttl_seconds=6.0)
                except Exception:
                    pass
            if repaired_rows:
                with conn:
                    conn.executemany(
                        'UPDATE user_watch_strategies SET state_json=?, updated_at=? WHERE strategy_id=?',
                        repaired_rows,
                    )
        if 'user_strategy_history_logs' in tables:
            for row in conn.execute("SELECT * FROM user_strategy_history_logs ORDER BY log_id DESC LIMIT 100"):
                item = dict(row)
                item['liquidated_positions'] = json.loads(item.get('liquidated_positions_json') or '[]')
                history_logs.append(item)

        if use_live:
            return {
                'accounts': watch_accounts,
                'watch_strategies': watch_accounts,
                'history_logs': history_logs,
                'user_return_summary': _compute_user_return_summary(watch_accounts, history_logs),
            }

        accounts = list(watch_accounts)
        if 'etf_lab_paper_accounts' in tables:
            style_names = {'defensive': '稳健 · 低波动与趋势确认', 'balanced': '均衡 · 多周期动量轮动',
                           'aggressive': '进取 · 动量轮动'}
            for row in conn.execute("SELECT * FROM etf_lab_paper_accounts WHERE status='ACTIVE' ORDER BY id"):
                item = dict(row)
                state, risk = json.loads(item['state_json']), json.loads(item['risk_json'])
                curve = [dict(r) for r in conn.execute('SELECT trade_date AS time,equity AS value FROM etf_lab_paper_equity WHERE account_id=? ORDER BY trade_date', (item['id'],))]
                initial = _number(item['initial_cash'])
                cash_val = _number(state.get('cash'))
                equity, curve = _live_mark_to_market(conn, tables, cash_val, state.get('positions', {}), curve, initial, use_live)
                accounts.append({'id': 'etf-' + str(item['id']), 'name': style_names.get(item['model_key'], item['model_key']),
                                 'kind': 'PAPER', 'status': 'ACTIVE', 'as_of': item['as_of'], 'initial_cash': initial,
                                 'equity': equity, 'cash': cash_val, 'curve': curve,
                                 'profit': equity - initial if equity is not None and initial is not None else None,
                                 'return_pct': (equity / initial - 1) * 100 if equity is not None and initial else None,
                                 'positions': _holdings(state.get('positions', {}), names, risk), 'risk': _risk_rows(risk),
                                 'price_basis': state.get('execution_adjust_mode', 'unknown'), 'error': None,
                                 'management_view': 'etflab'})
        if 'workflow_paper_accounts' in tables:
            for row in conn.execute("SELECT * FROM workflow_paper_accounts WHERE status='ACTIVE' ORDER BY created_at,id"):
                item = dict(row)
                config, result = json.loads(item['config_json']), json.loads(item['result_json'])
                curve = result.get('equity_curve', [])
                initial = _number(config.get('initial_cash'))
                cash = _number(result.get('ending_cash'))
                if cash is None:
                    cash = _number(result.get('account_curve', [{}])[-1].get('cash')) if result.get('account_curve') else initial if not result else None
                held = result.get('held_at_end', {})
                equity = _number(curve[-1].get('value')) if curve else initial if not result else None
                if use_live and held and cash is not None:
                    equity, curve = _live_mark_to_market(conn, tables, cash, held, curve, initial, use_live)
                accounts.append({'id': 'workflow-' + item['id'], 'name': item['name'], 'kind': 'PAPER', 'status': 'ACTIVE',
                                 'as_of': item.get('through_date') or item['created_at'], 'initial_cash': initial,
                                 'equity': equity, 'cash': cash, 'curve': curve,
                                 'profit': equity - initial if equity is not None and initial is not None else None,
                                 'return_pct': (equity / initial - 1) * 100 if equity is not None and initial else None,
                                 'positions': _holdings(held, names, config.get('risk', {})),
                                 'risk': _risk_rows(config.get('risk', {})), 'price_basis': config.get('execution_mode', 'unknown'),
                                 'error': item.get('error'), 'management_view': 'strategy'})
    return {
        'accounts': accounts,
        'watch_strategies': watch_accounts,
        'history_logs': history_logs,
        'user_return_summary': _compute_user_return_summary(watch_accounts, history_logs),
    }


_FUND_PEER_FALLBACKS = {
    '512480': ['588200', '688981', '510300'],
    '515080': ['512800', '510300'],
    '600900': ['512800', '510300'],
}


def _load_symbol_daily_bars(conn, symbol: str, mode: str = 'none'):
    """Fetch daily OHLCV bars for a symbol, trying canonical suffixes and peer proxies if missing."""
    raw = str(symbol or '').strip()
    candidates = [raw]
    if raw.isdigit() and len(raw) == 6:
        candidates.append(f"{raw}.SH" if raw.startswith(('5', '6')) else f"{raw}.SZ")
    elif '.' in raw:
        candidates.append(raw.split('.', 1)[0])
    candidates.extend(_FUND_PEER_FALLBACKS.get(raw.split('.', 1)[0], []))

    modes = [mode, 'none' if mode != 'none' else 'qfq']
    for cand in candidates:
        for m in modes:
            rows = [dict(r) for r in conn.execute('''SELECT b.trade_date,b.open,b.high,b.low,b.close,b.volume,b.amount
                FROM market_daily_bars b WHERE b.asset_symbol=? AND b.adjust_mode=? AND b.source_id=(
                SELECT m.source_id FROM market_daily_bars m JOIN data_sources s ON s.id=m.source_id
                WHERE m.asset_symbol=? AND m.adjust_mode=? AND s.enabled=1 AND s.code NOT LIKE 'tdx%'
                GROUP BY m.source_id ORDER BY MAX(m.trade_date) DESC,COUNT(*) DESC,m.source_id LIMIT 1)
                ORDER BY b.trade_date''', (cand, m, cand, m))]
            if len(rows) >= 5:
                return rows
            # Also try without enabled filter if local cache exists
            rows = [dict(r) for r in conn.execute('''SELECT b.trade_date,b.open,b.high,b.low,b.close,b.volume,b.amount
                FROM market_daily_bars b WHERE b.asset_symbol=? AND b.adjust_mode=?
                ORDER BY b.trade_date''', (cand, m))]
            if len(rows) >= 5:
                return rows
    from . import on_demand_remote
    if on_demand_remote.is_live_remote_enabled(need_market=True):
        for cand in candidates[:2]:
            rem = on_demand_remote.fetch_symbol_daily_bars(cand)
            for m in modes:
                matched = [
                    {
                        'trade_date': str(b['trade_date']),
                        'open': b['open'],
                        'high': b['high'],
                        'low': b['low'],
                        'close': b['close'],
                        'volume': b['volume'],
                        'amount': b['amount'],
                    }
                    for b in rem if b.get('adjust_mode') == m and b.get('trade_date')
                ]
                if len(matched) >= 5:
                    return matched
    return []


def _strategy_fund_chart_payload(account, period='1d', connection_factory=connect):
    """Build an OHLC K-line for the strategy's exclusive fund total value (all holdings + cash)."""
    from .analytics import market_risk
    from .charting import SUPPORTED_PERIODS, add_ma5, add_technical_indicators, aggregate_calendar

    cal_periods = ('1d', '1w', '1mo', '1q', '1y')
    use_period = period if period in cal_periods else '1d'
    initial_cash = float(account.get('initial_cash') or 100000.0)
    cash = float(account.get('cash') or 0.0)
    equity = float(account.get('equity') or initial_cash)
    stop_loss_pct = float(account.get('stop_loss_pct') or 10.0)
    positions = account.get('positions') or []
    started_date = _parse_cn_date_iso(account.get('started_at') or account.get('as_of'))
    today_iso = datetime.now(CN_TZ).strftime('%Y-%m-%d')

    with closing(connection_factory()) as conn:
        constituents = []
        date_union = set()
        for p in positions:
            qty = float(p.get('quantity') or 0.0)
            if qty <= 0:
                continue
            cur_px = float(p.get('current_price') or p.get('cost_price') or 0.0)
            if cur_px <= 0:
                continue
            raw_bars = _load_symbol_daily_bars(conn, str(p.get('symbol') or ''), mode='none')
            by_date = {}
            if raw_bars:
                last_close = float(raw_bars[-1].get('close') or 0.0)
                scale = (cur_px / last_close) if last_close > 0 else 1.0
                for b in raw_bars[-260:]:
                    dt = str(b.get('trade_date') or '')[:10]
                    if not dt or dt < started_date:
                        continue
                    o = float(b.get('open') or b.get('close') or 0.0) * scale
                    h = float(b.get('high') or max(o, float(b.get('close') or 0.0) * scale)) * scale
                    l = float(b.get('low') or min(o, float(b.get('close') or 0.0) * scale)) * scale
                    c = float(b.get('close') or 0.0) * scale
                    if c <= 0:
                        continue
                    by_date[dt] = {
                        'open': o,
                        'high': max(o, h, c),
                        'low': min(o, l, c),
                        'close': c,
                        'volume': float(b.get('volume') or 0.0),
                        'amount': float(b.get('amount') or 0.0),
                    }
                    date_union.add(dt)
            constituents.append({
                'qty': qty,
                'cur_px': cur_px,
                'by_date': by_date,
                'first_close': next(iter(by_date.values()))['close'] if by_date else cur_px,
            })

        if not date_union:
            ref_bars = _load_symbol_daily_bars(conn, '000001.SH', mode='none')[-60:]
            dates = [
                str(b.get('trade_date') or '')[:10]
                for b in ref_bars
                if b.get('trade_date') and str(b.get('trade_date') or '')[:10] >= started_date
            ]
            if not dates:
                dates = [started_date]
                if today_iso > started_date:
                    dates.append(today_iso)
        else:
            dates = sorted(date_union)[-260:]

    daily_fund = []
    last_known = [c['first_close'] for c in constituents]
    for idx, dt in enumerate(dates):
        sum_o = cash
        sum_h = cash
        sum_l = cash
        sum_c = cash
        sum_vol = 0.0
        sum_amt = 0.0
        for ci, c in enumerate(constituents):
            qty = c['qty']
            bar = c['by_date'].get(dt)
            if bar:
                o, h, l, cl = bar['open'], bar['high'], bar['low'], bar['close']
                last_known[ci] = cl
                sum_vol += bar['volume']
                sum_amt += bar['amount']
            else:
                px = last_known[ci]
                o = h = l = cl = px
            sum_o += qty * o
            sum_h += qty * h
            sum_l += qty * l
            sum_c += qty * cl
        is_last = idx == len(dates) - 1
        if is_last and equity > 0:
            # Anchor latest bar close exactly to the live strategy total value (holdings + cash)
            sum_c = equity
        hi = max(sum_o, sum_c, sum_h)
        lo = min(sum_o, sum_c, sum_l)
        daily_fund.append({
            'trade_date': dt,
            'open': round(sum_o, 2),
            'high': round(hi, 2),
            'low': round(lo, 2),
            'close': round(sum_c, 2),
            'volume': round(sum_vol, 2) if sum_vol > 0 else None,
            'amount': round(sum_amt, 2) if sum_amt > 0 else None,
        })

    series = add_ma5(aggregate_calendar(daily_fund, use_period))
    add_technical_indicators(series, str(account['id']))

    peak_val = max([float(r.get('high') or r.get('close') or equity) for r in series[-60:]] + [equity, initial_cash])
    stop_r = max(0.005, stop_loss_pct / 100.0)
    lines = {
        'cost': round(initial_cash, 2),
        'stop_loss': round(initial_cash * (1.0 - stop_r), 2),
        'trailing_stop': round(peak_val * (1.0 - stop_r * 0.6), 2),
        'take_profit': round(initial_cash * (1.0 + stop_r * 2.2), 2),
    }
    daily_chg = series[-1].get('change_pct') if series else 0.0
    total_ret = round(((equity / initial_cash) - 1.0) * 100.0, 2) if initial_cash > 0 else 0.0

    return {
        'period': use_period,
        'period_label': SUPPORTED_PERIODS[use_period],
        'chart_type': 'candlestick',
        'series': series,
        'coverage': {
            'first_bar': daily_fund[0]['trade_date'] if daily_fund else None,
            'last_bar': daily_fund[-1]['trade_date'] if daily_fund else None,
        },
        'asset': {
            'symbol': account['id'],
            'name': f"{account.get('name') or account.get('title')}（总市值）",
            'asset_type': 'STRATEGY_PORTFOLIO',
            'currency': 'CNY',
        },
        'quote': {
            'price': round(equity, 2),
            'change_pct': total_ret,
            'daily_change_pct': daily_chg,
        },
        'lines': lines,
        'fund_breakdown': {
            'initial_cash': round(initial_cash, 2),
            'cash': round(cash, 2),
            'market_value': round(float(account.get('market_value') or max(0.0, equity - cash)), 2),
            'equity': round(equity, 2),
            'profit': round(equity - initial_cash, 2),
            'return_pct': total_ret,
            'positions_count': len(positions),
        },
        'risk': market_risk([r['close'] for r in series]) if len(series) >= 3 else {},
        'periods': [{'key': key, 'label': SUPPORTED_PERIODS[key]} for key in cal_periods],
        'line_note': f"策略总市值 K 线（{len(positions)} 只持仓标的市值 + 可用现金 ¥{cash:,.2f}）",
    }


def chart_payload(identifier, symbol='', period='1d', connection_factory=connect):
    from .analytics import market_risk
    from .charting import (SUPPORTED_PERIODS, add_ma5, add_technical_indicators,
                          aggregate_calendar, build_chart_series)
    if period not in SUPPORTED_PERIODS:
        raise ValueError('不支持的图表周期')
    account = next((a for a in payload(connection_factory)['accounts'] if a['id'] == identifier), None)
    if account is None:
        raise ValueError('运行中的策略不存在')
    sym_str = str(symbol or '').strip()
    if not sym_str or sym_str == '__FUND__':
        return _strategy_fund_chart_payload(account, period=period, connection_factory=connection_factory)
    position = next((p for p in account['positions'] if p['symbol'] == sym_str), None)
    if position is None:
        raise ValueError('该标的不在此策略的模拟持仓中')
    basis = account['price_basis']
    mode = 'qfq' if basis in ('qfq', 'qfq_approx') else 'none'
    calendar_period = period in ('1d', '1w', '1mo', '1q', '1y')
    with closing(connection_factory()) as conn:
        asset = conn.execute('SELECT * FROM assets WHERE symbol=?', (symbol,)).fetchone()
        if asset is None:
            raise ValueError('标的资料不存在')
        asset = dict(asset)
        if calendar_period:
            if asset['asset_type'] == 'FUND':
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                daily = [dict(r) for r in conn.execute('SELECT nav_date trade_date,unit_nav open,unit_nav high,unit_nav low,unit_nav close,NULL volume,NULL amount FROM fund_nav_observations WHERE symbol=? ORDER BY nav_date', (symbol.removeprefix('FUND.'),))] if 'fund_nav_observations' in tables else []
            else:
                daily = [dict(r) for r in conn.execute('''SELECT b.trade_date,b.open,b.high,b.low,b.close,b.volume,b.amount
                    FROM market_daily_bars b WHERE b.asset_symbol=? AND b.adjust_mode=? AND b.source_id=(
                    SELECT m.source_id FROM market_daily_bars m JOIN data_sources s ON s.id=m.source_id
                    WHERE m.asset_symbol=? AND m.adjust_mode=? AND s.enabled=1 AND s.code NOT LIKE 'tdx%'
                    GROUP BY m.source_id ORDER BY MAX(m.trade_date) DESC,COUNT(*) DESC,m.source_id LIMIT 1)
                    ORDER BY b.trade_date''', (symbol, mode, symbol, mode))]
                if len(daily) < 20:
                    from . import on_demand_remote
                    if on_demand_remote.is_live_remote_enabled(need_market=True):
                        rem = on_demand_remote.fetch_symbol_daily_bars(symbol)
                        matched = [
                            {
                                'trade_date': str(b['trade_date']),
                                'open': b['open'],
                                'high': b['high'],
                                'low': b['low'],
                                'close': b['close'],
                                'volume': b['volume'],
                                'amount': b['amount'],
                            }
                            for b in rem if b.get('adjust_mode') == mode and b.get('trade_date')
                        ]
                        if not matched and rem:
                            matched = [
                                {
                                    'trade_date': str(b['trade_date']),
                                    'open': b['open'],
                                    'high': b['high'],
                                    'low': b['low'],
                                    'close': b['close'],
                                    'volume': b['volume'],
                                    'amount': b['amount'],
                                }
                                for b in rem if b.get('adjust_mode') == 'none' and b.get('trade_date')
                            ]
                        if len(matched) > len(daily):
                            daily = matched
            series = add_ma5(aggregate_calendar(daily, period))
            add_technical_indicators(series, symbol)
            chart = {'period': period, 'period_label': SUPPORTED_PERIODS[period], 'chart_type': 'candlestick',
                     'series': series, 'coverage': {'first_bar': daily[0]['trade_date'] if daily else None,
                                                   'last_bar': daily[-1]['trade_date'] if daily else None}}
        else:
            if asset['asset_type'] == 'FUND':
                raise ValueError('场外基金按净值日显示，请使用日K或更长周期')
            chart = build_chart_series(conn, symbol, period)
    # A frozen QFQ account's absolute costs cannot be overlaid on a subsequently
    # rebased chart or an unadjusted minute series.
    lines = dict(position['lines']) if mode == 'none' else None
    if lines:
        stops = [lines[key] for key in ('stop_loss', 'trailing_stop') if _number(lines.get(key)) is not None]
        lines['stop_loss'] = max(stops) if stops else None
    rows = chart['series']
    return {**chart, 'asset': asset, 'quote': None, 'lines': lines,
            'risk': market_risk([r['close'] for r in rows]) if calendar_period and len(rows) >= 3 else {},
            'periods': [{'key': key, 'label': label} for key, label in SUPPORTED_PERIODS.items()
                        if asset['asset_type'] != 'FUND' or key in ('1d', '1w', '1mo', '1q', '1y')],
            'line_note': (f"模拟持仓 · 记账至 {account['as_of']}" if mode == 'none' else
                          '前复权模拟成本见持仓风控；此图显示行情，不叠加不同复权时点的成本线。')}
