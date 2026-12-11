"""Pure, separate day-end tax lots for ordinary mainland individual A shares.

This module never mutates execution cash; the opt-in stock_cash_dividend_ledger
wrapper supplies explicit simulated payment records. No database, network,
account import, or implicit payment here. The caller attests that closes are settlement records for one
SH/SZ securities account / custody unit and contain only ordinary cash-market
share changes. Bonus shares, capital conversions, rights and transfers are NOT
net purchases and must not be passed through this subset.

Sources: 财税[2012]85 art.3/8 (day-end net changes, FIFO, natural month/year),
https://fgk.chinatax.gov.cn/zcfgk/c102416/c5204415/content.html ;
财税[2015]101 art.1/2 (20/10/0 percent; defer withholding until disposal),
https://fgk.chinatax.gov.cn/zcfgk/c102416/c5203902/content.html .
These sources do not establish broker cash-debit timing or rounding grouping.
Fractional-cent assessments therefore require explicit reviewed amounts. Missing
month/year anniversary dates require review; no guessed clipping or 30/365 days.
All money is JSON decimal text. Functions copy inputs and fail atomically.
"""
from __future__ import annotations

import copy
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
import hashlib
import json
import re

VERSION = "stock-dividend-tax-1"
SCOPE = "CN_INDIVIDUAL_ORDINARY_SHSZ_SINGLE_CUSTODY_CASH_ONLY"
CENT = Decimal("0.01")


class DividendTaxError(ValueError):
    def __init__(self, message, *, pending_review=None):
        super().__init__(message)
        # Failed transitions do not persist partial books. Preserve exact
        # arithmetic separately so the caller can review/retry without guessing.
        self.pending_review = copy.deepcopy(pending_review)


def _date(value):
    if not isinstance(value, str):
        raise DividendTaxError("CANONICAL_DATE_REQUIRED")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise DividendTaxError("CANONICAL_DATE_REQUIRED") from exc
    if parsed.isoformat() != value:
        raise DividendTaxError("CANONICAL_DATE_REQUIRED")
    return parsed


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise DividendTaxError("NONEMPTY_REFERENCE_REQUIRED")
    return value


def _symbol(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:SHSE|SZSE)\.\d{6}", value):
        raise DividendTaxError("QUALIFIED_SHSZ_SYMBOL_REQUIRED")
    return value  # The caller must supply A-share identity; prefix is not proof.


def _amount(value, *, cents=False):
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        raise DividendTaxError("DECIMAL_TEXT_OR_INTEGER_REQUIRED")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise DividendTaxError("INVALID_AMOUNT") from exc
    if not number.is_finite() or number < 0 or number > Decimal("1e18"):
        raise DividendTaxError("INVALID_AMOUNT")
    if cents and number != number.quantize(CENT):
        raise DividendTaxError("CENT_AMOUNT_REQUIRED")
    return number


def _qty(value):
    if type(value) is not int or value < 0:
        raise DividendTaxError("NONNEGATIVE_INTEGER_QUANTITY_REQUIRED")
    return value


def _money(value):
    return format(value.quantize(CENT), ".2f")


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _copy(state):
    if not isinstance(state, dict) or state.get("version") != VERSION or state.get("scope") != SCOPE:
        raise DividendTaxError("INCOMPATIBLE_TAX_LEDGER")
    return copy.deepcopy(state)


def assessment_key(event_id, disposal_date, rate):
    """Stable key for a reviewed per-event/day/rate assessment, not a payment."""
    value = _amount(rate)
    if value not in (Decimal(0), Decimal(".1"), Decimal(".2")):
        raise DividendTaxError("UNSUPPORTED_REVIEWED_RATE")
    return _hash([_text(event_id), _date(disposal_date).isoformat(), format(value, ".2f")])


