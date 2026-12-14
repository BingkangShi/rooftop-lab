"""Opt-in, pure stock CASH-dividend simulation wrapper; not broker verification.

Tax lots use day-end net changes, separately from execution's intraday T+1 lots.
Gross rights enter NAV on ex-date; payment-date CLOSE cash (or next session open
if no session on that date) and next-session tax debit are MODEL CONVENTIONS.
Assessed unpaid tax reduces NAV. Unsold contingent tax does not. No stock bonus,
capital conversion, rights subscription, initial position import or real account.
All transitions copy their input. The policy and event bundle are immutable.
"""
from __future__ import annotations

import copy
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP

from . import stock_dividend_tax as tax

VERSION = "stock-cash-dividend-ledger-1"
BUNDLE_VERSION = "stock-cash-dividend-bundle-1"
MODE = "SIMULATION_CASH_DIVIDEND_V1"
KEY = "stock_dividend_ledger"


def simulation_policy():
    """Explicit supported convention; SHA is part of the frozen model inputs."""
    body = {"version": "stock-cash-policy-1", "scope": tax.SCOPE,
            "month_end_policy": "REQUIRE_REVIEW",
            "tax_rounding": "HALF_UP_CENT_PER_EVENT_DAY_RATE",
            "gross_rounding": "HALF_UP_CENT_PER_EVENT_ACCOUNT",
            "gross_cash_timing": "PAY_DATE_CLOSE_OR_NEXT_SESSION_OPEN",
            "tax_cash_timing": "NEXT_SESSION_OPEN_AVAILABLE_CASH",
            "buy_reserve": "PRO_FORMA_NET_CLOSE_TAX",
            "risk_price_basis": "EX_DATE_GROSS_CASH_SUBTRACTION",
            "evidence_status": "MODEL_CONVENTION_NOT_BROKER_VERIFIED"}
    return {**body, "sha256": tax._hash(body)}


def validate_bundle(bundle):
    if (not isinstance(bundle, dict) or set(bundle) - {
            "version", "events", "security_ids", "policy", "rate_reviews_by_date"}
            or bundle.get("version") != BUNDLE_VERSION
            or bundle.get("policy") != simulation_policy()):
        raise tax.DividendTaxError("EXPLICIT_FROZEN_STOCK_SIMULATION_POLICY_REQUIRED")
    identities = bundle.get("security_ids")
    if (not isinstance(identities, dict) or not identities
            or len(set(identities.values())) != len(identities)):
        raise tax.DividendTaxError("BIJECTIVE_STOCK_SECURITY_IDENTITIES_REQUIRED")
    for symbol, qualified in identities.items():
        tax._text(symbol)
        tax._symbol(qualified)
        if symbol not in (qualified, qualified.split(".")[1]):
            raise tax.DividendTaxError("ENGINE_AND_TAX_SECURITY_CODES_DISAGREE")
    events = bundle.get("events")
    if not isinstance(events, list):
        raise tax.DividendTaxError("EXPLICIT_STOCK_EVENT_LIST_REQUIRED")
    for event in events:
        if not isinstance(event, dict) or event.get("symbol") not in identities.values():
            raise tax.DividendTaxError("EVENT_STOCK_IDENTITY_NOT_MAPPED")
    reviews = bundle.get("rate_reviews_by_date", {})
    if not isinstance(reviews, dict):
        raise tax.DividendTaxError("RATE_REVIEW_DATE_MAPPING_REQUIRED")
    for day, values in reviews.items():
        tax._date(day)
        if not isinstance(values, dict):
            raise tax.DividendTaxError("RATE_REVIEW_DATE_MAPPING_REQUIRED")
    return bundle


def dataset_bundle(dataset):
    bundle = dataset.get("stock_cash_dividend_bundle")
    mode = dataset.get("metadata", {}).get("stock_dividend_mode")
    if bundle is None and mode is None:
        return None
    if (bundle is None or mode != MODE or
            dataset.get("metadata", {}).get("execution_adjust_mode") != "none"):
        raise tax.DividendTaxError("STOCK_CASH_REQUIRES_EXPLICIT_MODE_AND_UNADJUSTED_PRICES")
    return validate_bundle(bundle)


def _book(state, bundle):
    validate_bundle(bundle)
    book = state.get(KEY)
    if (not isinstance(book, dict) or book.get("version") != VERSION
            or book.get("bundle_sha256") != tax._hash(bundle)
            or book.get("policy") != bundle["policy"]):
        raise tax.DividendTaxError("STOCK_LEDGER_NOT_INITIALIZED_OR_FROZEN_INPUT_CHANGED")
    return book


def _closing(state, bundle, addition=None):
    result = {}
    for engine_symbol, qualified in bundle["security_ids"].items():
        quantity = tax._qty(state.get("positions", {}).get(engine_symbol, {}).get("quantity", 0))
        if addition and addition[0] == engine_symbol:
            quantity += tax._qty(addition[1])
        if quantity:
            result[qualified] = quantity
    return result


