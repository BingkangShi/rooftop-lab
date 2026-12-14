"""Post-run, input-bound execution reconciliation; no I/O or source promotion.

The practical reviewer replays the frozen policy through the shared kernel and
independently reconciles recorded fills, lots, cash, costs and closing NAV.
Replaying that kernel is NOT an independent execution engine or broker-fill
verification. Existing ETF corporate accounting is reused only for supplied
terms; completeness/authenticity of those terms remains an upstream gate.
"""
from __future__ import annotations

from collections import defaultdict
import copy
from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
from hashlib import sha256
import json
import math
import re

from . import etf_corporate_ledger as corporate
from . import subjective_protocol as protocol
from . import stock_cash_dividend_ledger as stock_cash
from . import stock_dividend_tax as stock_tax
from .subjective_execution import ExecutionAdapter

VERSION = "subjective-postrun-execution-audit-2"
_CORE = ("kind", "phase", "style", "frozen_execution_model", "metrics", "curve", "trades", "events", "state", "scoring_decisions")


class ExecutionAuditError(ValueError):
    pass


def digest(value):
    try:
        return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                 separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    except (ValueError, TypeError, RecursionError):
        raise ExecutionAuditError("FINITE_EXECUTION_AUDIT_JSON_REQUIRED") from None


def _require(condition, code):
    if not condition:
        raise ExecutionAuditError(code)


def _number(value):
    _require(type(value) in (int, float) and math.isfinite(value), "FINITE_RECONCILIATION_NUMBER_REQUIRED")
    return float(value)


def _equal(actual, expected, code):
    _require(math.isclose(_number(actual), _number(expected), rel_tol=1e-12, abs_tol=1e-8), code)


def execution_binding(phase, inputs, result):
    """Hashes describe the actual inputs/result, independent of review claims."""
    _require(phase in ("training", "validation") and isinstance(inputs, dict) and isinstance(result, dict), "AUDIT_PHASE_INPUT_REQUIRED")
    frozen = result.get("frozen_execution_model", {})
    _require(result.get("phase") == phase and result.get("style") == frozen.get("style"), "AUDIT_RESULT_PHASE_STYLE_MISMATCH")
    _require(frozen.get("sha256") == digest({k: v for k, v in frozen.items() if k != "sha256"}), "AUDIT_FROZEN_MODEL_HASH_MISMATCH")
    _require(frozen.get("protocol_sha256") == protocol.freeze_protocol()["sha256"], "AUDIT_FIXED_PROTOCOL_REQUIRED")
    stock_bundle = stock_cash.dataset_bundle(inputs["dataset"])
    if stock_bundle is not None:
        _require(frozen.get("stock_dividend_policy_sha256") == stock_bundle["policy"]["sha256"],
                 "STOCK_POLICY_NOT_BOUND_TO_FROZEN_EXECUTION_MODEL")
    return {"phase": phase, "style": frozen["style"], "protocol_sha256": frozen["protocol_sha256"],
            "model_sha256": frozen["sha256"], "phase_input_sha256": digest(inputs),
            "rules_sha256": digest(inputs["rules_by_date"]),
            "backtest_core_sha256": digest({key: result[key] for key in _CORE}),
            "nav_sha256": digest(result["curve"]), "trades_sha256": digest(result["trades"]),
            "state_sha256": digest(result["state"]),
            "stock_bundle_sha256": digest(stock_bundle) if stock_bundle is not None else None,
            "stock_dividend_policy_sha256": stock_bundle["policy"]["sha256"] if stock_bundle is not None else None,
            "stock_ledger_sha256": digest(result["state"].get(stock_cash.KEY)) if stock_bundle is not None else None}


