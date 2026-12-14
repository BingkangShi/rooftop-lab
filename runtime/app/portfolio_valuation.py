"""Value saved holdings using archived market prices.

Price evidence is matched in SQLite and its archived file is stat-checked, never
re-read wholesale on a dashboard GET. Daily observations mean Shanghai close;
they are not promoted to the later time at which a cached file was downloaded.
"""
from datetime import date, datetime, time, timedelta, timezone
import math
from pathlib import Path
import re

from .analytics import calculate_risk_lines, evaluate_discipline
from .db import DATA_LAKE

SHANGHAI = timezone(timedelta(hours=8))
METADATA = {'verification_status', 'valuation_status', 'price_source', 'price_observed_at'}


def positive(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def clock_key(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('price observation time missing')
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        stamp = datetime.combine(date.fromisoformat(value), time(15), SHANGHAI)
        precision = 0
    else:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=SHANGHAI)
        precision = 1
    return stamp.astimezone(timezone.utc), precision


def quote_order_sql(quote='q', source='ds'):
    """Internal aliases only; naive provider timestamps mean Shanghai, as above."""
    if not all(re.fullmatch(r'[a-z][a-z0-9]*', alias) for alias in (quote, source)):
        raise ValueError('invalid SQL alias')
    field = quote + '.observed_at'
    return (f"julianday(CASE WHEN substr({field},-6,1) IN ('+','-') OR substr({field},-1)='Z' "
            f"THEN {field} ELSE {field}||'+08:00' END) DESC,{source}.priority,{source}.code")


def _columns(conn, table):
    return {row[1] for row in conn.execute('PRAGMA table_info(' + table + ')')}


def _raw_exists(value):
    if not isinstance(value, str) or not value:
        return False
    if value.startswith('data_backend:'):
        return True
    try:
        path = Path(value).resolve()
        return path.is_relative_to((DATA_LAKE / 'raw').resolve()) and path.is_file() and path.stat().st_size > 0
    except (OSError, ValueError):
        return False


def _evidence(conn, symbol, source, observed_at, price):
    """Return a matching existing real record, not merely a positive cache field."""
    if not positive(price) or not source or source == 'local_cache' or 'demo' in str(source).lower():
        return None
    try:
        expected = clock_key(observed_at)
    except (ValueError, TypeError, OverflowError):
        return None
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    queries = []
    if 'quote_snapshots' in tables:
        queries.append(('QUOTE', """SELECT q.price,q.observed_at,q.raw_path FROM quote_snapshots q
            JOIN data_sources s ON s.id=q.source_id WHERE q.asset_symbol=? AND s.code=?
            AND (q.observed_at=? OR julianday(q.observed_at)=julianday(?)) LIMIT 8"""))
    if 'prices' in tables:
        queries.append(('DAILY', """SELECT p.close AS price,p.trade_date AS observed_at,p.raw_path FROM prices p
            JOIN assets a ON a.id=p.asset_id JOIN data_sources s ON s.id=p.source_id
            WHERE a.symbol=? AND s.code=? AND p.is_demo=0 AND (p.trade_date=? OR p.trade_date=?) LIMIT 8"""))
    if 'market_daily_bars' in tables:
        queries.append(('DAILY', """SELECT b.close AS price,b.trade_date AS observed_at,b.raw_path FROM market_daily_bars b
            JOIN data_sources s ON s.id=b.source_id WHERE b.asset_symbol=? AND s.code=? AND b.adjust_mode='none'
            AND (b.trade_date=? OR b.trade_date=?) LIMIT 8"""))
    for kind, sql in queries:
        for row in conn.execute(sql, (symbol, source, observed_at, observed_at)):
            item = dict(row)
            try:
                same_time = clock_key(item['observed_at']) == expected
            except (ValueError, TypeError, OverflowError):
                continue
            if (same_time and positive(item['price']) and math.isclose(item['price'], price, rel_tol=1e-10, abs_tol=1e-10)
                    and _raw_exists(item['raw_path'])):
                return {'kind': kind, 'source': source, 'observed_at': observed_at, 'raw_path': item['raw_path']}
    return None


def position_payload(conn, row):
    from .market_sessions import quote_state
    item = dict(row)
    for field, default in [('verification_status', 'UNVERIFIED'), ('valuation_status', 'UNAVAILABLE'),
                           ('source_type', 'LEGACY_LOCAL'), ('price_source', None), ('price_observed_at', None)]:
        item.setdefault(field, default)
    reason, evidence = None, None
    # Saved quantity and cost stay authoritative until an explicit position edit.
    # Legacy import metadata does not expire a holding or block its valuation.
    if item['valuation_status'] != 'AVAILABLE':
        reason = 'PRICE_UNAVAILABLE'
    elif not all(positive(item.get(k)) for k in ('quantity', 'cost_price', 'current_price', 'highest_since_entry')):
        reason = 'INVALID_VALUATION_INPUT'
    else:
        evidence = _evidence(conn, item['symbol'], item['price_source'], item['price_observed_at'], item['current_price'])
        if not evidence:
            reason = 'PRICE_EVIDENCE_UNAVAILABLE'
    item.update(has_reliable_price=reason is None, valuation_reason=reason, price_evidence=evidence,
                market_value=None, pnl_pct=None, lines=None, discipline=None)
    item['session'] = quote_state(item['symbol'], item.get('price_observed_at'), item['asset_type'])
    if reason is None:
        item['market_value'] = round(item['quantity'] * item['current_price'], 2)
        item['pnl_pct'] = (item['current_price'] / item['cost_price'] - 1) * 100
        item['lines'] = calculate_risk_lines(item['cost_price'], item['current_price'], item['highest_since_entry'], item['market'], item['asset_type'])
        item['discipline'] = evaluate_discipline(item['current_price'], item['lines'])
    return item


def _positions(conn, symbol=None):
    sql = """SELECT p.*,a.symbol,a.name,a.market,a.asset_type,a.currency FROM positions p
             JOIN assets a ON a.id=p.asset_id"""
    rows = conn.execute(sql + (' WHERE a.symbol=?' if symbol else '') + ' ORDER BY p.id', (symbol,) if symbol else ())
    return [position_payload(conn, row) for row in rows]


def load_position(conn, symbol):
    rows = _positions(conn, symbol)
    return rows[0] if rows else None


def risk_payload(conn, symbol):
    position = load_position(conn, symbol)
    if not position:
        return {'symbol': symbol, 'status': 'NOT_HELD', 'lines': None, 'discipline': None,
                'reason': '该标的不在已记录持仓中，不按客户端价格生成持仓纪律。'}
    return {'symbol': symbol, 'status': 'AVAILABLE' if position['has_reliable_price'] else 'UNKNOWN',
            'lines': position['lines'], 'discipline': position['discipline'],
            'reason': position['valuation_reason'], 'price_source': position['price_source'],
            'price_observed_at': position['price_observed_at'], 'verification_status': position['verification_status']}


def portfolio_payload(conn):
    positions = _positions(conn)
    known = sum(p['has_reliable_price'] for p in positions)
    complete = bool(positions) and known == len(positions)
    metadata_row = conn.execute('SELECT * FROM portfolios ORDER BY id LIMIT 1').fetchone()
    metadata = dict(metadata_row) if metadata_row else {'name': '当前持仓', 'source_type': 'UNSET'}
    times = [p['price_observed_at'] for p in positions if p['has_reliable_price']]
    return {**metadata, 'positions': positions, 'has_positions': bool(positions),
            'market_value': round(sum(p['market_value'] for p in positions), 2) if complete else None,
            'unrealized_pnl': round(sum((p['current_price']-p['cost_price'])*p['quantity'] for p in positions), 2) if complete else None,
            'valuation_status': 'EMPTY' if not positions else 'COMPLETE' if complete else 'PARTIAL' if known else 'UNAVAILABLE',
            'priced_positions': known, 'total_positions': len(positions),
            'price_as_of': max(times, key=clock_key) if times else None,
            'valuation_note': '按已记录的数量、成本及来源行情计算。'}


def update_position_price(conn, symbol, price, source, observed_at):
    """Called after normalizing/archive writes, inside their existing transaction.

    Never changes quantity, cost, approval or account identity. Older schema has
    nowhere to retain a coherent price/source/time tuple, so leaves it untouched.
    """
    if not METADATA.issubset(_columns(conn, 'positions')):
        return {'updated': 0, 'status': 'LEGACY_METADATA_UNAVAILABLE'}
    evidence = _evidence(conn, symbol, source, observed_at, price)
    if not evidence:
        return {'updated': 0, 'status': 'PRICE_EVIDENCE_UNAVAILABLE'}
    incoming = clock_key(observed_at)
    priorities = {r['code']: r['priority'] for r in conn.execute('SELECT code,priority FROM data_sources')}
    rows = list(conn.execute("""SELECT p.id,p.price_observed_at,p.price_source,p.highest_since_entry FROM positions p
                               JOIN assets a ON a.id=p.asset_id WHERE a.symbol=?""", (symbol,)))
    count = 0
    for row in rows:
        if row['price_observed_at']:
            try:
                previous = clock_key(row['price_observed_at'])
                if incoming < previous:
                    continue
                # Same observation is selected by provider priority, not arrival order.
                if incoming == previous and source != row['price_source'] and (
                        priorities.get(source, 10**9), source) >= (
                        priorities.get(row['price_source'], 10**9), row['price_source'] or ''):
                    continue
            except (ValueError, TypeError, OverflowError):
                # A malformed existing stamp cannot establish an ordering.
                continue
        high = max(price, row['highest_since_entry']) if positive(row['highest_since_entry']) else price
        conn.execute("""UPDATE positions SET current_price=?,highest_since_entry=?,valuation_status='AVAILABLE',
                        price_source=?,price_observed_at=? WHERE id=?""", (price, high, source, observed_at, row['id']))
        count += 1
    return {'updated': count, 'status': 'UPDATED' if count else 'UNCHANGED_OR_OLDER'}


def _infer_asset_meta(symbol: str, market_hint: str = '', asset_type_hint: str = ''):
    sym = str(symbol or '').strip().upper()
    market = str(market_hint or '').strip().upper()
    asset_type = str(asset_type_hint or '').strip().upper()
    if not market:
        if sym.endswith('.HK') or sym.startswith('HKI.'):
            market = 'HK'
        elif sym.startswith('USI.') or sym.endswith('.US') or (sym.isalpha() and len(sym) <= 6):
            market = 'US'
        elif sym.startswith('CRYPTO.'):
            market = 'CRYPTO'
        else:
            market = 'CN'
    if not asset_type:
        bare = sym.split('.', 1)[0]
        if sym.startswith('FUND.'):
            asset_type = 'FUND'
        elif bare.isdigit() and len(bare) == 6 and bare.startswith(('51', '56', '58', '15', '16')):
            asset_type = 'ETF'
        else:
            asset_type = 'STOCK'
    currency = 'HKD' if market == 'HK' else 'USD' if market in ('US', 'CRYPTO') else 'CNY'
    return market, asset_type, currency


def _find_latest_price_evidence(conn, symbol: str):
    """Look up the newest real archived price observation for a symbol so manual positions value cleanly."""
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    candidates = [symbol]
    bare = symbol.split('.', 1)[0]
    if bare.isdigit() and len(bare) == 6 and bare == symbol:
        candidates.append(f"{bare}.SH" if bare.startswith(('5', '6')) else f"{bare}.SZ")
    elif bare != symbol:
        candidates.append(bare)

    best = None
    for cand in candidates:
        if 'quote_snapshots' in tables and 'data_sources' in tables:
            row = conn.execute(
                """SELECT q.price, q.observed_at, q.raw_path, s.code AS source
                   FROM quote_snapshots q JOIN data_sources s ON s.id=q.source_id
                   WHERE q.asset_symbol=? AND LOWER(s.code) NOT LIKE '%demo%'
                   ORDER BY q.observed_at DESC, q.rowid DESC LIMIT 5""",
                (cand,),
            ).fetchall()
            for r in row:
                if positive(r['price']) and _raw_exists(r['raw_path']):
                    best = (float(r['price']), str(r['source']), str(r['observed_at']))
                    break
        if best:
            return best
        if 'market_daily_bars' in tables and 'data_sources' in tables:
            row = conn.execute(
                """SELECT b.close AS price, b.trade_date AS observed_at, b.raw_path, s.code AS source
                   FROM market_daily_bars b JOIN data_sources s ON s.id=b.source_id
                   WHERE b.asset_symbol=? AND b.adjust_mode='none' AND LOWER(s.code) NOT LIKE '%demo%'
                   ORDER BY b.trade_date DESC, b.rowid DESC LIMIT 5""",
                (cand,),
            ).fetchall()
            for r in row:
                if positive(r['price']) and _raw_exists(r['raw_path']):
                    best = (float(r['price']), str(r['source']), str(r['observed_at']))
                    break
        if best:
            return best
        if 'prices' in tables and 'data_sources' in tables:
            row = conn.execute(
                """SELECT p.close AS price, p.trade_date AS observed_at, p.raw_path, s.code AS source
                   FROM prices p JOIN assets a ON a.id=p.asset_id JOIN data_sources s ON s.id=p.source_id
                   WHERE a.symbol=? AND p.is_demo=0 AND LOWER(s.code) NOT LIKE '%demo%'
                   ORDER BY p.trade_date DESC, p.rowid DESC LIMIT 5""",
                (cand,),
            ).fetchall()
            for r in row:
                if positive(r['price']) and _raw_exists(r['raw_path']):
                    best = (float(r['price']), str(r['source']), str(r['observed_at']))
                    break
        if best:
            return best
    return None


def upsert_manual_position(conn, req: dict):
    symbol = str(req.get('symbol') or '').strip().upper()
    if not symbol:
        raise ValueError('请输入证券代码')
    try:
        quantity = float(req.get('quantity'))
        cost_price = float(req.get('cost_price'))
    except (TypeError, ValueError):
        raise ValueError('持仓数量与成本价必须为有效正数')
    if not positive(quantity) or not positive(cost_price):
        raise ValueError('持仓数量与成本价必须大于 0')

    custom_name = str(req.get('name') or '').strip()
    now_str = datetime.now(SHANGHAI).strftime('%Y-%m-%d %H:%M:%S')
    today_str = now_str[:10]

    with conn:
        # Locate or create asset row
        asset = conn.execute('SELECT * FROM assets WHERE UPPER(symbol)=?', (symbol,)).fetchone()
        if not asset and symbol.isdigit() and len(symbol) == 6:
            suf = f"{symbol}.SH" if symbol.startswith(('5', '6')) else f"{symbol}.SZ"
            asset = conn.execute('SELECT * FROM assets WHERE UPPER(symbol)=?', (suf,)).fetchone()
        if asset:
            asset_id = int(asset['id'])
            canon_symbol = str(asset['symbol'])
            if custom_name and custom_name != asset['name']:
                conn.execute('UPDATE assets SET name=? WHERE id=?', (custom_name, asset_id))
        else:
            canon_symbol = symbol
            market, asset_type, currency = _infer_asset_meta(
                canon_symbol, str(req.get('market') or ''), str(req.get('asset_type') or '')
            )
            cur = conn.execute(
                """INSERT INTO assets(symbol, exchange_symbol, name, market, asset_type, currency, data_status)
                   VALUES(?,?,?,?,?,?,?)""",
                (canon_symbol, canon_symbol, custom_name or canon_symbol, market, asset_type, currency, 'LIVE'),
            )
            asset_id = int(cur.lastrowid)

        # Locate or create default portfolio row
        pf = conn.execute('SELECT id FROM portfolios ORDER BY id LIMIT 1').fetchone()
        if pf:
            portfolio_id = int(pf['id'])
            conn.execute(
                "UPDATE portfolios SET as_of=?, source_type='MANUAL', source_name='持仓管理', imported_at=?, verification_status='VERIFIED' WHERE id=?",
                (today_str, now_str, portfolio_id),
            )
        else:
            cur = conn.execute(
                """INSERT INTO portfolios(name, as_of, source_type, source_name, imported_at, verification_status)
                   VALUES('当前持仓', ?, 'MANUAL', '持仓管理', ?, 'VERIFIED')""",
                (today_str, now_str),
            )
            portfolio_id = int(cur.lastrowid)

        # Try matching latest real archived price evidence
        ev = _find_latest_price_evidence(conn, canon_symbol)
        if ev:
            cur_price, price_source, observed_at = ev
            valuation_status = 'AVAILABLE'
        else:
            raw_cur = req.get('current_price')
            try:
                cur_price = float(raw_cur) if raw_cur not in (None, '') else cost_price
            except (TypeError, ValueError):
                cur_price = cost_price
            if not positive(cur_price):
                cur_price = cost_price
            price_source = None
            observed_at = None
            valuation_status = 'UNAVAILABLE'

        highest = max(cost_price, cur_price)
        raw_high = req.get('highest_since_entry')
        if raw_high not in (None, ''):
            try:
                hv = float(raw_high)
                if positive(hv):
                    highest = max(highest, hv)
            except (TypeError, ValueError):
                pass

        existing = conn.execute(
            'SELECT id FROM positions WHERE portfolio_id=? AND asset_id=? ORDER BY id LIMIT 1',
            (portfolio_id, asset_id),
        ).fetchone()
        if existing:
            conn.execute(
                """UPDATE positions SET quantity=?, cost_price=?, current_price=?, highest_since_entry=?,
                   as_of=?, source_type='MANUAL', source_name='持仓管理', verification_status='VERIFIED',
                   valuation_status=?, price_observed_at=?, price_source=? WHERE id=?""",
                (quantity, cost_price, cur_price, highest, today_str, valuation_status, observed_at, price_source, int(existing['id'])),
            )
        else:
            conn.execute(
                """INSERT INTO positions(
                    portfolio_id, asset_id, quantity, cost_price, current_price, highest_since_entry,
                    as_of, source_type, source_name, verification_status, valuation_status,
                    price_observed_at, price_source, tracking_started_at
                   ) VALUES(?,?,?,?,?,?,?,'MANUAL','持仓管理','VERIFIED',?,?,?,?)""",
                (portfolio_id, asset_id, quantity, cost_price, cur_price, highest, today_str, valuation_status, observed_at, price_source, now_str),
            )
    return {'ok': True, 'symbol': canon_symbol, 'portfolio': portfolio_payload(conn)}


def delete_manual_position(conn, req: dict):
    pos_id = req.get('id')
    symbol = str(req.get('symbol') or '').strip().upper()
    if pos_id is None and not symbol:
        raise ValueError('请指定要删除的持仓记录')
    with conn:
        if pos_id is not None:
            conn.execute('DELETE FROM positions WHERE id=?', (int(pos_id),))
        else:
            conn.execute(
                'DELETE FROM positions WHERE asset_id IN (SELECT id FROM assets WHERE UPPER(symbol)=?)',
                (symbol,),
            )
    return {'ok': True, 'portfolio': portfolio_payload(conn)}