def holding_period_rate(acquired_date, disposal_date, reviewed=None):
    """Anniversary day is still in the lower-duration bracket.

    Missing month/year anniversary dates are unresolved in this implementation.
    reviewed = {acquired_date, disposal_date, rate, review_ref}; accepted rates
    are 0, .1, .2. It is caller evidence, not independent legal verification.
    """
    acquired, disposed = _date(acquired_date), _date(disposal_date)
    if disposed <= acquired:
        raise DividendTaxError("DISPOSAL_MUST_FOLLOW_ACQUISITION")
    try:
        month = date(acquired.year + (acquired.month == 12), acquired.month % 12 + 1, acquired.day)
    except ValueError:
        month = None
    try:
        year = date(acquired.year + 1, acquired.month, acquired.day)
    except ValueError:
        year = None
    # Only use boundaries that actually exist. E.g. Aug 30 -> Sep 30 is not
    # ambiguous, and Feb 29 -> Mar 29 establishes 20% without a year rule.
    calculated = None
    if month is not None and disposed <= month:
        calculated = Decimal(".2")
    elif year is not None and disposed > year:
        calculated = Decimal(0)
    elif month is not None and year is not None:
        calculated = Decimal(".1")
    ambiguous = calculated is None
    if reviewed is not None:
        if (not isinstance(reviewed, dict) or set(reviewed) != {
                "acquired_date", "disposal_date", "rate", "review_ref"}
                or reviewed["acquired_date"] != acquired_date or reviewed["disposal_date"] != disposal_date):
            raise DividendTaxError("REVIEWED_RATE_DATES_MISMATCH")
        rate = _amount(reviewed["rate"])
        _text(reviewed["review_ref"])
        if rate not in (Decimal(0), Decimal(".1"), Decimal(".2")):
            raise DividendTaxError("UNSUPPORTED_REVIEWED_RATE")
    elif ambiguous:
        raise DividendTaxError("REVIEWED_MONTH_END_RATE_REQUIRED")
    if not ambiguous:
        if reviewed is not None and calculated != rate:
            raise DividendTaxError("REVIEW_CONTRADICTS_SUPPORTED_RATE")
        rate = calculated
    return format(rate, ".2f")


def initialize_tax_ledger(account_id, settlement_dates, *, scope):
    """Start an EMPTY single-custody account before its first supplied close.

    Explicit dates are the caller's full ordered settlement calendar, not a
    sample. Its completeness is not authenticated here. No imported tax basis.
    """
    _text(account_id)
    if scope != SCOPE:
        raise DividendTaxError("UNSUPPORTED_INVESTOR_OR_CUSTODY_SCOPE")
    if (not isinstance(settlement_dates, list) or not settlement_dates
            or settlement_dates != sorted(set(settlement_dates))):
        raise DividendTaxError("ORDERED_SETTLEMENT_CALENDAR_REQUIRED")
    for day in settlement_dates:
        _date(day)
    if settlement_dates[0] < "2015-09-08":
        raise DividendTaxError("PRE_2015_TAX_REGIME_UNSUPPORTED")
    return {"version": VERSION, "scope": scope, "account_id": account_id,
            "settlement_dates": list(settlement_dates), "last_day": None,
            "lots": {}, "events": {}, "assessments": {}, "day_inputs": {},
            "dividend_payments": {}, "tax_payments": {}, "execution_ready": False}