def validate_execution_review(review, phase, inputs, result):
    """Authenticate binding/self-hash, not the reviewer's external authority."""
    expected = execution_binding(phase, inputs, result)
    _require(isinstance(review, dict) and review.get("kind") == "POSTRUN_EXECUTION_REVIEW"
             and review.get("version") == VERSION, "POSTRUN_EXECUTION_REVIEW_REQUIRED")
    _require(all(review.get(key) == value for key, value in expected.items()), "POSTRUN_EXECUTION_BINDING_MISMATCH")
    _require(review.get("sha256") == digest({k: v for k, v in review.items() if k != "sha256"}), "POSTRUN_REVIEW_HASH_MISMATCH")
    _require(isinstance(review.get("source_refs"), list) and bool(review["source_refs"])
             and all(isinstance(ref, str) and ref.strip() for ref in review["source_refs"]), "POSTRUN_REVIEW_SOURCES_REQUIRED")
    _require(review.get("status") in ("VERIFIED", "INCOMPLETE")
             and review.get("complete") is (review["status"] == "VERIFIED"), "POSTRUN_REVIEW_STATUS_MISMATCH")
    if review["complete"]:
        _require(all(review.get(key) is True for key in ("local_reconciliation_pass", "deterministic_replay_match",
                     "next_tradable_open", "t_plus_one", "instrument_rules_verified", "signal_only_derivatives",
                     "fills_reconciled", "calendar_bound")), "POSTRUN_REVIEW_FACTS_INCOMPLETE")
        rules_reviewed, calendar_bound = _source_gates(phase, inputs, result, expected["rules_sha256"])
        _require(rules_reviewed and calendar_bound, "POSTRUN_REVIEW_CANNOT_UPGRADE_MISSING_RULE_OR_CALENDAR_EVIDENCE")
        if expected["stock_bundle_sha256"] is not None:
            _require(review.get("stock_cash_dividend_reconciled") is True and _stock_sources_bound(phase, inputs),
                     "STOCK_CORPORATE_EVIDENCE_NOT_BOUND")
    window = protocol.contract()[phase]
    _require(review.get("coverage_start") == window["start"] and review.get("coverage_end") == window["end"], "POSTRUN_REVIEW_WINDOW_MISMATCH")
    return copy.deepcopy(review)


def _reviewed(item, start, end):
    try:
        return (isinstance(item, dict) and item.get("status") == "VERIFIED" and item.get("complete") is True
                and isinstance(item.get("sha256"), str) and bool(re.fullmatch("[0-9a-f]{64}", item["sha256"]))
                and isinstance(item.get("source_refs"), list) and bool(item["source_refs"])
                and all(isinstance(ref, str) and ref.strip() for ref in item["source_refs"])
                and date.fromisoformat(item["coverage_start"]).isoformat() == item["coverage_start"]
                and date.fromisoformat(item["coverage_end"]).isoformat() == item["coverage_end"]
                and item["coverage_start"] <= start and item["coverage_end"] >= end)
    except (TypeError, ValueError, KeyError):
        return False


def _source_gates(phase, inputs, result, rules_digest):
    evidence = inputs.get("evidence") or {}
    window = protocol.contract()[phase]
    rules = evidence.get("execution_rules")
    reviewed = _reviewed(rules, window["start"], window["end"]) and rules.get("rules_sha256") == rules_digest
    calendar = evidence.get("calendar")
    key = phase + "_sessions"
    sessions = calendar.get(key) if isinstance(calendar, dict) else None
    bound = (_reviewed(calendar, window["start"], window["end"])
        and isinstance(sessions, list) and sessions == [row["date"] for row in result["curve"]]
        and calendar.get(key + "_sha256") == digest(sessions)
        and calendar.get(key + "_independently_reviewed") is True
        and (phase != "validation" or sessions[-1] == protocol.VALIDATION_END))
    return bool(reviewed), bool(bound)


def _stock_sources_bound(phase, inputs):
    bundle = inputs["dataset"].get("stock_cash_dividend_bundle")
    if bundle is None:
        return True
    item = (inputs.get("evidence") or {}).get("corporate_actions")
    window = protocol.contract()[phase]
    return bool(_reviewed(item, window["start"], window["end"])
        and item.get("all_held_assets_covered") is True
        and item.get("stock_bundle_sha256") == digest(bundle)
        and item.get("stock_dividend_policy_sha256") == bundle["policy"]["sha256"])


