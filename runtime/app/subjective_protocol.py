"""Pure, versioned contract for the new three-style research goal.

No database, network, model, account, or execution-engine calls occur here.
Evidence checks are structural checks of caller-supplied attestations, not
authentication of source documents. Existing ETF experiments do not belong to
this protocol and must never be relabelled as its completed rounds.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from datetime import date

VERSION = "subjective-research-goal-1"
MAX_ROUNDS = 5
TRAIN_START, TRAIN_END = "2024-09-01", "2026-02-28"
VALIDATION_START, VALIDATION_END = "2026-03-01", "2026-09-01"
INITIAL_CASH = 30000.0
_TARGETS = {"conservative": ("保守", .07, .05),
            "balanced": ("均衡", .15, .10),
            "aggressive": ("进攻", .20, .15)}
_SHA256 = re.compile(r"[0-9a-f]{64}")


def contract():
    """Return a fresh fixed contract; callers cannot mutate module defaults."""
    return {
        "version": VERSION,
        "training": {"start": TRAIN_START, "end": TRAIN_END, "baseline": "2024-08-31"},
        "validation": {"start": VALIDATION_START, "end": VALIDATION_END, "baseline": TRAIN_END},
        "styles": {key: {"label": label, "initial_cash": INITIAL_CASH,
                         "target_annual_return": annual, "max_drawdown": drawdown}
                   for key, (label, annual, drawdown) in _TARGETS.items()},
        "max_completed_rounds_per_style": MAX_ROUNDS,
        "costs": {"commission_rate_buy": .0001, "commission_rate_sell": .0001,
                  "minimum_commission": 0.0, "cash_return_without_evidence": 0.0,
                  "other_taxes_and_slippage": "EXPLICIT_ASSET_AND_DATE_SPECIFIC_EVIDENCE"},
        "execution": {"signal": "AVAILABLE_BY_SIGNAL_CLOSE", "fill": "NEXT_TRADABLE_OPEN",
                      "t_plus_one": True, "long_only": True, "leverage": False,
                      "lots": "VERIFIED_INSTRUMENT_RULES", "real_orders": False},
        "universe": {"tradable_market": "CN", "tradable_types": ["EQUITY", "ETF", "BOND"],
                     "signal_only_types": ["OPTION", "FUTURES"], "fixed_ten_etf_pool": False,
                     "membership": "POINT_IN_TIME_LISTING_AND_RULE_EVIDENCE"},
        "annualization": {"basis": "ACTUAL_CALENDAR_DAYS", "days_per_year": 365.25,
                          "formula": "(ending_equity/initial_cash)**(365.25/elapsed_days)-1"},
        "validation_policy": {"selection": "TRAIN_ONLY_THEN_FREEZE",
                              "repeated_validation_is_blind": False,
                              "target_is_future_guarantee": False},
        "account_policy": "NEW_RESEARCH_ONLY_NO_REAL_OR_EXISTING_PAPER_ACCOUNT_MUTATION",
    }


def _canonical(value):
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("protocol and artifacts must be finite JSON values") from exc


def validate_contract(value):
    """Reject changed dates, targets, costs, round budgets, or extra clauses."""
    if _canonical(value) != _canonical(contract()):
        raise ValueError("contract differs from the fixed new research goal")
    return copy.deepcopy(value)


def freeze_protocol(value=None):
    """Freeze the goal, not a fitted model; a separate model artifact is required."""
    value = validate_contract(contract() if value is None else value)
    return {"contract": value, "sha256": hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()}


def validate_frozen(frozen):
    if not isinstance(frozen, dict) or set(frozen) != {"contract", "sha256"}:
        raise ValueError("a frozen protocol with its SHA-256 is required")
    expected = freeze_protocol(frozen["contract"])
    if frozen["sha256"] != expected["sha256"]:
        raise ValueError("frozen protocol hash mismatch")
    return expected


def _day(value):
    if not isinstance(value, str):
        raise ValueError("dates must be ISO YYYY-MM-DD strings")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("dates must be ISO YYYY-MM-DD strings") from exc
    if parsed.isoformat() != value:
        raise ValueError("dates must be ISO YYYY-MM-DD strings")
    return value


def _number(value, *, nonnegative=True):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("a finite numeric value is required")
    if nonnegative and value < 0:
        raise ValueError("negative values are not supported")
    return float(value)


def _references(value):
    return isinstance(value, list) and bool(value) and all(isinstance(x, str) and x.strip() for x in value)


def _section(value, key):
    item = value.get(key)
    return item if isinstance(item, dict) else {}


def _equals_number(value, expected):
    try:
        return _number(value) == expected
    except ValueError:
        return False


def _at_least(value, threshold):
    # Division/subtraction/power can straddle an exact target by a few ULPs.
    # This is numerical equality only, not rounding or an investment tolerance.
    return value >= threshold or math.isclose(value, threshold, rel_tol=0, abs_tol=8 * math.ulp(1.0))


def _verified(item, start, end):
    """Caller attestation: complete, source-linked, hashed, date-covered evidence."""
    if not isinstance(item, dict):
        return False
    try:
        return (item.get("status") == "VERIFIED" and item.get("complete") is True
                and isinstance(item.get("sha256"), str) and bool(_SHA256.fullmatch(item["sha256"]))
                and _references(item.get("source_refs"))
                and _day(item.get("coverage_start")) <= start
                and _day(item.get("coverage_end")) >= end)
    except ValueError:
        return False


def asset_eligibility(asset, as_of):
    """Check a dated asset descriptor without restricting it to today's survivors.

    Fields: symbol, market, asset_type, listing_date, metadata_available_date,
    optional delisting_date (first ineligible day), source_refs, execution_rules.
    execution_rules is a _verified-style attestation covering as_of. BOND also
    needs similarly verified bond_terms naming CLEAN/DIRTY price_basis,
    day_count, face_value, coupon_schedule and redemption_terms. Eligibility
    does not replace per-order cash, T+1, lot, price-limit, or suspension checks.
    """
    _day(as_of)
    if not isinstance(asset, dict):
        raise ValueError("asset must be an object")
    kind = asset.get("asset_type")
    signal_only = kind in ("OPTION", "FUTURES")
    allowed = kind in ("EQUITY", "ETF", "BOND") and asset.get("market") == "CN"
    reasons = []
    if signal_only:
        reasons.append("DERIVATIVE_SIGNAL_ONLY_NEVER_TRADE")
    elif not allowed:
        reasons.append("ASSET_CLASS_OR_MARKET_NOT_ALLOWED")
    if not isinstance(asset.get("symbol"), str) or not asset["symbol"].strip():
        reasons.append("MISSING_SYMBOL")
    for field in ("listing_date", "metadata_available_date"):
        try:
            if _day(asset.get(field)) > as_of:
                reasons.append("NOT_YET_LISTED" if field == "listing_date" else "METADATA_NOT_YET_AVAILABLE")
        except ValueError:
            reasons.append("MISSING_OR_INVALID_" + field.upper())
    if asset.get("delisting_date") is not None:
        try:
            if _day(asset["delisting_date"]) <= as_of:
                reasons.append("DELISTED_AS_OF_SIGNAL")
        except ValueError:
            reasons.append("INVALID_DELISTING_DATE")
    if not _references(asset.get("source_refs")):
        reasons.append("MISSING_MEMBERSHIP_SOURCE_EVIDENCE")
    if allowed and not _verified(asset.get("execution_rules"), as_of, as_of):
        reasons.append("EXECUTION_RULES_UNVERIFIED")
    if kind == "BOND" and allowed:
        terms = _section(asset, "bond_terms")
        try:
            face_value_valid = _number(terms.get("face_value")) > 0
        except ValueError:
            face_value_valid = False
        if (not _verified(terms, as_of, as_of)
                or terms.get("price_basis") not in ("CLEAN", "DIRTY")
                or not face_value_valid
                or not all(terms.get(key) for key in ("day_count", "coupon_schedule", "redemption_terms"))):
            reasons.append("BOND_SETTLEMENT_AND_CASHFLOWS_UNVERIFIED")
    return {"symbol": asset.get("symbol"), "as_of": as_of, "class_allowed": allowed,
            "signal_only": signal_only, "trade_eligible": allowed and not reasons, "reasons": reasons}


def split_periods(calendar, calendar_evidence=None):
    """Partition exact supplied sessions; never shift fixed bounds or fill holes.

    Completeness cannot be inferred from weekdays. It requires caller evidence
    for the official/independently checked calendar over both fixed windows.
    """
    if not isinstance(calendar, (list, tuple)) or not calendar:
        raise ValueError("a nonempty calendar is required")
    days = [_day(day) for day in calendar]
    if days != sorted(set(days)):
        raise ValueError("calendar must be sorted and unique")
    validation = [d for d in days if VALIDATION_START <= d <= VALIDATION_END]
    reference, reference_error = _validation_reference(calendar_evidence)
    return {"warmup": [d for d in days if d < TRAIN_START],
            "training": [d for d in days if TRAIN_START <= d <= TRAIN_END],
            "validation": validation,
            "after_validation": [d for d in days if d > VALIDATION_END],
            "calendar_verified": (_verified(calendar_evidence, TRAIN_START, VALIDATION_END)
                                  and reference_error is None and validation == reference)}


def _validation_reference(calendar_evidence):
    """Read the externally reviewed reference, not infer sessions from weekdays.

    sha256 remains the source-artifact hash. validation_sessions_sha256 binds
    its separately reviewed normalized session list. Neither a flag nor a
    computed hash authenticates a calendar; that review remains external.
    """
    if not isinstance(calendar_evidence, dict):
        return None, "VALIDATION_CALENDAR_REFERENCE_MISSING"
    sessions = calendar_evidence.get("validation_sessions")
    if not isinstance(sessions, list) or not sessions:
        return None, "VALIDATION_CALENDAR_REFERENCE_MISSING"
    try:
        days = [_day(day) for day in sessions]
    except ValueError:
        return None, "VALIDATION_CALENDAR_REFERENCE_INVALID"
    if (days != sorted(set(days)) or any(not VALIDATION_START <= day <= VALIDATION_END for day in days)
            or days[-1] != VALIDATION_END):
        return None, "VALIDATION_CALENDAR_REFERENCE_INVALID"
    digest = hashlib.sha256(_canonical(days).encode("utf-8")).hexdigest()
    if calendar_evidence.get("validation_sessions_sha256") != digest:
        return None, "VALIDATION_CALENDAR_REFERENCE_HASH_MISMATCH"
    if calendar_evidence.get("validation_sessions_independently_reviewed") is not True:
        return None, "VALIDATION_CALENDAR_REFERENCE_NOT_REVIEWED"
    return days, None


def evaluate_validation(style, curve, calendar, *, evidence=None, frozen_protocol=None):
    """Recompute net-NAV metrics; never treat six-month return as annual return.

    curve contains chronological {date, equity} closing rows, excluding the
    initial 30,000 baseline at 2026-02-28. calendar may include warmup/training;
    its validation slice must match every NAV date. Evidence categories are
    calendar, market_data, costs, corporate_actions, point_in_time, execution,
    and model_freeze; each uses the _verified attestation schema. Calendar also
    needs validation_sessions (the complete externally reviewed reference),
    its canonical-JSON validation_sessions_sha256, and
    validation_sessions_independently_reviewed=True. Source sha256 is separate.
    Actual calendar/NAV dates must both match that reference; fixed end cannot
    be shortened. These attestations still need external source authentication.
    """
    if style not in _TARGETS:
        raise ValueError("unknown new-protocol style")
    evidence = {} if evidence is None else evidence
    if not isinstance(evidence, dict) or not isinstance(curve, (list, tuple)) or not curve:
        raise ValueError("nonempty NAV rows and an evidence object are required")
    expected = split_periods(calendar)["validation"]
    days, equities = [], []
    for row in curve:
        if not isinstance(row, dict):
            raise ValueError("NAV rows must be objects")
        day = _day(row.get("date"))
        if not VALIDATION_START <= day <= VALIDATION_END:
            raise ValueError("NAV row lies outside the fixed validation window")
        days.append(day)
        equities.append(_number(row.get("equity")))
    if days != sorted(set(days)):
        raise ValueError("NAV dates must be sorted and unique")
    elapsed = (date.fromisoformat(days[-1]) - date.fromisoformat(TRAIN_END)).days
    total_return = equities[-1] / INITIAL_CASH - 1
    try:
        annualized = (equities[-1] / INITIAL_CASH) ** (365.25 / elapsed) - 1
    except OverflowError as exc:
        raise ValueError("annualized NAV return overflows") from exc
    if not math.isfinite(annualized):
        raise ValueError("annualized NAV return is not finite")
    peak, drawdown = INITIAL_CASH, 0.0
    for equity in equities:
        peak = max(peak, equity)
        drawdown = max(drawdown, 1 - equity / peak)
    reasons = []
    fixed_elapsed = (date.fromisoformat(VALIDATION_END) - date.fromisoformat(TRAIN_END)).days
    full_period = days[-1] == VALIDATION_END and elapsed == fixed_elapsed
    if not full_period:
        reasons.append("VALIDATION_FIXED_END_NOT_REACHED")
    reference, reference_error = _validation_reference(evidence.get("calendar"))
    if reference_error:
        reasons.append(reference_error)
    calendar_matches_reference = reference is not None and expected == reference
    if reference is not None and not calendar_matches_reference:
        reasons.append("INPUT_CALENDAR_DOES_NOT_MATCH_REVIEWED_VALIDATION_SESSIONS")
    calendar_bound = (calendar_matches_reference
                      and _verified(evidence.get("calendar"), VALIDATION_START, VALIDATION_END))
    nav_complete = bool(reference) and calendar_bound and full_period and days == reference
    frozen = None
    try:
        frozen = validate_frozen(frozen_protocol)
    except ValueError:
        reasons.append("FROZEN_PROTOCOL_MISSING_OR_INVALID")
    if not nav_complete:
        reasons.append("NAV_DOES_NOT_MATCH_COMPLETE_VALIDATION_CALENDAR")
    for category in ("calendar", "market_data", "costs", "corporate_actions", "point_in_time", "execution"):
        start = TRAIN_START if category == "point_in_time" else VALIDATION_START
        if not _verified(evidence.get(category), start, VALIDATION_END):
            reasons.append(category.upper() + "_EVIDENCE_INCOMPLETE")
    market = _section(evidence, "market_data")
    if market.get("origin") != "OBSERVED_MARKET":
        reasons.append("OBSERVED_MARKET_INPUTS_REQUIRED")
    costs = _section(evidence, "costs")
    if (not _equals_number(costs.get("commission_rate_buy"), .0001)
            or not _equals_number(costs.get("commission_rate_sell"), .0001)
            or not _equals_number(costs.get("minimum_commission"), 0)
            or not _equals_number(costs.get("cash_return_without_evidence"), 0)
            or costs.get("all_costs_in_nav") is not True
            or costs.get("asset_and_date_specific_taxes") is not True
            or costs.get("slippage_explicit") is not True):
        reasons.append("COST_CONTRACT_NOT_RECONCILED")
    if _section(evidence, "corporate_actions").get("all_held_assets_covered") is not True:
        reasons.append("CORPORATE_ACTIONS_NOT_COMPLETE_FOR_HELD_ASSETS")
    if _section(evidence, "point_in_time").get("historical_vintages_verified") is not True:
        reasons.append("HISTORICAL_VINTAGES_UNVERIFIED")
    execution = _section(evidence, "execution")
    if any(execution.get(key) is not True for key in
           ("next_tradable_open", "t_plus_one", "instrument_rules_verified", "signal_only_derivatives", "fills_reconciled")):
        reasons.append("EXECUTION_CONTRACT_NOT_RECONCILED")
    model = _section(evidence, "model_freeze")
    if (not _verified(model, TRAIN_START, TRAIN_END) or model.get("selected_on") != "TRAIN_ONLY"
            or model.get("training_end") != TRAIN_END or model.get("frozen_before_validation") is not True
            or model.get("style") != style or not frozen
            or model.get("protocol_sha256") != frozen["sha256"]
            or execution.get("model_sha256") != model.get("sha256")):
        reasons.append("TRAINED_MODEL_FREEZE_UNVERIFIED")
    _, target, budget = _TARGETS[style]
    return_pass, drawdown_pass = _at_least(annualized, target), _at_least(budget, drawdown)
    return {"evaluation_kind": "RECOMPUTED_VALIDATION_NAV", "style": style,
            "protocol_sha256": frozen["sha256"] if frozen else None,
            "model_sha256": model.get("sha256"),
            "nav_sha256": hashlib.sha256(_canonical(list(zip(days, equities))).encode("utf-8")).hexdigest(),
            "nav_complete": nav_complete,
            "validation_period_complete": full_period,
            "validation_calendar_bound": calendar_bound,
            "validation_sessions": reference if reference is not None else [],
            "validation_sessions_sha256": hashlib.sha256(_canonical(reference).encode("utf-8")).hexdigest() if reference is not None else None,
            "input_validation_calendar_sha256": hashlib.sha256(_canonical(expected).encode("utf-8")).hexdigest(),
            "nav_dates_sha256": hashlib.sha256(_canonical(days).encode("utf-8")).hexdigest(),
            "requested_start": VALIDATION_START, "requested_end": VALIDATION_END,
            "baseline_date": TRAIN_END, "initial_cash": INITIAL_CASH,
            "actual_start": days[0], "actual_end": days[-1], "calendar_days": elapsed,
            "trading_days": len(days), "final_equity": equities[-1],
            "total_return": total_return, "annualized_return": annualized, "max_drawdown": drawdown,
            "target_annual_return": target, "drawdown_budget": budget,
            "return_pass": return_pass, "drawdown_pass": drawdown_pass,
            "evidence_gate_pass": not reasons,
            "target_achieved": not reasons and return_pass and drawdown_pass,
            "blocked_reasons": reasons, "evidence_authentication": "CALLER_ATTESTATIONS_REQUIRE_EXTERNAL_REVIEW",
            "evaluation_status": "OBSERVED_HISTORY_NOT_BLIND_TEST", "future_return_guarantee": False}


def _artifact(item, kind):
    return (isinstance(item, dict) and item.get("kind") == kind and item.get("complete") is True
            and isinstance(item.get("sha256"), str) and bool(_SHA256.fullmatch(item["sha256"]))
            and _references(item.get("source_refs")))


def _consistent_evaluation(value, style, digest):
    """Do not let a hand-written success flag override the recomputed metrics."""
    if (value.get("evaluation_kind") != "RECOMPUTED_VALIDATION_NAV" or value.get("style") != style
            or value.get("protocol_sha256") != digest or value.get("nav_complete") is not True
            or value.get("validation_period_complete") is not True
            or value.get("validation_calendar_bound") is not True
            or not isinstance(value.get("nav_sha256"), str) or not _SHA256.fullmatch(value["nav_sha256"])):
        return False
    # Saved old-shape or truncated results must not consume a round, even if
    # they were produced before the stronger live evaluator was installed.
    sessions = value.get("validation_sessions")
    try:
        normalized = [_day(day) for day in sessions] if isinstance(sessions, list) else []
        session_hash = hashlib.sha256(_canonical(normalized).encode("utf-8")).hexdigest()
        fixed_elapsed = (date.fromisoformat(VALIDATION_END) - date.fromisoformat(TRAIN_END)).days
        binding_consistent = (bool(normalized) and normalized == sorted(set(normalized))
            and all(VALIDATION_START <= day <= VALIDATION_END for day in normalized)
            and normalized[-1] == VALIDATION_END
            and value.get("validation_sessions_sha256") == session_hash
            and value.get("input_validation_calendar_sha256") == session_hash
            and value.get("nav_dates_sha256") == session_hash
            and value.get("requested_start") == VALIDATION_START and value.get("requested_end") == VALIDATION_END
            and value.get("baseline_date") == TRAIN_END and value.get("actual_start") == normalized[0]
            and value.get("actual_end") == VALIDATION_END
            and type(value.get("calendar_days")) is int and value["calendar_days"] == fixed_elapsed
            and type(value.get("trading_days")) is int and value["trading_days"] == len(normalized)
            and _equals_number(value.get("initial_cash"), INITIAL_CASH))
    except (TypeError, ValueError):
        return False
    if not binding_consistent:
        return False
    try:
        annual = _number(value.get("annualized_return"), nonnegative=False)
        drawdown = _number(value.get("max_drawdown"))
    except ValueError:
        return False
    _, target, budget = _TARGETS[style]
    reasons = value.get("blocked_reasons")
    if not isinstance(reasons, list) or value.get("evidence_gate_pass") is not (not reasons):
        return False
    return_pass, drawdown_pass = _at_least(annual, target), _at_least(budget, drawdown)
    passed = not reasons and return_pass and drawdown_pass
    return (value.get("return_pass") is return_pass
            and value.get("drawdown_pass") is drawdown_pass
            and value.get("target_achieved") is passed)


def round_status(style, rounds):
    """Count only complete new-goal train/freeze/validation/lifecycle rounds.

    Each record has round_id, style, protocol_sha256, status and artifacts with
    training/freeze/validation/factor_lifecycle entries. COMPLETE means all four
    real-result artifacts exist AND all data/execution evidence gates passed,
    not that the numerical return/drawdown target passed. Evidence-incomplete
    COMPLETE claims, PREPARING and technical FAILED attempts do not consume a
    round. Old-protocol records are excluded.
    """
    if style not in _TARGETS or not isinstance(rounds, (list, tuple)):
        raise ValueError("valid style and round records are required")
    digest = freeze_protocol()["sha256"]
    seen, completed, preparing, failed, incomplete, excluded = set(), [], [], [], [], []
    for record in rounds:
        if not isinstance(record, dict):
            raise ValueError("round records must be objects")
        if record.get("style") != style or record.get("protocol_sha256") != digest:
            excluded.append(record.get("round_id"))
            continue
        identifier = record.get("round_id")
        if not isinstance(identifier, str) or not identifier.strip() or identifier in seen:
            raise ValueError("new-goal round IDs must be unique and nonempty")
        seen.add(identifier)
        status = record.get("status")
        if status == "PREPARING":
            preparing.append(identifier)
        elif status == "FAILED":
            failed.append(identifier)
        elif status == "COMPLETE":
            artifacts = _section(record, "artifacts")
            kinds = {"training": "OBSERVED_TRAINING_RESULT", "freeze": "FROZEN_MODEL",
                     "validation": "OBSERVED_VALIDATION_RESULT", "factor_lifecycle": "FACTOR_LIFECYCLE_RESULT"}
            evaluation = _section(record, "evaluation")
            valid = (all(_artifact(artifacts.get(name), kind) for name, kind in kinds.items())
                     and _consistent_evaluation(evaluation, style, digest)
                     and evaluation.get("evidence_gate_pass") is True
                     and artifacts["freeze"]["sha256"] == evaluation.get("model_sha256"))
            (completed if valid else incomplete).append(record if valid else identifier)
        else:
            raise ValueError("round status must be PREPARING, FAILED, or COMPLETE")
    achieved = any(row["evaluation"].get("target_achieved") is True
                   and row["evaluation"].get("evidence_gate_pass") is True for row in completed)
    exhausted = len(completed) >= MAX_ROUNDS
    stop_reason = "TARGET_ACHIEVED" if achieved else "ROUND_LIMIT_REACHED" if exhausted else None
    pending = bool(preparing or incomplete)
    return {"style": style, "max_completed_rounds": MAX_ROUNDS, "completed_rounds": len(completed),
            "remaining_rounds": max(0, MAX_ROUNDS - len(completed)), "preparing_attempts": preparing,
            "failed_attempts": failed, "incomplete_claimed_rounds": incomplete,
            "excluded_other_protocol_or_style": excluded, "stop": bool(stop_reason), "stop_reason": stop_reason,
            "can_start_next_round": not stop_reason and not pending,
            "budget_violation": len(completed) > MAX_ROUNDS,
            "evaluation_status": "OBSERVED_HISTORY_NOT_BLIND_TEST", "future_return_guarantee": False}