def register_cash_dividends(state, events):
    """Register immutable implemented terms, not proposal/latest-notice dates."""
    out = _copy(state)
    if not isinstance(events, list):
        raise DividendTaxError("EXPLICIT_EVENT_LIST_REQUIRED")
    for supplied in events:
        fields = {"event_id", "symbol", "kind", "record_date", "ex_date", "pay_date",
                  "cash_per_share_gross", "terms_ref"}
        if not isinstance(supplied, dict) or set(supplied) != fields or supplied["kind"] != "CASH_DIVIDEND":
            raise DividendTaxError("ONLY_COMPLETE_CASH_DIVIDEND_TERMS_SUPPORTED")
        event = copy.deepcopy(supplied)
        event_id = _text(event["event_id"])
        _symbol(event["symbol"])
        _text(event["terms_ref"])
        if not _date(event["record_date"]) < _date(event["ex_date"]) <= _date(event["pay_date"]):
            raise DividendTaxError("INVALID_RECORD_EX_PAY_ORDER")
        if event["record_date"] not in out["settlement_dates"]:
            raise DividendTaxError("RECORD_DATE_OUTSIDE_SETTLEMENT_CALENDAR")
        gross = _amount(event["cash_per_share_gross"])
        if not gross:
            raise DividendTaxError("POSITIVE_GROSS_DIVIDEND_REQUIRED")
        event["cash_per_share_gross"] = format(gross, "f")
        old = out["events"].get(event_id)
        if old:
            if old["terms"] != event:
                raise DividendTaxError("IMMUTABLE_EVENT_CHANGED")
            continue
        if out["last_day"] and event["record_date"] <= out["last_day"]:
            raise DividendTaxError("LATE_RECORD_DATE_EVENT")
        if any(e["terms"]["symbol"] == event["symbol"] and
               e["terms"]["record_date"] == event["record_date"] for e in out["events"].values()):
            raise DividendTaxError("DUPLICATE_OR_AMBIGUOUS_ECONOMIC_EVENT")
        out["events"][event_id] = {"terms": event, "recorded": False, "entitlements": [],
                                    "record_quantity": 0, "gross_entitled": "0.00",
                                    "gross_paid": "0.00", "gross_amount_review": None}
    return out


def _reviewed_cents(components, reviewed, key):
    exact = sum(components, Decimal(0))
    needs_review = any(v != v.quantize(CENT) for v in components)
    if reviewed is None:
        if needs_review:
            raise DividendTaxError("REVIEWED_CENT_ALLOCATION_REQUIRED:" + key,
                pending_review={"review_key": key, "exact_amount": format(exact, "f"),
                                "exact_components": [format(v, "f") for v in components]})
        return _money(exact), None
    if not isinstance(reviewed, dict) or set(reviewed) != {"amount", "review_ref"}:
        raise DividendTaxError("REVIEWED_AMOUNT_AND_REFERENCE_REQUIRED")
    _text(reviewed["review_ref"])
    amount = _amount(reviewed["amount"], cents=True)
    # Permit only the range of rounding the underlying components or their sum,
    # not an arbitrary override of the tax base/rate.
    low = sum((v.quantize(CENT, rounding=ROUND_FLOOR) for v in components), Decimal(0))
    high = sum((v.quantize(CENT, rounding=ROUND_CEILING) for v in components), Decimal(0))
    if not low <= amount <= high:
        raise DividendTaxError("REVIEWED_AMOUNT_OUTSIDE_ROUNDING_RANGE")
    return _money(amount), copy.deepcopy(reviewed)