class _StockArithmetic:
    """Independent net-position/tax/cash shadow book, not wrapper transitions.

    Input schema validators are reused; monetary transitions, FIFO allocations,
    rounding, cash timing and final-book checks are calculated here separately.
    Ambiguous natural anniversaries require an input review reference present
    in the corporate-action evidence citations; a rate is never invented here.
    """
    cent = Decimal(".01")

    def __init__(self, bundle, dates, evidence):
        stock_cash.validate_bundle(bundle)
        validated = stock_tax.register_cash_dividends(stock_tax.initialize_tax_ledger("AUDIT",
            sorted(set(dates + [e["record_date"] for e in bundle["events"]])), scope=stock_tax.SCOPE), bundle["events"])
        self.bundle, self.dates = bundle, dates
        self.review_refs = set((evidence or {}).get("corporate_actions", {}).get("source_refs", []))
        self.policy_ref = "SIMULATION_CONVENTION:" + bundle["policy"]["sha256"]
        self.events = {key: copy.deepcopy(value) for key, value in validated["events"].items()
                       if dates[0] <= value["terms"]["record_date"] <= dates[-1]}
        self.excluded = [e["event_id"] for e in bundle["events"] if e["event_id"] not in self.events]
        self.lots, self.assessments = {}, {}
        self.receipts, self.payments, self.days = {}, {}, []
        self.entries = []
        self.settle(dates[0], {})

    @classmethod
    def money(cls, value):
        return format(Decimal(value).quantize(cls.cent, rounding=ROUND_HALF_UP), ".2f")

    def totals(self, day):
        values = {"gross_received": sum((Decimal(e["gross_paid"]) for e in self.events.values()), Decimal(0)),
            "tax_assessed": sum((Decimal(a["amount"]) for a in self.assessments.values()), Decimal(0)),
            "tax_paid": sum((Decimal(a["paid"]) for a in self.assessments.values()), Decimal(0)),
            "receivables": sum((Decimal(e["gross_entitled"]) - Decimal(e["gross_paid"]) for e in self.events.values()
                               if e["recorded"] and e["terms"]["ex_date"] <= day), Decimal(0))}
        values["tax_payable"] = values["tax_assessed"] - values["tax_paid"]
        return values

    def rate(self, lot, day):
        acquired, disposed = date.fromisoformat(lot["acquired_date"]), date.fromisoformat(day)
        try: month = date(acquired.year + (acquired.month == 12), acquired.month % 12 + 1, acquired.day)
        except ValueError: month = None
        try: year = date(acquired.year + 1, acquired.month, acquired.day)
        except ValueError: year = None
        calculated = (Decimal(".2") if month is not None and disposed <= month else
                      Decimal(0) if year is not None and disposed > year else
                      Decimal(".1") if month is not None and year is not None else None)
        review = self.bundle.get("rate_reviews_by_date", {}).get(day, {}).get(lot["lot_id"])
        if review is not None:
            _require(set(review) == {"acquired_date", "disposal_date", "rate", "review_ref"}
                     and review["acquired_date"] == lot["acquired_date"] and review["disposal_date"] == day
                     and review["review_ref"] in self.review_refs,
                     "STOCK_RATE_REVIEW_DATE_OR_SOURCE_NOT_BOUND")
            supplied = Decimal(review["rate"])
            _require(supplied in (Decimal(0), Decimal(".1"), Decimal(".2")), "STOCK_RATE_OUTSIDE_SUPPORTED_BRACKETS")
            _require(calculated is None or calculated == supplied, "STOCK_REVIEW_CANNOT_LOWER_KNOWN_RATE")
            calculated = supplied
        _require(calculated is not None, "STOCK_AMBIGUOUS_ANNIVERSARY_REQUIRES_LINKED_REVIEW")
        return format(calculated, ".2f"), review

    def closing(self, state):
        return {qualified: state["positions"][symbol]["quantity"] for symbol, qualified in self.bundle["security_ids"].items()
                if state["positions"].get(symbol, {}).get("quantity", 0)}

    def settle(self, day, closing):
        _require(len(self.days) < len(self.dates) and self.dates[len(self.days)] == day, "STOCK_SHADOW_DATE_SEQUENCE")
        groups = {}
        for symbol in sorted(set(self.lots) | set(closing)):
            lots = self.lots.setdefault(symbol, [])
            delta = closing.get(symbol, 0) - sum(lot["quantity"] for lot in lots)
            if delta > 0:
                lots.append({"lot_id": symbol + ":" + day, "acquired_date": day, "quantity": delta, "event_ids": []})
            remaining = max(0, -delta)
            for lot in lots:
                sold = min(remaining, lot["quantity"])
                if not sold: continue
                if lot["event_ids"]:
                    rate, review = self.rate(lot, day)
                    for event_id in lot["event_ids"]:
                        key = digest([event_id, day, rate])
                        group = groups.setdefault(key, {"assessment_id": key, "event_id": event_id, "symbol": symbol,
                            "disposal_date": day, "rate": rate, "allocations": []})
                        exact = Decimal(self.events[event_id]["terms"]["cash_per_share_gross"]) * sold * Decimal(rate)
                        group["allocations"].append({"lot_id": lot["lot_id"], "acquired_date": lot["acquired_date"],
                            "quantity": sold, "exact_tax": format(exact, "f"), "rate_review": copy.deepcopy(review)})
                lot["quantity"] -= sold; remaining -= sold
            self.lots[symbol] = [lot for lot in lots if lot["quantity"]]
        for key, group in groups.items():
            exacts = [Decimal(item["exact_tax"]) for item in group["allocations"]]
            exact = sum(exacts, Decimal(0)); amount = self.money(exact)
            review = {"amount": amount, "review_ref": self.policy_ref} if any(v != v.quantize(self.cent) for v in exacts) else None
            group.update(exact_tax=format(exact, "f"), amount=amount, paid="0.00", amount_review=review,
                assessment_basis="EVENT_DISPOSAL_DAY_RATE_WITH_LOT_EVIDENCE",
                simulation_rounding_error=format(Decimal(amount) - exact, "f"))
            _require(key not in self.assessments, "STOCK_DUPLICATE_ASSESSMENT")
            self.assessments[key] = group
        for event_id, event in self.events.items():
            if event["terms"]["record_date"] == day:
                event["recorded"] = True
                lots = self.lots.get(event["terms"]["symbol"], [])
                event["record_quantity"] = sum(lot["quantity"] for lot in lots)
                exact = event["record_quantity"] * Decimal(event["terms"]["cash_per_share_gross"])
                amount = self.money(exact)
                event["gross_entitled"] = amount
                event["gross_amount_review"] = ({"amount": amount, "review_ref": self.policy_ref}
                                                if exact != exact.quantize(self.cent) else None)
                for lot in lots:
                    lot["event_ids"].append(event_id)
                    event["entitlements"].append({key: lot[key] for key in ("lot_id", "acquired_date", "quantity")})
            exact = event["record_quantity"] * Decimal(event["terms"]["cash_per_share_gross"])
            event["exact_gross_entitled"] = format(exact, "f")
            event["simulation_rounding_error"] = format(Decimal(event["gross_entitled"]) - exact, "f")
        self.days.append(day)

    def receive(self, state, day, opening):
        allocations = {key: self.money(Decimal(e["gross_entitled"]) - Decimal(e["gross_paid"]))
            for key, e in self.events.items() if e["recorded"] and
            (e["terms"]["pay_date"] < day if opening else e["terms"]["pay_date"] <= day)
            and Decimal(e["gross_entitled"]) > Decimal(e["gross_paid"])}
        if not allocations: return
        phase = "OPEN" if opening else "CLOSE"
        key = "SIM_GROSS:" + day + ":" + phase
        self.receipts[key] = {"payment_id": key, "date": day, "allocations": allocations, "review_ref": self.policy_ref}
        amount = sum(map(Decimal, allocations.values()), Decimal(0))
        for event, value in allocations.items(): self.events[event]["gross_paid"] = self.money(Decimal(self.events[event]["gross_paid"]) + Decimal(value))
        state["cash"] += float(amount)
        self.entries.append({"date": day, "kind": "MODELED_STOCK_DIVIDEND_RECEIPT", "phase": phase, "amount": self.money(amount),
            "allocations": allocations, "policy_sha256": self.bundle["policy"]["sha256"], "broker_verified": False})

    def before_open(self, state, day):
        self.receive(state, day, True)
        available = max(Decimal(0), Decimal(str(state["cash"])).quantize(self.cent, rounding=ROUND_FLOOR))
        allocations = {}
        for key, item in sorted(self.assessments.items(), key=lambda kv: (kv[1]["disposal_date"], kv[0])):
            amount = min(available, Decimal(item["amount"]) - Decimal(item["paid"]))
            if amount:
                allocations[key] = self.money(amount); available -= amount
                item["paid"] = self.money(Decimal(item["paid"]) + amount)
        if allocations:
            key = "SIM_TAX:" + day
            self.payments[key] = {"payment_id": key, "date": day, "allocations": allocations, "review_ref": self.policy_ref}
            amount = sum(map(Decimal, allocations.values()), Decimal(0)); state["cash"] -= float(amount)
            self.entries.append({"date": day, "kind": "MODELED_STOCK_DIVIDEND_TAX_PAYMENT", "phase": "OPEN", "amount": self.money(amount),
                "allocations": allocations, "policy_sha256": self.bundle["policy"]["sha256"], "broker_verified": False})
        reverse = {v: k for k, v in self.bundle["security_ids"].items()}
        for event in self.events.values():
            if event["recorded"] and event["terms"]["ex_date"] == day:
                position = state["positions"].get(reverse[event["terms"]["symbol"]])
                if position:
                    for field in ("cost", "peak"):
                        position[field] = max(0., position[field] - float(event["terms"]["cash_per_share_gross"]))

    def after_close(self, state, day):
        self.settle(day, self.closing(state))
        self.receive(state, day, False)
        amounts = {key: self.money(value) for key, value in self.totals(day).items()}
        amounts["undisposed_tax_amount"] = None if any(lot["event_ids"] for lots in self.lots.values() for lot in lots) else "0.00"
        self.entries.append({"date": day, "kind": "MODELED_STOCK_DIVIDEND_BALANCE", **amounts,
            "execution_ready": False, "policy_sha256": self.bundle["policy"]["sha256"], "broker_verified": False})

    def final_check(self, result):
        actual = result["state"].get(stock_cash.KEY, {})
        _require(actual.get("bundle_sha256") == digest(self.bundle) and actual.get("policy") == self.bundle["policy"], "STOCK_FINAL_POLICY_BINDING_MISMATCH")
        book = actual.get("tax", {})
        for field, value in (("lots", self.lots), ("events", self.events), ("assessments", self.assessments),
                             ("dividend_payments", self.receipts), ("tax_payments", self.payments)):
            _require(book.get(field) == value, "STOCK_FINAL_" + field.upper() + "_MISMATCH")
        _require(list(book.get("day_inputs", {})) == self.days and book.get("settlement_dates") == self.dates
                 and book.get("last_day") == self.days[-1] and actual.get("opened_day") == self.days[-1]
                 and actual.get("closed_day") == self.days[-1] and actual.get("excluded_event_ids") == self.excluded,
                 "STOCK_FINAL_DATE_OR_EXCLUDED_EVENT_MISMATCH")
        expected_events = [{"date": self.dates[0], "kind": "MODELED_STOCK_DIVIDEND_POLICY", "policy": self.bundle["policy"],
            "bundle_sha256": digest(self.bundle), "execution_ready": False, "legal_and_broker_verified": False}, *self.entries]
        observed_events = [row for row in result["events"] if row["kind"].startswith("MODELED_STOCK_DIVIDEND_")]
        _require(observed_events == expected_events, "STOCK_EVENT_JOURNAL_DUPLICATION_OR_AMOUNT_MISMATCH")