def _settle(book, bundle, day, closing):
    """Translate explicitly frozen rounding to reviewed overrides, never law."""
    assessments, entitlements = {}, {}
    supplied_rates = bundle.get("rate_reviews_by_date", {}).get(day, {})
    # A frozen review may be needed by a pro-forma sale but not by a subsequent
    # same-day buyback. Only consume reviews for the NET disposed entitled lots.
    rate_reviews = {}
    for symbol, lots in book["lots"].items():
        disposed = max(0, sum(lot["quantity"] for lot in lots) - closing.get(symbol, 0))
        for lot in lots:
            sold = min(disposed, lot["quantity"])
            if sold and lot["event_ids"] and lot["lot_id"] in supplied_rates:
                rate_reviews[lot["lot_id"]] = supplied_rates[lot["lot_id"]]
            disposed -= sold
    while True:
        try:
            out = tax.settle_day(book, day, closing, rate_reviews=rate_reviews,
                                 assessment_reviews=assessments, entitlement_reviews=entitlements)
            break
        except tax.DividendTaxError as exc:
            pending = exc.pending_review
            if not pending:
                raise
            key = pending["review_key"]
            destination = entitlements if key in book["events"] else assessments
            if key in destination:
                raise
            destination[key] = {
                "amount": format(Decimal(pending["exact_amount"]).quantize(tax.CENT, rounding=ROUND_HALF_UP), ".2f"),
                "review_ref": "SIMULATION_CONVENTION:" + bundle["policy"]["sha256"]}
    # Preserve exact base and signed rounding error even when no override needed.
    for item in out["assessments"].values():
        item["simulation_rounding_error"] = format(Decimal(item["amount"]) - Decimal(item["exact_tax"]), "f")
    for item in out["events"].values():
        exact = Decimal(item["record_quantity"]) * Decimal(item["terms"]["cash_per_share_gross"])
        item["exact_gross_entitled"] = format(exact, "f")
        item["simulation_rounding_error"] = format(Decimal(item["gross_entitled"]) - exact, "f")
    return out


def initialize_ledger(state, settlement_dates, bundle):
    """Fresh empty stock account at initial signal close; no inferred tax age."""
    validate_bundle(bundle)
    if KEY in state or any(state.get("positions", {}).get(s, {}).get("quantity", 0)
                           for s in bundle["security_ids"]):
        raise tax.DividendTaxError("FRESH_EMPTY_STOCK_ACCOUNT_REQUIRED")
    base = tax.initialize_tax_ledger("SIMULATION", settlement_dates, scope=tax.SCOPE)
    # Validate ALL supplied terms, including pre-account events that cannot give
    # this fresh account rights. Do not convert an old notice into current rights.
    record_dates = [event.get("record_date") for event in bundle["events"]]
    for day in record_dates:
        tax._date(day)
    all_dates = sorted(set(settlement_dates + record_dates))
    tax.register_cash_dividends(tax.initialize_tax_ledger("TERMS_VALIDATION", all_dates,
                               scope=tax.SCOPE), bundle["events"])
    active = [e for e in bundle["events"] if settlement_dates[0] <= e["record_date"] <= settlement_dates[-1]]
    for event in active:
        if (settlement_dates[0] <= event["ex_date"] <= settlement_dates[-1]
                and event["ex_date"] not in settlement_dates):
            raise tax.DividendTaxError("EX_DATE_MISSING_FROM_SETTLEMENT_CALENDAR")
    base = tax.register_cash_dividends(base, active)
    base = _settle(base, bundle, settlement_dates[0], {})
    out = copy.deepcopy(state)
    out[KEY] = {"version": VERSION, "bundle_sha256": tax._hash(bundle),
                "policy": copy.deepcopy(bundle["policy"]), "tax": base,
                "opened_day": None, "closed_day": settlement_dates[0],
                "excluded_event_ids": [e["event_id"] for e in bundle["events"] if e not in active],
                "execution_ready": False, "legal_and_broker_verified": False}
    return out


def balances(state, day):
    book = state[KEY]["tax"]
    summary = tax.tax_summary(book)
    receivable = sum((Decimal(e["gross_entitled"]) - Decimal(e["gross_paid"])
                      for e in book["events"].values() if e["recorded"] and e["terms"]["ex_date"] <= day), Decimal(0))
    return {"receivables": format(receivable, ".2f"), "tax_payable": summary["tax_payable"],
            "gross_received": summary["gross_received"], "tax_assessed": summary["tax_assessed"],
            "tax_paid": summary["tax_paid"], "undisposed_tax_amount": summary["undisposed_tax_amount"],
            "execution_ready": False}


