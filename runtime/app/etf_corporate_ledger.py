"""Deterministic corporate-action accounting for *unadjusted* ETF simulation.

This module never downloads, verifies, or promotes source evidence. The caller
must supply explicitly verified normalized terms. All transitions copy their
input, are JSON-persistable, and fail atomically when terms/history are missing.
Payment-date cash is usable only after that day's close (a conservative model
convention, not a claim about a broker's actual intraday credit time).
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from fractions import Fraction
from urllib.parse import urlparse

VERSION = "etf-corporate-ledger-1"
COMMON_FIELDS = {"symbol", "kind", "record_date", "ex_date"}
CASH_FIELDS = {"pay_date", "cash_per_share_gross", "tax_basis", "tax_rate", "cash_rounding"}
SPLIT_FIELDS = {"effective_date", "ratio_numerator", "ratio_denominator", "fractional_policy"}


class CorporateActionError(ValueError):
    """Evidence or lifecycle is insufficient for deterministic accounting."""


def _date(value, field):
    if not isinstance(value, str):
        raise CorporateActionError(f"{field} must be an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise CorporateActionError(f"{field} must be an ISO date") from exc
    if parsed.isoformat() != value:
        raise CorporateActionError(f"{field} must be an ISO date")
    return value


def _decimal(value, field, *, positive=False):
    if isinstance(value, bool):
        raise CorporateActionError(f"{field} must be a finite decimal")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise CorporateActionError(f"{field} must be a finite decimal") from exc
    if not result.is_finite() or not math.isfinite(float(result)) or result < 0 or (positive and not result > 0):
        raise CorporateActionError(f"{field} must be a finite nonnegative decimal")
    return result


def _integer(value, field, *, positive=True):
    if isinstance(value, bool) or not isinstance(value, int) or value < (1 if positive else 0):
        raise CorporateActionError(f"{field} must be an {'positive' if positive else 'nonnegative'} integer")
    return value


def _fingerprint(action):
    payload = json.dumps(action, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_actions(events, execution_mode="none"):
    """Validate externally verified terms; return canonical copies, not evidence.

    verification.sources needs PRIMARY and INDEPENDENT references with URL and
    raw-document sha256. Different publisher hosts are required. This structural
    check does not independently authenticate the documents themselves.
    """
    if execution_mode not in ("none", "qfq"):
        raise CorporateActionError("unknown execution mode")
    if not isinstance(events, (list, tuple)):
        raise CorporateActionError("actions must be an explicit list")
    if execution_mode == "qfq" and events:
        raise CorporateActionError("qfq execution cannot also receive corporate-action cash or shares")
    result, ids, economics, ex_dates = [], set(), set(), set()
    for supplied in events:
        if not isinstance(supplied, dict):
            raise CorporateActionError("each action must be an object")
        action = copy.deepcopy(supplied)
        kind = action.get("kind")
        if kind not in ("CASH_DIVIDEND", "SPLIT"):
            raise CorporateActionError("unsupported or unknown corporate-action kind")
        required = COMMON_FIELDS | (CASH_FIELDS if kind == "CASH_DIVIDEND" else SPLIT_FIELDS)
        if set(action) != required | {"id", "verification"}:
            raise CorporateActionError("incomplete or unsupported corporate-action terms")
        action_id = action["id"]
        if not isinstance(action_id, str) or not action_id.strip() or len(action_id) > 200 or action_id in ids:
            raise CorporateActionError("action id must be unique and nonempty")
        if not isinstance(action["symbol"], str) or not re.fullmatch(r"(?:(?:SHSE|SZSE)\.)?[0-9]{6}", action["symbol"]):
            raise CorporateActionError("action symbol must be six digits or an explicit mainland exchange-qualified code")
        # Keep identity exact. Never strip an exchange or silently combine old
        # bare-code ledgers with new qualified datasets.
        if any(a["symbol"] != action["symbol"] and a["symbol"].split(".")[-1] == action["symbol"].split(".")[-1]
               and ("." not in a["symbol"] or "." not in action["symbol"]) for a in result):
            raise CorporateActionError("mixed bare and qualified action identities require explicit migration")
        record, ex = _date(action["record_date"], "record_date"), _date(action["ex_date"], "ex_date")
        if record >= ex:
            raise CorporateActionError("record_date must precede ex_date")
        verification = action["verification"]
        if not isinstance(verification, dict) or verification.get("status") != "VERIFIED":
            raise CorporateActionError("provider-reported or unverified terms cannot be booked")
        verified_fields = verification.get("verified_fields")
        if not isinstance(verified_fields, list) or not all(isinstance(v, str) for v in verified_fields) or not required <= set(verified_fields):
            raise CorporateActionError("all execution, date and tax terms must be explicitly verified")
        sources = verification.get("sources")
        if not isinstance(sources, list):
            raise CorporateActionError("verified source references required")
        hosts = {"PRIMARY": set(), "INDEPENDENT": set()}
        for source in sources:
            if not isinstance(source, dict) or source.get("role") not in hosts:
                raise CorporateActionError("source needs PRIMARY or INDEPENDENT role")
            if not isinstance(source.get("url"), str):
                raise CorporateActionError("source URL must be a public HTTP(S) reference")
            parsed = urlparse(source["url"])
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
                raise CorporateActionError("source URL must be a public HTTP(S) reference")
            if not isinstance(source.get("sha256"), str) or not re.fullmatch(r"[0-9a-fA-F]{64}", source["sha256"]):
                raise CorporateActionError("source raw-document sha256 required")
            hosts[source["role"]].add(parsed.hostname.lower())
        if not hosts["PRIMARY"] or not hosts["INDEPENDENT"] or not any(
                a != b for a in hosts["PRIMARY"] for b in hosts["INDEPENDENT"]):
            raise CorporateActionError("distinct primary and independent publishers required")
        verification["verified_fields"] = sorted(set(verified_fields))
        verification["sources"] = sorted(sources, key=lambda s: (s["role"], s["url"], s["sha256"]))
        if kind == "CASH_DIVIDEND":
            if _date(action["pay_date"], "pay_date") < ex:
                raise CorporateActionError("pay_date cannot precede ex_date")
            gross = _decimal(action["cash_per_share_gross"], "cash_per_share_gross", positive=True)
            tax = _decimal(action["tax_rate"], "tax_rate")
            if action["tax_basis"] not in ("EXEMPT", "FIXED_RATE") or tax > 1:
                raise CorporateActionError("explicit supported tax treatment required")
            if action["tax_basis"] == "EXEMPT" and tax != 0:
                raise CorporateActionError("EXEMPT requires an explicit zero tax rate")
            if action["cash_rounding"] != "HALF_UP_CENT":
                raise CorporateActionError("unsupported cash rounding policy")
            action["cash_per_share_gross"], action["tax_rate"] = format(gross, "f"), format(tax, "f")
        else:
            if _date(action["effective_date"], "effective_date") != ex:
                raise CorporateActionError("different split ex/effective dates need unsupported settlement terms")
            numerator = _integer(action["ratio_numerator"], "ratio_numerator")
            denominator = _integer(action["ratio_denominator"], "ratio_denominator")
            if numerator == denominator or action["fractional_policy"] != "EXACT_INTEGER_ONLY":
                raise CorporateActionError("nontrivial split and exact-integer policy required")
            ratio = Fraction(numerator, denominator)
            action["ratio_numerator"], action["ratio_denominator"] = ratio.numerator, ratio.denominator
        economic_key = (action["symbol"], kind, record, ex)
        if economic_key in economics or (action["symbol"], ex) in ex_dates:
            raise CorporateActionError("duplicate or overlapping same-day action terms are ambiguous")
        ids.add(action_id)
        economics.add(economic_key)
        ex_dates.add((action["symbol"], ex))
        result.append(action)
    return sorted(result, key=lambda a: (a["record_date"], a["ex_date"], a["symbol"], a["id"]))


def initialize_ledger(state, start_date, events, execution_mode="none"):
    """Start a new empty account at a close; never invent imported entitlements.

    The caller should subsequently call apply_after_close(start_date), before
    the first trading session. Existing ledger states must be resumed directly.
    """
    actions = validate_actions(events, execution_mode)
    _date(start_date, "start_date")
    if execution_mode != "none":
        raise CorporateActionError("corporate ledger is only for unadjusted execution")
    if state.get("execution_adjust_mode", "none") != "none":
        raise CorporateActionError("qfq account cannot initialize an unadjusted corporate ledger")
    if state.get("corporate_ledger") is not None:
        raise CorporateActionError("existing ledger must be resumed, not reinitialized")
    if state.get("positions"):
        raise CorporateActionError("cannot reconstruct record-date rights for an imported nonempty account")
    _decimal(state.get("cash"), "cash")
    updated = copy.deepcopy(state)
    updated["corporate_ledger"] = {
        "version": VERSION, "execution_mode": "none", "start_date": start_date,
        "payment_convention": "PAY_DATE_AFTER_CLOSE_OR_NEXT_SESSION_OPEN_IF_NONTRADING_DAY",
        "last_day": None, "last_phase": None, "actions": {}, "receivables": {}, "audit": [],
    }
    _sync(updated["corporate_ledger"], actions)
    return updated


def _sync(ledger, actions):
    ids = {a["id"] for a in actions}
    if set(ledger["actions"]) - ids:
        raise CorporateActionError("previously registered corporate actions cannot disappear")
    for action in actions:
        old = ledger["actions"].get(action["id"])
        fingerprint = _fingerprint(action)
        if old:
            if old["fingerprint"] != fingerprint:
                raise CorporateActionError("registered action terms changed; rebuild a new audited experiment")
            continue
        pre_account = action["record_date"] < ledger["start_date"]
        if not pre_account and ledger["last_day"] and action["record_date"] <= ledger["last_day"]:
            raise CorporateActionError("late corporate-action evidence needs historical reconstruction")
        ledger["actions"][action["id"]] = {
            "fingerprint": fingerprint, "terms": copy.deepcopy(action),
            "status": "PRE_ACCOUNT_NO_ENTITLEMENT" if pre_account else "PENDING_RECORD",
            "recorded": pre_account, "quantity": 0, "lots": [], "accrued": False,
            "paid": False, "split_applied": False,
        }


def _position_snapshot(state, symbol, day):
    if any(key != symbol and key.split(".")[-1] == symbol.split(".")[-1]
           and ("." not in key or "." not in symbol) for key in state.get("positions", {})):
        raise CorporateActionError("position and action symbol identities disagree; explicit migration required")
    position = state.get("positions", {}).get(symbol)
    if position is None:
        return 0, []
    quantity = _integer(position.get("quantity"), "position.quantity")
    _decimal(position.get("cost"), "position.cost")
    _decimal(position.get("peak"), "position.peak")
    lots = copy.deepcopy(position.get("lots"))
    if not isinstance(lots, list) or not lots:
        raise CorporateActionError("position lots required")
    for lot in lots:
        if not isinstance(lot, dict):
            raise CorporateActionError("invalid position lot")
        _integer(lot.get("quantity"), "lot.quantity")
        if _date(lot.get("date"), "lot.date") > day:
            raise CorporateActionError("future acquisition lot cannot own record-date rights")
        if lot.get("available_date") is not None:
            _date(lot["available_date"], "lot.available_date")
    if sum(lot["quantity"] for lot in lots) != quantity:
        raise CorporateActionError("position and acquisition lots disagree")
    return quantity, lots


def _append(ledger, result, action, kind, day, **details):
    entry = {"kind": kind, "date": day, "action_id": action["id"], "symbol": action["symbol"],
             "source_refs": copy.deepcopy(action["verification"]["sources"]), **details}
    ledger["audit"].append(entry)
    result.append(copy.deepcopy(entry))


def _pay(state, ledger, result, action, record, day):
    amount = Decimal(ledger["receivables"].pop(action["id"]))
    state["cash"] = float(_decimal(state["cash"], "cash") + amount)
    record["paid"], record["status"] = True, "PAID"
    _append(ledger, result, action, "CORPORATE_CASH_PAYMENT", day,
            amount=format(amount, "f"), contractual_pay_date=action["pay_date"],
            cash_available_phase="AFTER_CLOSE" if day == action["pay_date"] else "BEFORE_OPEN")


def _apply_split(state, ledger, result, action, record, day):
    symbol = action["symbol"]
    quantity, lots = _position_snapshot(state, symbol, day)
    if quantity != record["quantity"] or lots != record["lots"]:
        raise CorporateActionError("holdings changed between split record and effective date")
    ratio = Fraction(action["ratio_numerator"], action["ratio_denominator"])
    converted = []
    for lot in lots:
        new_quantity = lot["quantity"] * ratio
        if new_quantity.denominator != 1:
            raise CorporateActionError("fractional split shares require independently verified settlement terms")
        converted.append(dict(lot, quantity=new_quantity.numerator))
    before_cost = before_peak = after_cost = after_peak = None
    if quantity:
        position = state["positions"][symbol]
        before_cost, before_peak = position["cost"], position["peak"]
        divisor = Decimal(ratio.numerator) / Decimal(ratio.denominator)
        position["quantity"] = sum(lot["quantity"] for lot in converted)
        position["lots"] = converted
        position["cost"] = after_cost = float(_decimal(before_cost, "cost") / divisor)
        position["peak"] = after_peak = float(_decimal(before_peak, "peak") / divisor)
        # Current engine pending is a weight map: NEVER multiply those values.
        # An explicitly quantity-denominated order extension may opt in here.
        for order in state.get("pending_orders", []):
            if order.get("symbol") != symbol:
                continue
            if order.get("quantity_basis") != "SHARES":
                raise CorporateActionError("split cannot transform an unspecified pending-order basis")
            for field in ("quantity", "remaining_quantity"):
                if field in order:
                    new_quantity = _integer(order[field], "order." + field, positive=False) * ratio
                    if new_quantity.denominator != 1:
                        raise CorporateActionError("pending order split would create fractional shares")
                    order[field] = new_quantity.numerator
    record["split_applied"], record["status"] = True, "SPLIT_APPLIED"
    _append(ledger, result, action, "CORPORATE_SPLIT", day, old_quantity=quantity,
            new_quantity=sum(lot["quantity"] for lot in converted), cost_before=before_cost,
            cost_after=after_cost, peak_before=before_peak, peak_after=after_peak)


def _accrue(state, ledger, result, action, record, day):
    quantity, lots = _position_snapshot(state, action["symbol"], day)
    if quantity != record["quantity"] or lots != record["lots"]:
        raise CorporateActionError("holdings changed between dividend record and ex date")
    gross = Decimal(action["cash_per_share_gross"])
    tax = Decimal(action["tax_rate"])
    amount = (Decimal(quantity) * gross * (1 - tax)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    before_cost = before_peak = after_cost = after_peak = None
    if quantity:
        position = state["positions"][action["symbol"]]
        before_cost, before_peak = position["cost"], position["peak"]
        position["cost"] = after_cost = float(max(Decimal(0), _decimal(before_cost, "cost") - amount / quantity))
        position["peak"] = after_peak = float(max(Decimal(0), _decimal(before_peak, "peak") - gross))
    ledger["receivables"][action["id"]] = format(amount, "f")
    record["accrued"], record["status"] = True, "RECEIVABLE"
    record["net_cash_amount"] = format(amount, "f")
    _append(ledger, result, action, "CORPORATE_DIVIDEND_ACCRUAL", day,
            record_quantity=quantity, amount=format(amount, "f"), spendable=False,
            tax_basis=action["tax_basis"], tax_rate=action["tax_rate"],
            cost_before=before_cost, cost_after=after_cost, peak_before=before_peak, peak_after=after_peak)


def _transition(state, day, events, execution_mode, phase):
    actions = validate_actions(events, execution_mode)
    if execution_mode != "none":
        if state.get("corporate_ledger"):
            raise CorporateActionError("cannot use an unadjusted corporate ledger in qfq mode")
        return copy.deepcopy(state), []
    if state.get("execution_adjust_mode", "none") != "none":
        raise CorporateActionError("qfq account cannot book unadjusted corporate actions")
    _date(day, "day")
    updated = copy.deepcopy(state)
    ledger = updated.get("corporate_ledger")
    if not isinstance(ledger, dict) or ledger.get("version") != VERSION or ledger.get("execution_mode") != "none":
        raise CorporateActionError("initialize a compatible corporate ledger before processing sessions")
    if day < ledger["start_date"]:
        raise CorporateActionError("cannot process before account initialization")
    _sync(ledger, actions)
    last_day, last_phase = ledger["last_day"], ledger["last_phase"]
    if last_day and day < last_day:
        raise CorporateActionError("corporate ledger cannot move backwards")
    if day == last_day:
        if phase == last_phase or (phase == "BEFORE_OPEN" and last_phase == "AFTER_CLOSE"):
            return updated, []
    elif last_phase == "BEFORE_OPEN":
        raise CorporateActionError("previous session close was not processed")
    if phase == "AFTER_CLOSE" and not (day == last_day and last_phase == "BEFORE_OPEN") and day != ledger["start_date"]:
        raise CorporateActionError("session open must be processed before close")
    result = []
    for action in actions:
        record = ledger["actions"][action["id"]]
        if record["status"] == "PRE_ACCOUNT_NO_ENTITLEMENT":
            continue
        if not record["recorded"] and action["record_date"] < day:
            raise CorporateActionError("record-date close was missed; cannot reconstruct entitlements")
        if phase == "AFTER_CLOSE" and action["record_date"] == day and not record["recorded"]:
            quantity, lots = _position_snapshot(updated, action["symbol"], day)
            record.update(recorded=True, quantity=quantity, lots=lots, status="RECORDED")
            _append(ledger, result, action, "CORPORATE_RECORD_ENTITLEMENT", day, quantity=quantity)
        if phase == "BEFORE_OPEN":
            applied = record["accrued"] if action["kind"] == "CASH_DIVIDEND" else record["split_applied"]
            if action["ex_date"] < day and not applied:
                raise CorporateActionError("ex-date open was missed; cannot backdate corporate accounting")
            if action["ex_date"] == day and not applied:
                if not record["recorded"]:
                    raise CorporateActionError("missing verified record-date entitlement")
                if action["kind"] == "CASH_DIVIDEND":
                    _accrue(updated, ledger, result, action, record, day)
                else:
                    _apply_split(updated, ledger, result, action, record, day)
        if action["kind"] == "CASH_DIVIDEND" and record["accrued"] and not record["paid"]:
            if action["pay_date"] < day or (phase == "AFTER_CLOSE" and action["pay_date"] == day):
                _pay(updated, ledger, result, action, record, day)
    ledger["last_day"], ledger["last_phase"] = day, phase
    return updated, result


def apply_before_open(state, day, events, execution_mode="none"):
    """Apply effective splits/ex-dividend receivables before any trade fills."""
    return _transition(state, day, events, execution_mode, "BEFORE_OPEN")


def apply_after_close(state, day, events, execution_mode="none"):
    """Lock closing holdings and credit same-day payments after all fills."""
    return _transition(state, day, events, execution_mode, "AFTER_CLOSE")


def receivable_value(state):
    """Receivables count toward NAV, never toward tradeable cash."""
    ledger = state.get("corporate_ledger")
    if ledger is None:
        return 0.0
    if ledger.get("version") != VERSION or ledger.get("execution_mode") != "none" or state.get("execution_adjust_mode", "none") != "none":
        raise CorporateActionError("unknown corporate ledger version")
    return float(sum((_decimal(v, "receivable") for v in ledger["receivables"].values()), Decimal(0)))


def split_adjusted_reference(previous_close, symbol, day, events, execution_mode="none"):
    """Ex-date reference for the engine's simplified opening limit guard.

    Despite the historical function name, handles cash ex-dividend references
    too. The result is a model reference, not an exchange-provided limit price.
    """
    actions = validate_actions(events, execution_mode)
    value = _decimal(previous_close, "previous_close", positive=True)
    _date(day, "day")
    for action in actions:
        if action["symbol"] == symbol and action["ex_date"] == day:
            if action["kind"] == "SPLIT":
                value = value * action["ratio_denominator"] / action["ratio_numerator"]
            else:
                value -= Decimal(action["cash_per_share_gross"])
    if value <= 0:
        raise CorporateActionError("nonpositive theoretical ex-action reference")
    return float(value)