def _reconcile(inputs, result):
    dataset, curve, trades = inputs["dataset"], result["curve"], result["trades"]
    stock_bundle = stock_cash.dataset_bundle(dataset)
    _require(stock_bundle is not None or stock_cash.KEY not in result.get("state", {}), "STOCK_LEDGER_WITHOUT_INPUT_BUNDLE")
    frozen = result["frozen_execution_model"]
    phase = result["phase"]
    window = protocol.contract()[phase]
    calendar = dataset["calendar"]
    days = [d for d in calendar if window["start"] <= d <= window["end"]]
    _require(days and [row["date"] for row in curve] == days, "NAV_INPUT_SESSION_MISMATCH")
    _equal(frozen["initial_cash"], 30000., "AUDIT_INITIAL_CASH_MISMATCH")
    adapter = ExecutionAdapter(inputs["rules_by_date"], warmup_sessions=frozen["warmup_sessions"])
    adapter.validate_period(dataset, days)
    adapter.validate_corporate_bundle(dataset)
    by_day = defaultdict(list)
    _require([t["trade_date"] for t in trades] == sorted(t["trade_date"] for t in trades), "TRADE_DATE_ORDER_MISMATCH")
    for sequence, trade in enumerate(trades, 1):
        _require(trade.get("seq") == sequence and trade["trade_date"] in days, "TRADE_SEQUENCE_OR_DATE_MISMATCH")
        by_day[trade["trade_date"]].append(trade)
    state = {"cash": 30000., "positions": {}}
    prior = calendar[calendar.index(days[0]) - 1]
    stock = _StockArithmetic(stock_bundle, [prior] + days, inputs.get("evidence")) if stock_bundle is not None else None
    bundle = dataset.get("corporate_action_bundle")
    if bundle is not None:
        _require(dataset.get("metadata", {}).get("requested_execution_mode") == "verified_none", "CORPORATE_EXECUTION_MODE_MISMATCH")
        state = corporate.initialize_ledger(state, prior, bundle["events"])
        state, _ = corporate.apply_after_close(state, prior, bundle["events"])
    totals = {"commission": 0., "tax": 0., "transfer_fee": 0., "slippage_cost": 0.}
    peak = 30000.
    for record in curve:
        day = record["date"]
        if bundle is not None:
            state, _ = corporate.apply_before_open(state, day, bundle["events"])
        if stock is not None:
            stock.before_open(state, day)
        quote = lambda symbol: dataset["series"][symbol][day]
        for symbol in state["positions"]:
            adapter._bar(quote(symbol), symbol, day)
        pre_equity = state["cash"] + corporate.receivable_value(state) + sum(
            position["quantity"] * quote(symbol)["open"] for symbol, position in state["positions"].items())
        if stock is not None:
            balance = stock.totals(day)
            pre_equity += float(balance["receivables"] - balance["tax_payable"])
        bought = False
        for trade in by_day[day]:
            symbol, side, quantity = trade["symbol"], trade["side"], trade["quantity"]
            _require(side in ("BUY", "SELL") and type(quantity) is int and quantity > 0, "INVALID_TRADE_SIDE_OR_QUANTITY")
            _require(trade["signal_date"] in calendar and trade["signal_date"] < day, "FILL_WITHOUT_PRIOR_CLOSE_SIGNAL")
            _require(not (bought and side == "SELL"), "SELL_AFTER_BUY_SAME_SESSION")
            bought |= side == "BUY"
            rule = adapter.rule(symbol, day)
            bar = adapter._bar(quote(symbol), symbol, day)
            _require(rule["listed"] and not rule["suspended"] and bar["volume"] > 0 and bar["amount"] > 0, "FILL_WITHOUT_LISTED_ACTIVE_DAILY_TRADING")
            opened = bar["open"]
            _require(rule["no_price_limit"] or rule["limit_down"] <= opened <= rule["limit_up"], "OPEN_OUTSIDE_VERIFIED_LIMITS")
            _require(rule["no_price_limit"] or not (side == "BUY" and opened >= rule["limit_up"])
                     and not (side == "SELL" and opened <= rule["limit_down"]), "FILL_AT_BLOCKED_PRICE_LIMIT")
            adverse = Decimal(str(opened)) * (Decimal(1) + (1 if side == "BUY" else -1) * Decimal(str(rule["slippage_bps"])) / 10000)
            tick = Decimal(str(rule["tick_size"]))
            price = float((adverse / tick).to_integral_value(rounding=ROUND_CEILING if side == "BUY" else ROUND_FLOOR) * tick)
            _require(price > 0 and (rule["no_price_limit"] or rule["limit_down"] <= price <= rule["limit_up"]), "SLIPPED_FILL_OUTSIDE_LIMITS")
            _equal(trade["reference_price"], opened, "FILL_REFERENCE_NOT_OPEN")
            _equal(trade["fill_price"], price, "FILL_TICK_OR_SLIPPAGE_MISMATCH")
            _require(trade.get("execution_rule") == rule, "TRADE_DATED_RULE_MISMATCH")
            notional = quantity * price
            fees = {"commission": notional * .0001, "tax": notional * rule[side.lower() + "_tax_rate"],
                    "transfer_fee": notional * rule[side.lower() + "_transfer_rate"],
                    "slippage_cost": quantity * abs(price - opened)}
            for name, value in fees.items():
                _equal(trade[name], value, "TRADE_FEE_OR_SLIPPAGE_MISMATCH")
                totals[name] += value
            total_fees = fees["commission"] + fees["tax"] + fees["transfer_fee"]
            _equal(trade["total_fees"], total_fees, "TOTAL_TRADE_FEES_MISMATCH")
            position = state["positions"].get(symbol, {"quantity": 0, "cost": 0., "peak": 0., "lots": []})
            if side == "BUY":
                _require(quantity >= rule["minimum_buy"] and (quantity - rule["minimum_buy"]) % rule["buy_step"] == 0, "INVALID_BUY_LOT")
                held = sum(p["quantity"] * quote(s)["open"] for s, p in state["positions"].items())
                maximum = min(state["cash"], max(0., pre_equity * frozen["risk"]["max_exposure"] - held),
                              max(0., pre_equity * frozen["risk"]["max_position"] - position["quantity"] * opened))
                if stock is not None:
                    projected = copy.deepcopy(stock)
                    closing = stock.closing(state)
                    identity = stock.bundle["security_ids"].get(symbol)
                    if identity is not None:
                        closing[identity] = closing.get(identity, 0) + quantity
                    projected.settle(day, closing)
                    balance = projected.totals(day)
                    new_tax = balance["tax_assessed"] - stock.totals(day)["tax_assessed"]
                    adjusted = pre_equity - float(new_tax)
                    maximum = min(maximum, state["cash"] - float(balance["tax_payable"]),
                        max(0., adjusted * frozen["risk"]["max_exposure"] - held),
                        max(0., adjusted * frozen["risk"]["max_position"] - position["quantity"] * opened))
                _require(notional + total_fees <= maximum + 1e-8, "BUY_EXCEEDS_CASH_OR_RISK_BUDGET")
                position["cost"] = (position["cost"] * position["quantity"] + notional + total_fees) / (position["quantity"] + quantity)
                position["quantity"] += quantity
                position["peak"] = max(position["peak"], price)
                position["lots"].append({"date": day, "quantity": quantity})
                state["positions"][symbol] = position
                state["cash"] -= notional + total_fees
            else:
                _require(quantity <= position["quantity"] and (quantity == position["quantity"] and rule["sell_odd_lot"]
                         or quantity % rule["sell_step"] == 0), "INVALID_SELL_QUANTITY_OR_LOT")
                available = sum(lot["quantity"] for lot in position["lots"] if lot["date"] < day and lot.get("available_date", day) <= day)
                _require(quantity <= available, "T_PLUS_ONE_OR_AVAILABLE_LOT_VIOLATION")
                left = quantity
                for lot in position["lots"]:
                    if lot["date"] < day and lot.get("available_date", day) <= day:
                        sold = min(left, lot["quantity"]); lot["quantity"] -= sold; left -= sold
                position["lots"] = [lot for lot in position["lots"] if lot["quantity"]]
                position["quantity"] -= quantity
                if not position["quantity"]:
                    state["positions"].pop(symbol, None)
                state["cash"] += notional - total_fees
            _require(state["cash"] >= -1e-8, "NEGATIVE_RECONCILED_CASH")
            _equal(trade["cash_after"], state["cash"], "TRADE_CASH_RECONCILIATION_MISMATCH")
        if bundle is not None:
            state, _ = corporate.apply_after_close(state, day, bundle["events"])
        if stock is not None:
            stock.after_close(state, day)
        invested = sum(p["quantity"] * quote(s)["close"] for s, p in state["positions"].items())
        receivables = corporate.receivable_value(state)
        equity = state["cash"] + receivables + invested
        if stock is not None:
            balance = stock.totals(day)
            equity += float(balance["receivables"] - balance["tax_payable"])
            _equal(record.get("stock_dividend_receivables"), float(balance["receivables"]), "STOCK_DAILY_RECEIVABLE_MISMATCH")
            _equal(record.get("stock_dividend_tax_payable"), float(balance["tax_payable"]), "STOCK_DAILY_TAX_PAYABLE_MISMATCH")
        peak = max(peak, equity)
        for field, value in (("cash", state["cash"]), ("receivables", receivables), ("equity", equity),
                             ("value", equity), ("exposure", invested / equity if equity > 0 else 0),
                             ("drawdown", equity / peak - 1)):
            _equal(record[field], value, "DAILY_CASH_POSITION_OR_NAV_MISMATCH")
        _require(record["positions"] == {s: p["quantity"] for s, p in state["positions"].items()}, "DAILY_POSITION_QUANTITY_MISMATCH")
        for symbol, position in state["positions"].items():
            position["peak"] = max(position["peak"], quote(symbol)["close"])
    final = result["state"]
    _equal(final["cash"], state["cash"], "FINAL_STATE_CASH_MISMATCH")
    _require(set(final["positions"]) == set(state["positions"]), "FINAL_STATE_POSITION_MISMATCH")
    for symbol, position in state["positions"].items():
        actual = final["positions"][symbol]
        _require(actual["quantity"] == position["quantity"] and actual["lots"] == position["lots"], "FINAL_LOT_RECONCILIATION_MISMATCH")
        for field in ("cost", "peak"):
            _equal(actual[field], position[field], "FINAL_POSITION_COST_OR_PEAK_MISMATCH")
    if bundle is not None:
        _require(final.get("corporate_ledger") == state["corporate_ledger"], "CORPORATE_LEDGER_RECONCILIATION_MISMATCH")
    if stock is not None:
        stock.final_check(result)
        balance = stock.totals(days[-1])
        for name, amount in balance.items():
            _equal(result["metrics"].get("stock_dividend_" + name), float(amount), "STOCK_DIVIDEND_METRIC_MISMATCH")
        _require(result["metrics"].get("stock_dividend_policy_sha256") == stock_bundle["policy"]["sha256"]
                 and result["metrics"].get("stock_dividend_legal_and_broker_verified") is False,
                 "STOCK_METRIC_POLICY_OR_SOURCE_PROMOTION")
        _equal(result["metrics"]["cost_to_initial_cash"], (sum(totals.values()) + float(balance["tax_assessed"])) / 30000.,
               "STOCK_TAX_EXPENSE_DOUBLE_COUNTED_OR_OMITTED")
    for field, value in (("commission_total", totals["commission"]), ("tax_total", totals["tax"]),
                         ("transfer_fee_total", totals["transfer_fee"]), ("slippage_total", totals["slippage_cost"]),
                         ("final_equity", equity), ("initial_cash", 30000.)):
        _equal(result["metrics"][field], value, "METRICS_EXECUTION_TOTAL_MISMATCH")
    return {"sessions": len(curve), "trades": len(trades), "closing_cash": state["cash"], "closing_equity": equity,
            "stock_cash_dividend_reconciled": stock is not None,
            "stock_assessments": len(stock.assessments) if stock else 0,
            "stock_gross_receipts": len(stock.receipts) if stock else 0,
            "stock_tax_payments": len(stock.payments) if stock else 0}