def settle_day(state, day, closing_quantities, *, rate_reviews=None,
               assessment_reviews=None, entitlement_reviews=None,
               movement_kind="ORDINARY_CASH_TRADES"):
    """Apply DAY-END NET changes, then lock record-day rights.

    closing_quantities is the FULL position map; absence means zero. This API
    cannot receive trade fills, bonus shares or non-trading transfers. Reviews
    use lot_id, assessment_key(), event_id respectively. Sale taxes are payable
    independently of dividend cash receipt; actual debit timing is NOT assumed.
    """
    out = _copy(state)
    _date(day)
    if movement_kind != "ORDINARY_CASH_TRADES":
        raise DividendTaxError("UNSUPPORTED_SHARE_MOVEMENT")
    if not isinstance(closing_quantities, dict):
        raise DividendTaxError("FULL_CLOSING_POSITION_MAP_REQUIRED")
    closing = {_symbol(s): _qty(q) for s, q in closing_quantities.items()}
    closing = {s: q for s, q in closing.items() if q}
    reviews = [{} if r is None else r for r in (rate_reviews, assessment_reviews, entitlement_reviews)]
    if any(not isinstance(r, dict) for r in reviews):
        raise DividendTaxError("REVIEW_MAPPING_REQUIRED")
    rate_reviews, assessment_reviews, entitlement_reviews = reviews
    fingerprint = _hash([closing, reviews, movement_kind])
    if day in out["day_inputs"]:
        if out["day_inputs"][day] != fingerprint:
            raise DividendTaxError("SETTLED_DAY_CHANGED")
        return out
    index = len(out["day_inputs"])
    if index >= len(out["settlement_dates"]) or out["settlement_dates"][index] != day:
        raise DividendTaxError("SETTLEMENT_DATE_SKIPPED_OR_OUT_OF_ORDER")
    groups, used_rates, used_assessments, used_entitlements = {}, set(), set(), set()
    for symbol in sorted(set(out["lots"]) | set(closing)):
        lots = out["lots"].setdefault(symbol, [])
        delta = closing.get(symbol, 0) - sum(lot["quantity"] for lot in lots)
        if delta > 0:
            lots.append({"lot_id": symbol + ":" + day, "acquired_date": day,
                         "quantity": delta, "event_ids": []})
        elif delta < 0:
            remaining = -delta
            for lot in lots:
                sold = min(remaining, lot["quantity"])
                if not sold:
                    continue
                if lot["event_ids"]:
                    reviewed = rate_reviews.get(lot["lot_id"])
                    rate = holding_period_rate(lot["acquired_date"], day, reviewed)
                    if reviewed is not None:
                        used_rates.add(lot["lot_id"])
                    for event_id in lot["event_ids"]:
                        key = assessment_key(event_id, day, rate)
                        group = groups.setdefault(key, {"assessment_id": key, "event_id": event_id,
                            "symbol": symbol, "disposal_date": day, "rate": rate, "allocations": []})
                        gross = Decimal(out["events"][event_id]["terms"]["cash_per_share_gross"])
                        group["allocations"].append({"lot_id": lot["lot_id"], "acquired_date": lot["acquired_date"],
                            "quantity": sold, "exact_tax": format(gross * sold * Decimal(rate), "f"),
                            "rate_review": copy.deepcopy(reviewed)})
                lot["quantity"] -= sold
                remaining -= sold
            out["lots"][symbol] = [lot for lot in lots if lot["quantity"]]
    for key, group in groups.items():
        components = [Decimal(a["exact_tax"]) for a in group["allocations"]]
        reviewed = assessment_reviews.get(key)
        amount, provenance = _reviewed_cents(components, reviewed, key)
        if reviewed is not None:
            used_assessments.add(key)
        group.update(exact_tax=format(sum(components, Decimal(0)), "f"), amount=amount,
                     paid="0.00", amount_review=provenance,
                     assessment_basis="EVENT_DISPOSAL_DAY_RATE_WITH_LOT_EVIDENCE")
        out["assessments"][key] = group
    for event_id, event in out["events"].items():
        if event["terms"]["record_date"] != day:
            continue
        lots = out["lots"].get(event["terms"]["symbol"], [])
        event["recorded"] = True
        event["record_quantity"] = sum(lot["quantity"] for lot in lots)
        reviewed = entitlement_reviews.get(event_id)
        amount, provenance = _reviewed_cents([Decimal(event["record_quantity"]) *
            Decimal(event["terms"]["cash_per_share_gross"])], reviewed, event_id)
        if reviewed is not None:
            used_entitlements.add(event_id)
        event["gross_entitled"], event["gross_amount_review"] = amount, provenance
        for lot in lots:
            lot["event_ids"].append(event_id)
            event["entitlements"].append({"lot_id": lot["lot_id"],
                "acquired_date": lot["acquired_date"], "quantity": lot["quantity"]})
    if (set(rate_reviews) != used_rates or set(assessment_reviews) != used_assessments
            or set(entitlement_reviews) != used_entitlements):
        raise DividendTaxError("UNUSED_OR_MISKEYED_REVIEW")
    out["last_day"] = day
    out["day_inputs"][day] = fingerprint
    return out


