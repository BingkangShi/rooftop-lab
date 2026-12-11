"""Generate review alerts from discipline rules; never place orders."""

import json
from contextlib import closing
from datetime import datetime, timezone, timedelta

from .alerts import queue_alert, send_pending
from .db import connect
from .portfolio_valuation import portfolio_payload, clock_key


def run_alert_cycle(send: bool = False) -> dict:
    queued = []
    with closing(connect()) as conn:
        rows = portfolio_payload(conn)['positions']
    for row in rows:
        # Same confirmation and archived-price gate as overview; never revive
        # discipline lines for an old/unconfirmed holding via the mail path.
        if not row['has_reliable_price'] or (row.get('price_evidence') or {}).get('kind') != 'QUOTE':continue
        try:age=(datetime.now(timezone.utc)-clock_key(row['price_observed_at'])[0]).total_seconds()
        except (ValueError,TypeError):continue
        if not 0<=age<=300:continue
        price=row['current_price'];lines=row['lines'];discipline=row['discipline']
        if discipline["action"] == "HOLD_DISCIPLINE":
            continue
        dedupe = f"{datetime.now(timezone(timedelta(hours=8))).date().isoformat()}:{row['symbol']}:{discipline['action']}"
        body = (f"（模型输出）{row['name']} {row['symbol']}：{discipline['reason']}\n"
                f"行情时间 {row['price_observed_at']}；当前价 {price}，成本 {lines['cost']}，止损 {lines['stop_loss']}，"
                f"止盈 {lines['take_profit']}。")
        if queue_alert(dedupe, f"[RoofTop Lab] {row['symbol']} {discipline['action']} 复核提醒", body):
            queued.append({"symbol": row["symbol"], "action": discipline["action"]})
    from .workflow_paper import notifications
    strategy_alerts=notifications(connection_factory=connect)
    delivery = send_pending() if send else {"status": "NOT_REQUESTED", "sent": 0}
    return {"queued": queued, "queued_count": len(queued)+len(strategy_alerts), "strategy_alerts":strategy_alerts,"delivery": delivery}


if __name__ == "__main__":
    print(json.dumps(run_alert_cycle(send=False), ensure_ascii=False, indent=2))