def audit_execution(phase, phase_inputs, backtest):
    """Practical ``review_execution`` callback; no prior model-proof hash needed.

    evidence.execution_rules must be VERIFIED/complete, date-covered and
    source-linked, with rules_sha256 binding the complete rules_by_date map.
    The independently reviewed calendar uses protocol's phase_sessions fields.
    Missing either makes this review INCOMPLETE even when all arithmetic and
    deterministic replay checks pass. Other evidence categories are untouched.
    """
    binding = execution_binding(phase, phase_inputs, backtest)
    checks = _reconcile(phase_inputs, backtest)
    # Lazy import prevents a module cycle; run_frozen_backtest has no review
    # callback and performs neither persistence nor model fitting.
    from .subjective_research import run_frozen_backtest
    frozen = backtest["frozen_execution_model"]
    replay = run_frozen_backtest(phase_inputs["dataset"], phase_inputs["observations"], phase_inputs["candidates_by_date"],
        phase_inputs["rules_by_date"], frozen["factor_model"], frozen["style"], phase,
        portfolio_config=frozen["portfolio_config"], warmup_sessions=frozen["warmup_sessions"],
        frozen_execution_model=frozen, evidence=phase_inputs.get("evidence"),
        matured_lifecycle_by_date=phase_inputs.get("matured_lifecycle_by_date"))
    _require(execution_binding(phase, phase_inputs, replay)["backtest_core_sha256"] == binding["backtest_core_sha256"], "FROZEN_ENGINE_REPLAY_MISMATCH")
    evidence = phase_inputs.get("evidence") or {}
    window = protocol.contract()[phase]
    rules = evidence.get("execution_rules")
    calendar = evidence.get("calendar")
    rules_reviewed, calendar_bound = _source_gates(phase, phase_inputs, backtest, binding["rules_sha256"])
    stock_sources = _stock_sources_bound(phase, phase_inputs)
    approved = bool(rules_reviewed and calendar_bound and stock_sources)
    references = ["sha256:phase-input:" + binding["phase_input_sha256"], "sha256:backtest-core:" + binding["backtest_core_sha256"]]
    for item in (rules, calendar, evidence.get("corporate_actions") if binding["stock_bundle_sha256"] is not None else None):
        if isinstance(item, dict) and isinstance(item.get("source_refs"), list):
            references.extend(ref for ref in item["source_refs"] if isinstance(ref, str) and ref.strip())
    review = {"kind": "POSTRUN_EXECUTION_REVIEW", "version": VERSION, **binding,
        "status": "VERIFIED" if approved else "INCOMPLETE", "complete": approved,
        "coverage_start": window["start"], "coverage_end": window["end"], "source_refs": sorted(set(references)),
        "local_reconciliation_pass": True, "deterministic_replay_match": True,
        "next_tradable_open": True, "t_plus_one": True, "signal_only_derivatives": True, "fills_reconciled": True,
        "instrument_rules_verified": bool(rules_reviewed), "calendar_bound": bool(calendar_bound), "checks": checks,
        "stock_cash_dividend_reconciled": checks["stock_cash_dividend_reconciled"],
        "stock_corporate_evidence_bound": stock_sources if binding["stock_bundle_sha256"] is not None else None,
        "synthetic_or_unverified_input": backtest["synthetic_or_unverified_input"],
        "upstream_evidence_upgraded": False, "prior_execution_evidence_sha256": digest(evidence.get("execution")),
        "limitations": ["Shared-engine replay is not an independent execution engine or broker-fill authentication.",
            "Rule/calendar review is caller-attested; external source authentication remains required.",
            "Market/PIT/cost/corporate-action/suitability evidence is neither supplied nor upgraded here.",
            "Stock cash timing and rounding are frozen simulation conventions, not proof of legal/broker cash processing.",
            "Daily volume is not proof of sufficient opening liquidity; supplied corporate terms may be incomplete."]}
    review["sha256"] = digest(review)
    return validate_execution_review(review, phase, phase_inputs, backtest)