def _payment(state, payment_id, day, allocations, review_ref, *, dividend,
             allow_next_settlement_day=False):
    out = _copy(state)
    _text(payment_id)
    _text(review_ref)
    _date(day)
    next_index = len(out["day_inputs"])
    next_day = (out["settlement_dates"][next_index]
                if next_index < len(out["settlement_dates"]) else None)
    if type(allow_next_settlement_day) is not bool:
        raise DividendTaxError("EXPLICIT_PAYMENT_PHASE_REQUIRED")
    before_next_close = allow_next_settlement_day and day == next_day
    if (not out["last_day"] or (day > out["last_day"] and not before_next_close)
            or day < out["settlement_dates"][0]):
        raise DividendTaxError("PAYMENT_OUTSIDE_SETTLED_HISTORY")
    if not isinstance(allocations, dict) or not allocations:
        raise DividendTaxError("PAYMENT_ALLOCATIONS_REQUIRED")
    values = {_text(key): _money(_amount(value, cents=True)) for key, value in allocations.items()}
    if any(Decimal(value) <= 0 for value in values.values()):
        raise DividendTaxError("POSITIVE_PAYMENT_REQUIRED")
    entry = {"payment_id": payment_id, "date": day, "allocations": values, "review_ref": review_ref}
    journal = out["dividend_payments" if dividend else "tax_payments"]
    if payment_id in journal:
        if journal[payment_id] != entry:
            raise DividendTaxError("IMMUTABLE_PAYMENT_CHANGED")
        return out
    for key, value in values.items():
        record = out["events" if dividend else "assessments"].get(key)
        if record is None:
            raise DividendTaxError("UNKNOWN_PAYMENT_ALLOCATION")
        due_date = record["terms"]["pay_date"] if dividend else record["disposal_date"]
        if day < due_date or (dividend and not record["recorded"]):
            raise DividendTaxError("PAYMENT_PRECEDES_ENTITLEMENT_OR_DISPOSAL")
        total, paid = ("gross_entitled", "gross_paid") if dividend else ("amount", "paid")
        updated = Decimal(record[paid]) + Decimal(value)
        if updated > Decimal(record[total]):
            raise DividendTaxError("PAYMENT_EXCEEDS_OUTSTANDING_AMOUNT")
        record[paid] = _money(updated)
    journal[payment_id] = entry
    return out


def record_dividend_payment(state, payment_id, day, allocations, review_ref, *,
                            allow_next_settlement_day=False):
    """Explicit gross receipts, not net estimates. Optional next-open payment
    does not advance tax lots; timing must be supplied by the caller's policy.
    """
    return _payment(state, payment_id, day, allocations, review_ref, dividend=True,
                    allow_next_settlement_day=allow_next_settlement_day)


def record_tax_payment(state, payment_id, day, allocations, review_ref, *,
                       allow_next_settlement_day=False):
    """Explicit actual/reviewed debit allocations; partial payments leave debt."""
    return _payment(state, payment_id, day, allocations, review_ref, dividend=False,
                    allow_next_settlement_day=allow_next_settlement_day)


def tax_summary(state):
    """Do not mislabel undisposed conditional exposure as an assessed tax debt.

    No automatic end-date disposal, tax forgiveness, payment or NAV adjustment.
    A continuation must serialize/resume the complete ledger unchanged.
    """
    book = _copy(state)
    entitled = sum((Decimal(e["gross_entitled"]) for e in book["events"].values()), Decimal(0))
    received = sum((Decimal(e["gross_paid"]) for e in book["events"].values()), Decimal(0))
    assessed = sum((Decimal(a["amount"]) for a in book["assessments"].values()), Decimal(0))
    paid = sum((Decimal(a["paid"]) for a in book["assessments"].values()), Decimal(0))
    open_rights = [{"symbol": symbol, "lot_id": lot["lot_id"], "acquired_date": lot["acquired_date"],
                   "quantity": lot["quantity"], "event_ids": list(lot["event_ids"])}
                  for symbol, lots in book["lots"].items() for lot in lots if lot["event_ids"]]
    return {"as_of": book["last_day"], "gross_entitled": _money(entitled),
            "gross_received": _money(received), "gross_unreceived": _money(entitled - received),
            "tax_assessed": _money(assessed), "tax_paid": _money(paid),
            "tax_payable": _money(assessed - paid), "undisposed_entitlements": open_rights,
            "undisposed_tax_amount": None if open_rights else "0.00", "execution_ready": False,
            "note": "Tax subledger only; no assumed cash debit date, liquidation, or executable NAV."}
