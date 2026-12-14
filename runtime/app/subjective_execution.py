"""Pure instrument/date execution policy for the existing etf_lab state machine.

This is not another simulator or an evidence-verification service. Rules are
explicit caller inputs; no market rule is inferred from a code prefix. Only CN
EQUITY/ETF cash securities are implemented. Bonds need clean/dirty valuation,
accrual and cash-flow accounting, and are deliberately rejected here.
"""
from __future__ import annotations

import copy
import math
from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR

from . import stock_cash_dividend_ledger as stock_cash_ledger


class ExecutionRuleError(ValueError):
    pass


def _number(value, name, *, positive=False):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or value < 0 or (positive and value <= 0)):
        raise ExecutionRuleError("INVALID_" + name.upper())
    return float(value)


def _integer(value, name):
    if type(value) is not int or value <= 0:
        raise ExecutionRuleError("INVALID_" + name.upper())
    return value


class ExecutionAdapter:
    """Explicit ``rules_by_date[day][symbol]``; never carries rules forward.

    Required fields: asset_type (EQUITY/ETF), market (CN), listed, suspended, tick_size,
    minimum_buy, buy_step, sell_step, sell_odd_lot, no_price_limit, limit_up,
    limit_down, buy_tax_rate, sell_tax_rate, buy_transfer_rate,
    sell_transfer_rate, slippage_bps. ``sell_odd_lot`` permits a whole-position
    exit, not arbitrary partial odd-lot sells. All new buys remain T+1.

    Source references/verification may accompany a rule but this class does
    not authenticate them. Missing/unverified corporate actions, stock dividend
    holding-period tax and rights subscriptions remain explicit evidence gaps.
    """
    version = "subjective-execution-1"

    def __init__(self, rules_by_date, *, warmup_sessions=120):
        if not isinstance(rules_by_date, dict):
            raise ExecutionRuleError("DATED_RULES_REQUIRED")
        if type(warmup_sessions) is not int or warmup_sessions < 0:
            raise ExecutionRuleError("INVALID_WARMUP_SESSIONS")
        self._rules = copy.deepcopy(rules_by_date)
        self.warmup_sessions = warmup_sessions

    @property
    def costs(self):
        # Taxes, transfer fees and slippage belong to the dated instrument rule.
        return {"commission_rate": .0001, "minimum_commission": 0.,
                "slippage_bps": 0., "sell_stamp_tax_rate": 0.}

    def validate_costs(self, costs):
        if costs != self.costs:
            raise ExecutionRuleError("SUBJECTIVE_COSTS_REQUIRE_COMMISSION_0001_MIN_ZERO_AND_DATED_FEES")

    def rule(self, symbol, day):
        day_rules = self._rules.get(day)
        value = day_rules.get(symbol) if isinstance(day_rules, dict) else None
        if not isinstance(value, dict):
            raise ExecutionRuleError(f"UNKNOWN_RULE:{symbol}:{day}")
        rule = copy.deepcopy(value)
        if rule.get("asset_type") not in ("EQUITY", "ETF"):
            raise ExecutionRuleError(f"UNSUPPORTED_TRADING_ASSET:{symbol}:{rule.get('asset_type')}")
        if rule.get("market") != "CN":
            raise ExecutionRuleError("ONLY_CN_CASH_SECURITIES_SUPPORTED")
        for key in ("listed", "suspended", "sell_odd_lot", "no_price_limit"):
            if type(rule.get(key)) is not bool:
                raise ExecutionRuleError("EXPLICIT_" + key.upper() + "_REQUIRED")
        for key in ("tick_size",):
            rule[key] = _number(rule.get(key), key, positive=True)
        for key in ("minimum_buy", "buy_step", "sell_step"):
            _integer(rule.get(key), key)
        for key in ("buy_tax_rate", "sell_tax_rate", "buy_transfer_rate", "sell_transfer_rate", "slippage_bps"):
            rule[key] = _number(rule.get(key), key)
            if rule[key] > (100 if key == "slippage_bps" else .1):
                raise ExecutionRuleError("EXCESSIVE_" + key.upper())
        if rule["no_price_limit"]:
            if "limit_up" not in rule or "limit_down" not in rule or rule["limit_up"] is not None or rule["limit_down"] is not None:
                raise ExecutionRuleError("NO_LIMIT_REQUIRES_EXPLICIT_NULL_BOUNDS")
        else:
            for key in ("limit_up", "limit_down"):
                rule[key] = _number(rule.get(key), key, positive=True)
                units = Decimal(str(rule[key])) / Decimal(str(rule["tick_size"]))
                if units != units.to_integral_value():
                    raise ExecutionRuleError("PRICE_LIMIT_NOT_ON_TICK")
            if rule["limit_down"] >= rule["limit_up"]:
                raise ExecutionRuleError("INVALID_ABSOLUTE_PRICE_LIMITS")
        return rule

    def symbols(self, dataset, day):
        if "symbols_by_date" in dataset:
            values = dataset["symbols_by_date"].get(day)
        else:
            values = dataset.get("symbols")
        if (not isinstance(values, (list, tuple))
                or any(not isinstance(s, str) or not s for s in values)
                or len(set(values)) != len(values)):
            raise ExecutionRuleError("EXPLICIT_DAILY_SYMBOLS_REQUIRED:" + day)
        return tuple(values)

    def validate_period(self, dataset, evaluation_dates):
        calendar = dataset.get("calendar")
        if not isinstance(calendar, list) or calendar != sorted(set(calendar)):
            raise ExecutionRuleError("ORDERED_UNIQUE_CALENDAR_REQUIRED")
        for day in calendar:
            if date.fromisoformat(day).isoformat() != day:
                raise ExecutionRuleError("CANONICAL_CALENDAR_DATE_REQUIRED")
        if not evaluation_dates or evaluation_dates[0] not in calendar or evaluation_dates[-1] not in calendar:
            raise ExecutionRuleError("EVALUATION_DATES_OUTSIDE_CALENDAR")
        start, end = calendar.index(evaluation_dates[0]), calendar.index(evaluation_dates[-1])
        if list(evaluation_dates) != calendar[start:end + 1] or start < 1:
            raise ExecutionRuleError("CONTIGUOUS_EVALUATION_SESSIONS_REQUIRED")
        if start <= self.warmup_sessions:
            raise ExecutionRuleError("INSUFFICIENT_EXPLICIT_WARMUP")
        self._price_basis(dataset)

    @staticmethod
    def _price_basis(dataset):
        if dataset.get("metadata", {}).get("execution_adjust_mode") != "none":
            raise ExecutionRuleError("SUBJECTIVE_EXECUTION_REQUIRES_UNADJUSTED_PRICES")

    @staticmethod
    def _bar(row, symbol, day):
        if not isinstance(row, dict):
            raise ExecutionRuleError(f"MISSING_PRICE:{symbol}:{day}")
        out = copy.deepcopy(row)
        for field in ("open", "high", "low", "close"):
            out[field] = _number(out.get(field), field, positive=True)
        for field in ("volume", "amount"):
            out[field] = _number(out.get(field), field)
        if not out["low"] <= min(out["open"], out["close"]) <= max(out["open"], out["close"]) <= out["high"]:
            raise ExecutionRuleError(f"INVALID_OHLC:{symbol}:{day}")
        if out.get("adjust_mode", "none") != "none":
            raise ExecutionRuleError("ADJUSTED_BAR_IN_CASH_EXECUTION")
        return out

    def prepare_day(self, state, dataset, day, previous):
        self._price_basis(dataset)
        if state.get("execution_adjust_mode", "none") != "none":
            raise ExecutionRuleError("ADJUSTED_ACCOUNT_STATE_CANNOT_RESUME_UNADJUSTED_EXECUTION")
        if previous >= day:
            raise ExecutionRuleError("PREVIOUS_SESSION_MUST_PRECEDE_TODAY")
        if state.get("subjective_last_day") is not None and state["subjective_last_day"] != previous:
            raise ExecutionRuleError("EXECUTION_SESSION_SKIPPED_OR_REPEATED")
        _number(state.get("cash"), "cash")
        for symbol, position in state["positions"].items():
            quantity = _integer(position.get("quantity"), "position_quantity")
            _number(position.get("cost"), "position_cost")
            _number(position.get("peak"), "position_peak")
            lots = position.get("lots")
            if not isinstance(lots, list):
                raise ExecutionRuleError("POSITION_LOTS_REQUIRED:" + symbol)
            lot_total = 0
            for lot in lots:
                lot_total += _integer(lot.get("quantity"), "lot_quantity")
                acquired = lot.get("date")
                available = lot.get("available_date", acquired)
                if (not isinstance(acquired, str) or not isinstance(available, str)
                        or date.fromisoformat(acquired).isoformat() != acquired
                        or date.fromisoformat(available).isoformat() != available
                        or acquired > day or available < acquired):
                    raise ExecutionRuleError("INVALID_LOT_DATES:" + symbol)
            if lot_total != quantity:
                raise ExecutionRuleError("POSITION_LOTS_DO_NOT_RECONCILE:" + symbol)
        weights = [_number(w, "pending_weight") for w in state["pending"].values()]
        if any(w > 1 for w in weights) or sum(weights) > 1 + 1e-12:
            raise ExecutionRuleError("LEVERAGED_PENDING_TARGETS_FORBIDDEN")
        if state.get("pending_active"):
            signal_day = state.get("pending_date")
            if (not isinstance(signal_day, str) or signal_day >= day
                    or date.fromisoformat(signal_day).isoformat() != signal_day):
                raise ExecutionRuleError("PENDING_SIGNAL_MUST_BE_CANONICAL_PRIOR_CLOSE")
        symbols = set(self.symbols(dataset, day)) | set(state["positions"]) | set(state["pending"])
        bars, rules, events = {}, {}, []
        for symbol in sorted(symbols):
            rules[symbol] = self.rule(symbol, day)
            row = dataset.get("series", {}).get(symbol, {}).get(day)
            if row is None:
                if symbol in state["positions"]:
                    raise ExecutionRuleError(f"MISSING_HELD_PRICE:{symbol}:{day}")
                events.append({"date": day, "kind": "MISSING_UNHELD_PRICE", "symbol": symbol})
                continue
            bars[symbol] = self._bar(row, symbol, day)
            rule = rules[symbol]
            if (rule["listed"] and not rule["suspended"] and not rule["no_price_limit"]
                    and not rule["limit_down"] <= bars[symbol]["open"] <= rule["limit_up"]):
                raise ExecutionRuleError("OPEN_OUTSIDE_OFFICIAL_LIMITS:" + symbol)
        return bars, rules, events

    def signal_features(self, dataset, day, features):
        if not isinstance(features, dict):
            raise ExecutionRuleError("DAILY_FEATURE_MAPPING_REQUIRED")
        allowed = {}
        for symbol in self.symbols(dataset, day):
            rule = self.rule(symbol, day)
            row = dataset.get("series", {}).get(symbol, {}).get(day)
            if rule["listed"] and not rule["suspended"] and row is not None and symbol in features:
                self._bar(row, symbol, day)
                allowed[symbol] = copy.deepcopy(features[symbol])
        return allowed

    def validate_targets(self, weights, day, features):
        if not isinstance(weights, dict):
            raise ExecutionRuleError("TARGET_WEIGHTS_MUST_BE_MAPPING")
        result = {}
        for symbol, weight in weights.items():
            rule = self.rule(symbol, day)
            value = _number(weight, "target_weight")
            if value > 1 or symbol not in features or not rule["listed"] or rule["suspended"]:
                raise ExecutionRuleError("INELIGIBLE_TARGET:" + symbol)
            if value:
                result[symbol] = value
        if sum(result.values()) > 1 + 1e-12:
            raise ExecutionRuleError("LEVERAGED_TARGETS_FORBIDDEN")
        return result

    @staticmethod
    def order_quantity(quantity, side, rule, position_quantity=0):
        quantity = max(0, math.floor(quantity))
        if side == "BUY":
            minimum, step = rule["minimum_buy"], rule["buy_step"]
            return 0 if quantity < minimum else minimum + (quantity - minimum) // step * step
        if rule["sell_odd_lot"] and quantity == position_quantity:
            return quantity
        return quantity // rule["sell_step"] * rule["sell_step"]

    @staticmethod
    def block_reason(symbol, side, bars, rules):
        rule = rules[symbol]
        if not rule["listed"]:
            return "NOT_LISTED"
        if rule["suspended"]:
            return "SUSPENDED"
        if symbol not in bars:
            return "MISSING_UNHELD_PRICE"
        if bars[symbol]['volume'] <= 0 or bars[symbol]['amount'] <= 0:
            return "NO_LIQUIDITY"
        opened = bars[symbol]["open"]
        if not rule["no_price_limit"]:
            if opened < rule["limit_down"] or opened > rule["limit_up"]:
                raise ExecutionRuleError("OPEN_OUTSIDE_OFFICIAL_LIMITS:" + symbol)
            if side == "BUY" and opened >= rule["limit_up"]:
                return "LIMIT_UP"
            if side == "SELL" and opened <= rule["limit_down"]:
                return "LIMIT_DOWN"
        return None

    @staticmethod
    def fill_price(opened, side, rule):
        value = Decimal(str(opened)) * (Decimal(1) + (Decimal(1) if side == "BUY" else Decimal(-1)) * Decimal(str(rule["slippage_bps"])) / Decimal(10000))
        tick = Decimal(str(rule["tick_size"]))
        rounded = (value / tick).to_integral_value(rounding=ROUND_CEILING if side == "BUY" else ROUND_FLOOR) * tick
        price = float(rounded)
        if price <= 0 or (not rule["no_price_limit"] and not rule["limit_down"] <= price <= rule["limit_up"]):
            return None
        return price

    @staticmethod
    def fees(notional, side, rule):
        commission = notional * .0001
        tax = notional * rule[side.lower() + "_tax_rate"]
        transfer = notional * rule[side.lower() + "_transfer_rate"]
        return {"commission": commission, "tax": tax, "transfer_fee": transfer,
                "total": commission + tax + transfer}

    def validate_corporate_bundle(self, dataset):
        # The ETF fixed-tax dividend ledger is not a stock holding-period tax
        # implementation. Do not book an equity dividend through it silently.
        for event in (dataset.get("corporate_action_bundle") or {}).get("events", []):
            symbol = event.get("symbol")
            kinds = {values[symbol].get("asset_type") for values in self._rules.values()
                     if isinstance(values, dict) and isinstance(values.get(symbol), dict)}
            if event.get("kind") == "CASH_DIVIDEND" and "EQUITY" in kinds:
                raise ExecutionRuleError("STOCK_DIVIDEND_HOLDING_PERIOD_TAX_NOT_IMPLEMENTED:" + symbol)
        stock_bundle = stock_cash_ledger.dataset_bundle(dataset)
        if stock_bundle is not None:
            identities = stock_bundle["security_ids"]
            kinds_by_symbol = {}
            for values in self._rules.values():
                for symbol, rule in values.items():
                    kinds_by_symbol.setdefault(symbol, set()).add(rule.get("asset_type"))
            for symbol in identities:
                if kinds_by_symbol.get(symbol) != {"EQUITY"}:
                    raise ExecutionRuleError("STOCK_CASH_REQUIRES_UNAMBIGUOUS_EQUITY_RULES:" + symbol)
            for symbol, kinds in kinds_by_symbol.items():
                if "EQUITY" in kinds and symbol not in identities:
                    raise ExecutionRuleError("STOCK_TAX_IDENTITY_MISSING:" + symbol)
            stock_aliases = set(identities) | set(identities.values())
            if any(event.get("symbol") in stock_aliases for event in
                   (dataset.get("corporate_action_bundle") or {}).get("events", [])):
                raise ExecutionRuleError("STOCK_EVENT_MUST_NOT_USE_ETF_CORPORATE_LEDGER")

    @staticmethod
    def validate_risk(risk, params):
        for field in ("max_position", "max_exposure", "max_drawdown", "stop_loss", "trailing_stop"):
            value = _number(risk.get(field), field, positive=True)
            if value > 1:
                raise ExecutionRuleError("INVALID_" + field.upper())
        if type(risk.get("cooldown_days")) is not int or risk["cooldown_days"] < 0:
            raise ExecutionRuleError("INVALID_COOLDOWN_DAYS")
        _integer(params.get("rebalance_days"), "rebalance_days")

    def audit(self, day, rules):
        return {"date": day, "kind": "SUBJECTIVE_EXECUTION_POLICY", "version": self.version,
                "commission_rate": .0001, "minimum_commission": 0., "t_plus_one": True,
                "rules": copy.deepcopy(rules), "fill_policy": "NEXT_OPEN_TICK_ROUNDED",
                "evidence_verified": False, "coverage_complete": False,
                "unresolved_evidence": ["historical_rule_and_price_vintages", "corporate_action_completeness",
                    "stock_dividend_holding_period_tax", "rights_subscriptions", "opening_fill_liquidity"],
                "unsupported_assets": ["BOND", "OPTION", "FUTURES"],
                "note": "Explicit simulation inputs, not independently verified exchange/broker execution."}