def _receive(out, day, *, before_open):
    book = out[KEY]
    allocations = {key: format(Decimal(e["gross_entitled"]) - Decimal(e["gross_paid"]), ".2f")
                  for key, e in book["tax"]["events"].items()
                  if e["recorded"] and (e["terms"]["pay_date"] < day if before_open else e["terms"]["pay_date"] <= day)
                  and Decimal(e["gross_entitled"]) > Decimal(e["gross_paid"])}
    if not allocations:
        return []
    amount = sum(map(Decimal, allocations.values()), Decimal(0))
    phase = "OPEN" if before_open else "CLOSE"
    book["tax"] = tax.record_dividend_payment(book["tax"], "SIM_GROSS:" + day + ":" + phase,
        day, allocations, "SIMULATION_CONVENTION:" + book["policy"]["sha256"],
        allow_next_settlement_day=before_open)
    out["cash"] += float(amount)
    return [{"date": day, "kind": "MODELED_STOCK_DIVIDEND_RECEIPT", "phase": phase,
             "amount": format(amount, ".2f"), "allocations": allocations,
             "policy_sha256": book["policy"]["sha256"], "broker_verified": False}]


def apply_before_open(state, day, bundle):
    book = _book(state, bundle)
    if book["opened_day"] == day and book["closed_day"] != day:
        return copy.deepcopy(state), []
    dates = book["tax"]["settlement_dates"]
    index = len(book["tax"]["day_inputs"])
    if book["opened_day"] != book["closed_day"] and book["opened_day"] is not None:
        raise tax.DividendTaxError("PREVIOUS_STOCK_DAY_NOT_CLOSED")
    if index >= len(dates) or dates[index] != day:
        raise tax.DividendTaxError("STOCK_OPEN_DATE_OUT_OF_ORDER")
    out = copy.deepcopy(state)
    book = out[KEY]
    entries = _receive(out, day, before_open=True)
    cash = Decimal(str(out["cash"])).quantize(tax.CENT, rounding=ROUND_FLOOR)
    allocations = {}
    for key, assessment in sorted(book["tax"]["assessments"].items(),
                                  key=lambda pair: (pair[1]["disposal_date"], pair[0])):
        due = Decimal(assessment["amount"]) - Decimal(assessment["paid"])
        paid = min(max(cash, Decimal(0)), due)
        if paid:
            allocations[key] = format(paid, ".2f")
            cash -= paid
    if allocations:
        amount = sum(map(Decimal, allocations.values()), Decimal(0))
        book["tax"] = tax.record_tax_payment(book["tax"], "SIM_TAX:" + day, day, allocations,
            "SIMULATION_CONVENTION:" + book["policy"]["sha256"], allow_next_settlement_day=True)
        out["cash"] -= float(amount)
        entries.append({"date": day, "kind": "MODELED_STOCK_DIVIDEND_TAX_PAYMENT", "phase": "OPEN",
                        "amount": format(amount, ".2f"), "allocations": allocations,
                        "policy_sha256": book["policy"]["sha256"], "broker_verified": False})
    reverse_ids = {value: key for key, value in bundle["security_ids"].items()}
    for event in book["tax"]["events"].values():
        terms = event["terms"]
        if terms["ex_date"] == day and event["recorded"]:
            position = out["positions"].get(reverse_ids[terms["symbol"]])
            if position:
                gross = float(terms["cash_per_share_gross"])
                for field in ("cost", "peak"):
                    position[field] = max(0., position[field] - gross)
    book["opened_day"] = day
    return out, entries


def quote_close(state, day, bundle, *, buy_symbol=None, buy_quantity=0):
    """Pure pro-forma net close; neither taxes nor tax lots commit intraday.

    A same-symbol buyback can reduce the quoted sale tax to zero. Buying an ETF
    or another stock cannot spend the cash reserved for the final stock close.
    """
    book = _book(state, bundle)
    if book["opened_day"] != day or book["closed_day"] == day:
        raise tax.DividendTaxError("STOCK_QUOTE_REQUIRES_OPEN_UNSETTLED_DAY")
    addition = (buy_symbol, buy_quantity) if buy_symbol is not None else None
    proposed = _settle(book["tax"], bundle, day, _closing(state, bundle, addition))
    before, after = tax.tax_summary(book["tax"]), tax.tax_summary(proposed)
    return {"tax_payable": after["tax_payable"],
            "new_tax_assessed": format(Decimal(after["tax_assessed"]) - Decimal(before["tax_assessed"]), ".2f")}


def apply_after_close(state, day, bundle):
    book = _book(state, bundle)
    if book["closed_day"] == day:
        if _closing(state, bundle) != {s: sum(l["quantity"] for l in lots)
                for s, lots in book["tax"]["lots"].items() if lots}:
            raise tax.DividendTaxError("CLOSED_STOCK_POSITIONS_CHANGED")
        return copy.deepcopy(state), []
    if book["opened_day"] != day:
        raise tax.DividendTaxError("STOCK_CLOSE_WITHOUT_OPEN")
    out = copy.deepcopy(state)
    out[KEY]["tax"] = _settle(book["tax"], bundle, day, _closing(state, bundle))
    out[KEY]["closed_day"] = day
    entries = _receive(out, day, before_open=False)
    entries.append({"date": day, "kind": "MODELED_STOCK_DIVIDEND_BALANCE", **balances(out, day),
                    "policy_sha256": book["policy"]["sha256"], "broker_verified": False})
    return out, entries
