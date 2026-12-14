"""Use consistent, observed listing metadata; never infer listing from first bar."""
from datetime import date


def known_listings(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='historical_execution_observations'").fetchone():
        return {}
    found = {}
    for row in db.execute('''SELECT symbol,min(substr(listed_date,1,10)) first,
            max(substr(listed_date,1,10)) last,min(trade_date) observed_day,
            min(source_document_id) source_document_id
            FROM historical_execution_observations WHERE listed_date IS NOT NULL
            AND listed_date<>'' GROUP BY symbol'''):
        try:
            day = date.fromisoformat(row['first']).isoformat()
        except (ValueError, TypeError):
            continue
        if day != row['last'] or day > row['observed_day']:
            continue  # Conflicting metadata is not grounds for excluding history.
        found[row['symbol']] = dict(listed_date=day, source_document_id=row['source_document_id'])
    return found


def prelisting_review(spec, result, original, listings):
    if original not in ('EMPTY', 'PARTIAL') or not spec.get('end'):
        return None
    members = {r['symbol'] for r in spec.get('instruments', [])}
    missing = set(result.get('missing_symbols') or []) if original == 'PARTIAL' else members
    if not missing or not missing <= members:
        return None
    exclusions = [dict(symbol=s, **listings[s]) for s in sorted(missing)
                  if s in listings and spec['end'] < listings[s]['listed_date']]
    if len(exclusions) != len(missing):
        return None  # Do not mask any unexplained missing member.
    return dict(version='listing-metadata-1', status='NOT_APPLICABLE' if missing == members else 'SUCCESS',
                listing_exclusions=exclusions, days=[], session_counts={}, retry_recommended=False,
                note='请求区间全部早于缺失标的的已存上市日期；不是下载缺口。原请求与来源记录保留。')
