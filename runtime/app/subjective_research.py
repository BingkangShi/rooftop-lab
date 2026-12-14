"""Explicit frozen-factor connection to the existing etf_lab execution kernel.

No I/O, network, model service or account writes. The caller supplies separately
loaded phase data and reviewed evidence. Executing this function is not proof
of market-data completeness, a completed research round, or future returns.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from datetime import date
from decimal import Decimal

from . import etf_lab, subjective_factors, subjective_protocol
from .subjective_execution import ExecutionAdapter

VERSION = "subjective-research-connection-1"
_PORTFOLIO_FIELDS = {"top_n", "max_position", "max_exposure", "stop_loss",
                     "trailing_stop", "cooldown_days", "rebalance_days", "minimum_score"}


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("CANONICAL_DATE_REQUIRED")
    return value


def _suitability(evidence, binding, window, style, protocol_hash, traded_symbols):
    """Validate bound caller review, never authenticate its external sources."""
    if not isinstance(evidence, dict):
        return False
    try:
        return (evidence.get("status") == "VERIFIED" and evidence.get("complete") is True
                and evidence.get("style") == style and evidence.get("protocol_sha256") == protocol_hash
                and _day(evidence.get("coverage_start")) <= window["start"]
                and _day(evidence.get("coverage_end")) >= window["end"]
                and evidence.get("candidate_membership_sha256") == binding["candidate_membership_sha256"]
                and evidence.get("reviewed_symbols") == binding["reviewed_symbols"]
                and set(traded_symbols).issubset(evidence["reviewed_symbols"])
                and isinstance(evidence.get("source_refs"), list) and bool(evidence["source_refs"])
                and all(isinstance(ref, str) and ref.strip() for ref in evidence["source_refs"])
                and evidence.get("asset_classification_reviewed") is True
                and evidence.get("etf_underlying_exposure_reviewed") is True
                and (style != "conservative" or evidence.get("conservative_risk_classification_reviewed") is True)
                and evidence.get("sha256") == _hash({k: v for k, v in evidence.items() if k != "sha256"}))
    except (ValueError, TypeError):
        return False


def freeze_execution_model(model, style, portfolio_config, *, warmup_sessions=60, frozen_protocol=None,
                           stock_dividend_policy=None):
    """Hash the entire tradable policy, not just its fitted factor weights.

    Portfolio choices are explicit training choices, not inferred style goals.
    top_n slots get min(max_position, max_exposure/top_n) each. Unfilled slots
    remain cash; fewer eligible scores never inflate the surviving positions.
    """
    protocol = subjective_protocol.validate_frozen(
        subjective_protocol.freeze_protocol() if frozen_protocol is None else frozen_protocol)
    if style not in protocol["contract"]["styles"]:
        raise ValueError("UNKNOWN_PROTOCOL_STYLE")
    model = subjective_factors.validate_factor_model(model)
    if model["style"] != style:
        raise ValueError("FACTOR_MODEL_STYLE_MISMATCH")
    if not isinstance(portfolio_config, dict) or set(portfolio_config) != _PORTFOLIO_FIELDS:
        raise ValueError("EXPLICIT_COMPLETE_PORTFOLIO_CONFIG_REQUIRED")
    config = copy.deepcopy(portfolio_config)
    if type(config["top_n"]) is not int or config["top_n"] < 1:
        raise ValueError("POSITIVE_TOP_N_REQUIRED")
    if (type(config["minimum_score"]) not in (int, float)
            or not math.isfinite(config["minimum_score"]) or not -1 <= config["minimum_score"] <= 1):
        raise ValueError("MINIMUM_SCORE_MUST_BE_CENTERED_RANK_VALUE")
    if type(warmup_sessions) is not int or warmup_sessions < 1:
        raise ValueError("POSITIVE_EXPLICIT_WARMUP_REQUIRED")
    risk = {key: config[key] for key in ("max_position", "max_exposure", "stop_loss", "trailing_stop", "cooldown_days")}
    risk["max_drawdown"] = protocol["contract"]["styles"][style]["max_drawdown"]
    params = {"rebalance_days": config["rebalance_days"]}
    ExecutionAdapter.validate_risk(risk, params)
    frozen = {"kind": "FROZEN_EXECUTION_MODEL", "version": VERSION, "style": style,
              "protocol_sha256": protocol["sha256"], "factor_model": model,
              "portfolio_config": config, "risk": risk, "params": params,
              "warmup_sessions": warmup_sessions, "initial_cash": subjective_protocol.INITIAL_CASH,
              "execution_adapter_version": ExecutionAdapter.version,
              "selection_policy": "TRAIN_ONLY;FIXED_TOP_N_SLOTS;UNFILLED_BUDGET_STAYS_CASH",
              "cash_yield": 0., "future_return_guarantee": False}
    if stock_dividend_policy is not None:
        from .stock_cash_dividend_ledger import simulation_policy
        if stock_dividend_policy != simulation_policy():
            raise ValueError("UNSUPPORTED_STOCK_DIVIDEND_FREEZE_POLICY")
        frozen["stock_dividend_policy_sha256"] = stock_dividend_policy["sha256"]
    return {**frozen, "sha256": _hash(frozen)}


def run_frozen_backtest(dataset, observations, candidates_by_date, rules_by_date, model, style, phase,
                        *, portfolio_config, warmup_sessions=60, evidence=None, frozen_protocol=None,
                        matured_lifecycle_by_date=None, frozen_execution_model=None):
    """Produce actual simulated NAV/fills through etf_lab.simulate.

    observations is a list of subjective_factors observation rows, or its
    {observations: [...]} output. candidates_by_date maps dates to explicit PIT
    symbol lists. Rules use ExecutionAdapter's instrument/date schema. Phase is
    training or validation; any execution/feature row after its fixed end is
    rejected. Frozen weights may score the training sample (in-sample), but are
    never fitted or updated here. Adaptive rules require per-day matured IC.
    Validation requires the training phase's frozen_execution_model, matching
    the factor weights, portfolio settings, risk and warmup exactly. Passing
    that object does not itself prove it was durably saved before validation.

    evidence.universe_suitability is a source-linked, content-hashed review
    with status VERIFIED, complete True, style/protocol_sha256, coverage bounds,
    candidate_membership_sha256 and sorted reviewed_symbols (see returned
    universe_evidence_binding). asset_classification_reviewed and
    etf_underlying_exposure_reviewed must be true; conservative also requires
    conservative_risk_classification_reviewed. It authenticates no sources.
    """
    if phase not in ("training", "validation"):
        raise ValueError("FIXED_TRAINING_OR_VALIDATION_PHASE_REQUIRED")
    protocol = subjective_protocol.validate_frozen(
        subjective_protocol.freeze_protocol() if frozen_protocol is None else frozen_protocol)
    from .stock_cash_dividend_ledger import dataset_bundle
    stock_bundle = dataset_bundle(dataset)
    frozen = freeze_execution_model(model, style, portfolio_config, warmup_sessions=warmup_sessions,
                                    frozen_protocol=protocol,
                                    stock_dividend_policy=stock_bundle["policy"] if stock_bundle is not None else None)
    if phase == "validation" and frozen_execution_model is None:
        raise ValueError("VALIDATION_REQUIRES_TRAINING_FROZEN_EXECUTION_ARTIFACT")
    if frozen_execution_model is not None and frozen_execution_model != frozen:
        raise ValueError("FROZEN_EXECUTION_ARTIFACT_OR_POLICY_MISMATCH")
    window = protocol["contract"][phase]
    calendar = dataset.get("calendar")
    if (not isinstance(calendar, list) or not calendar or calendar != sorted(set(calendar))
            or any(_day(day) > window["end"] for day in calendar)):
        raise ValueError("PHASE_CALENDAR_INVALID_OR_FUTURE_DATA_LOADED")
    calendar_set = set(calendar)
    for rows in dataset.get("series", {}).values():
        if not isinstance(rows, dict) or any(day not in calendar_set for day in rows):
            raise ValueError("EXECUTION_PRICE_OUTSIDE_PHASE_CALENDAR")
    dates = [day for day in calendar if window["start"] <= day <= window["end"]]
    if not dates or calendar.index(dates[0]) < 1:
        raise ValueError("PHASE_HAS_NO_EVALUATION_OR_PRIOR_SIGNAL_SESSION")
    first_signal = calendar[calendar.index(dates[0]) - 1]
    relevant_days = calendar[calendar.index(first_signal):calendar.index(dates[-1]) + 1]
    if not isinstance(candidates_by_date, dict):
        raise ValueError("DATED_CANDIDATE_MAPPING_REQUIRED")
    membership = {}
    for day in relevant_days:
        symbols = candidates_by_date.get(day)
        if (not isinstance(symbols, (list, tuple)) or any(not isinstance(s, str) or not s for s in symbols)
                or len(set(symbols)) != len(symbols)):
            raise ValueError("EXPLICIT_CANDIDATES_REQUIRED:" + day)
        membership[day] = list(symbols)
    if any(_day(day) > window["end"] for day in candidates_by_date):
        raise ValueError("FUTURE_CANDIDATES_LOADED_IN_EARLIER_PHASE")
    feature_contract = subjective_factors.validate_input_bases(observations, frozen_model=frozen["factor_model"])
    rows = observations.get("observations") if isinstance(observations, dict) else observations
    if not isinstance(rows, list):
        raise ValueError("FACTOR_OBSERVATION_ROWS_REQUIRED")
    panel = {day: {} for day in calendar}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("FACTOR_OBSERVATION_OBJECT_REQUIRED")
        day, symbol = _day(row.get("signal_date")), row.get("symbol")
        if (day not in calendar_set or not isinstance(symbol, str) or not symbol
                or symbol not in dataset.get("series", {})):
            raise ValueError("FACTOR_OBSERVATION_OUTSIDE_PHASE_OR_UNKNOWN_SYMBOL")
        if symbol in panel[day]:
            raise ValueError("DUPLICATE_FACTOR_OBSERVATION")
        panel[day][symbol] = copy.deepcopy(row)
    for day, symbols in membership.items():
        if any(symbol not in dataset.get("series", {}) for symbol in symbols):
            raise ValueError("CANDIDATE_EXECUTION_SYMBOL_ID_MISMATCH:" + day)
        if any(symbol not in panel[day] for symbol in symbols):
            # A feature row can explicitly say unavailable; a missing row is
            # not an intentional all-cash allocation or a ticker conversion.
            raise ValueError("MISSING_CANDIDATE_FACTOR_OBSERVATION:" + day)
    if not isinstance(rules_by_date, dict) or any(_day(day) > window["end"] for day in rules_by_date):
        raise ValueError("FUTURE_OR_INVALID_DATED_EXECUTION_RULES")
    execution_data = dict(dataset, symbols_by_date=membership)
    adapter = ExecutionAdapter(rules_by_date, warmup_sessions=warmup_sessions)
    decisions = []

    def targets_at(day, features):
        # Only current eligible observations enter the scoring function. No
        # forward labels, all-date panel or future universe is handed to it.
        current = list(features.values())
        # An explicitly empty universe has no rows from which to infer the
        # already-validated basis. Preserve it rather than defaulting to TRI.
        score_input = current if current else {"observations": [], **feature_contract}
        scored = subjective_factors.score_cross_section(
            frozen["factor_model"], score_input, day + "T15:00:00+08:00",
            matured_lifecycle=(matured_lifecycle_by_date or {}).get(day))
        ranking = [row for row in scored["scores"] if row["score"] is not None
                   and row["score"] >= frozen["portfolio_config"]["minimum_score"]]
        ranking.sort(key=lambda row: (-row["score"], row["symbol"]))
        selected = ranking[:frozen["portfolio_config"]["top_n"]]
        # Decimal division avoids .6 / 3 becoming just below .2 and dropping
        # a full purchase lot at an otherwise exact share-quantity boundary.
        slot = float(min(Decimal(str(frozen["risk"]["max_position"])),
                         Decimal(str(frozen["risk"]["max_exposure"])) / frozen["portfolio_config"]["top_n"]))
        targets = {row["symbol"]: slot for row in selected}
        decisions.append({"date": day, "kind": "FROZEN_FACTOR_TARGETS", "scores": scored,
                          "targets": targets, "cash_target": 1 - sum(targets.values()),
                          "frozen_execution_sha256": frozen["sha256"]})
        return targets

    result = etf_lab.simulate(execution_data, panel, dates, frozen["params"], frozen["risk"],
                              initial_cash=subjective_protocol.INITIAL_CASH,
                              baseline_date=window["baseline"], execution_adapter=adapter,
                              targets_at=targets_at)
    # No attestations are manufactured from passing numerical tests or fills.
    supplied = copy.deepcopy(evidence) if isinstance(evidence, dict) else {}
    fixture_only = (frozen["factor_model"].get("synthetic") is not False
                    or dataset.get("metadata", {}).get("fixture_only") is True
                    or any(row.get("synthetic") is True for row in rows))
    if fixture_only:
        if not isinstance(supplied.get("market_data"), dict):
            supplied["market_data"] = {}
        supplied["market_data"]["origin"] = "SYNTHETIC_OR_UNVERIFIED_INPUT"
    if (supplied.get("model_freeze", {}).get("sha256") != frozen["sha256"]
            or supplied.get("execution", {}).get("model_sha256") != frozen["sha256"]):
        supplied.pop("model_freeze", None)
    evaluation = (subjective_protocol.evaluate_validation(style, result["curve"], calendar,
                  evidence=supplied, frozen_protocol=protocol) if phase == "validation" else None)
    binding = {"candidate_membership_sha256": _hash(membership),
               "reviewed_symbols": sorted({symbol for values in membership.values() for symbol in values})}
    suitability = _suitability(supplied.get("universe_suitability"), binding, window, style,
                               protocol["sha256"], {t["symbol"] for t in result["trades"]})
    if evaluation is not None and not suitability:
        # Coarse classes alone do not establish exposure/duration suitability.
        evaluation["blocked_reasons"].append("UNIVERSE_SUITABILITY_NOT_VERIFIED_BY_CONNECTION")
        evaluation.update(evidence_gate_pass=False, target_achieved=False)
    result.update(kind="SUBJECTIVE_PHASE_BACKTEST", phase=phase, style=style,
                  frozen_execution_model=frozen, scoring_decisions=decisions, evaluation=evaluation,
                  synthetic_or_unverified_input=fixture_only,
                  universe_suitability_verified=suitability, universe_evidence_binding=binding,
                  completed_round=False, future_return_guarantee=False,
                  validation_is_blind=False, evidence_authentication="CALLER_ATTESTATIONS_REQUIRE_EXTERNAL_REVIEW")
    result["metrics"].update(protocol_sha256=protocol["sha256"], model_sha256=frozen["sha256"],
                             style=style, phase=phase, requested_start=window["start"], requested_end=window["end"])
    return result


def _training_evidence_complete(evidence, result):
    """Same source-attestation categories as protocol evaluation, for training."""
    if not isinstance(evidence, dict) or result["synthetic_or_unverified_input"]:
        return False
    start, end = subjective_protocol.TRAIN_START, subjective_protocol.TRAIN_END
    for category in ("calendar", "market_data", "costs", "corporate_actions", "point_in_time", "execution"):
        item = evidence.get(category)
        try:
            if (not isinstance(item, dict) or item.get("status") != "VERIFIED" or item.get("complete") is not True
                    or not isinstance(item.get("sha256"), str) or not re.fullmatch("[0-9a-f]{64}", item["sha256"])
                    or _day(item.get("coverage_start")) > start or _day(item.get("coverage_end")) < end
                    or not isinstance(item.get("source_refs"), list) or not item["source_refs"]
                    or not all(isinstance(ref, str) and ref.strip() for ref in item["source_refs"])):
                return False
        except ValueError:
            return False
    costs = evidence["costs"]
    calendar = evidence["calendar"]
    sessions = calendar.get("training_sessions")
    if (not isinstance(sessions, list) or not sessions or sessions != sorted(set(sessions))
            or calendar.get("training_sessions_independently_reviewed") is not True
            or calendar.get("training_sessions_sha256") != _hash(sessions)
            or sessions != [row["date"] for row in result["curve"]]
            or any(not start <= _day(day) <= end for day in sessions)):
        return False
    return (evidence["market_data"].get("origin") == "OBSERVED_MARKET"
            and all(type(costs.get(key)) in (int, float) and costs[key] == value for key, value in
                    (("commission_rate_buy", .0001), ("commission_rate_sell", .0001),
                     ("minimum_commission", 0.), ("cash_return_without_evidence", 0.)))
            and all(costs.get(key) is True for key in ("all_costs_in_nav", "asset_and_date_specific_taxes", "slippage_explicit"))
            and evidence["corporate_actions"].get("all_held_assets_covered") is True
            and evidence["point_in_time"].get("historical_vintages_verified") is True
            and all(evidence["execution"].get(key) is True for key in
                    ("next_tradable_open", "t_plus_one", "instrument_rules_verified", "signal_only_derivatives", "fills_reconciled"))
            and evidence["execution"].get("model_sha256") == result["frozen_execution_model"]["sha256"]
            and result["universe_suitability_verified"])


def run_research_round(style, round_id, *, load_phase, persist_artifact, portfolio_config,
                       prior_rounds=(), warmup_sessions=60, label_horizon=5,
                       min_cross_section=3, factor_selection=None, frozen_protocol=None,
                       review_execution=None):
    """Ordered, explicit callback orchestration; never another simulator/store.

    load_phase("training"/"validation") returns dataset, observations,
    candidates_by_date, rules_by_date, labels, and optional evidence and
    matured_lifecycle_by_date. Each dataset calendar must be phase-bounded;
    observations include the prior signal close. No loader defaults exist.

    persist_artifact(stage, payload) must durably save to the existing shared
    research store and READ IT BACK. Return {persisted: True, payload_sha256,
    stored_payload, source_refs: [durable reference, ...]}. This code hashes
    its original payload and returned stored_payload, compares both with the
    receipt, and only then accepts the stage. A mismatched/unknown outcome is
    a technical failure, never an automatic retry. The callback owns database
    transactions/backup and must not mutate any real or existing paper account.

    Optional review_execution(phase, copied_inputs, copied_actual_backtest)
    runs AFTER each backtest, before that result is persisted. A supplied
    reviewer must return the input/model/NAV/trades-bound self-hashed contract
    from subjective_execution_audit. The provided audit_execution callback
    actually reconciles fills/cash/lots/NAV and replays the frozen policy. None
    means no automatic approval, preserving the earlier API. Old execution
    proofs are retained unchanged; only a NEW bound postrun review is used in
    effective_evidence. Other upstream evidence categories are never upgraded.

    The shared-DB production loader/store are NOT implemented here. Tests use
    explicit memory callbacks, not a parallel database. Returned receipts are
    caller attestations; this function cannot authenticate the external store.
    """
    if not callable(load_phase) or not callable(persist_artifact):
        raise ValueError("EXPLICIT_PHASE_LOADER_AND_DURABLE_ARTIFACT_STORE_REQUIRED")
    if review_execution is not None and not callable(review_execution):
        raise ValueError("OPTIONAL_EXECUTION_REVIEW_MUST_BE_CALLABLE")
    if not isinstance(round_id, str) or not round_id.strip():
        raise ValueError("NONEMPTY_NEW_ROUND_ID_REQUIRED")
    protocol = subjective_protocol.validate_frozen(
        subjective_protocol.freeze_protocol() if frozen_protocol is None else frozen_protocol)
    budget = subjective_protocol.round_status(style, prior_rounds)
    if not budget["can_start_next_round"] or any(row.get("round_id") == round_id for row in prior_rounds):
        raise ValueError("ROUND_BUDGET_OR_UNRESOLVED_ATTEMPT_BLOCKS_NEW_ROUND")
    if factor_selection is not None and (not isinstance(factor_selection, dict)
            or set(factor_selection) - {"weights", "directions", "min_coverage", "min_ic_days", "max_redundancy", "adaptation"}):
        raise ValueError("INVALID_EXPLICIT_FACTOR_SELECTION_OPTIONS")
    record = {"round_id": round_id, "style": style, "protocol_sha256": protocol["sha256"],
              "status": "PREPARING", "artifacts": {}, "evaluation": {},
              "production_phase_adapter_integrated": False,
              "storage_mode": "REQUIRED_CALLER_CALLBACK_NO_NEW_DATABASE",
              "future_return_guarantee": False, "validation_is_blind": False}
    stage = "LOAD_TRAINING"

    def save(name, payload, kind, artifact_digest=None):
        expected = _hash(payload)
        receipt = persist_artifact(name, copy.deepcopy(payload))
        if (not isinstance(receipt, dict) or receipt.get("persisted") is not True
                or receipt.get("payload_sha256") != expected or "stored_payload" not in receipt
                or _hash(receipt["stored_payload"]) != expected
                or not isinstance(receipt.get("source_refs"), list) or not receipt["source_refs"]
                or not all(isinstance(ref, str) and ref.strip() for ref in receipt["source_refs"])):
            raise ValueError("ARTIFACT_DURABLE_READBACK_RECEIPT_MISMATCH")
        artifact = {"kind": kind, "complete": True, "sha256": artifact_digest or expected,
                    "payload_sha256": expected, "source_refs": list(receipt["source_refs"])}
        record["artifacts"][name] = artifact
        return artifact

    def run_phase(inputs, phase, model, frozen=None, evidence=None):
        return run_frozen_backtest(inputs["dataset"], inputs["observations"], inputs["candidates_by_date"],
                    inputs["rules_by_date"], model, style, phase, portfolio_config=portfolio_config,
                    warmup_sessions=warmup_sessions, evidence=inputs.get("evidence") if evidence is None else evidence,
                    frozen_protocol=protocol, frozen_execution_model=frozen,
                    matured_lifecycle_by_date=inputs.get("matured_lifecycle_by_date"))

    def lifecycle(inputs, phase, model=None):
        cutoff = protocol["contract"][phase]["end"] + "T23:59:59.999999+08:00"
        return subjective_factors.evaluate_factor_lifecycle(inputs["observations"], inputs["labels"], cutoff,
                    window=phase, frozen_model=model, universe_by_date=inputs["candidates_by_date"],
                    calendar=inputs["dataset"]["calendar"], horizon=label_horizon,
                    min_cross_section=min_cross_section)

    def review(inputs, result, evidence):
        effective = copy.deepcopy(evidence) if isinstance(evidence, dict) else {}
        if review_execution is None:
            return effective
        from .subjective_execution_audit import validate_execution_review
        proof = review_execution(result["phase"], copy.deepcopy(inputs), copy.deepcopy(result))
        proof = validate_execution_review(proof, result["phase"], inputs, result)
        result["prior_execution_evidence"] = copy.deepcopy(effective.get("execution"))
        result["postrun_execution_review"] = proof
        effective["execution"] = proof
        result["effective_evidence"] = copy.deepcopy(effective)
        if result["phase"] == "validation":
            checked = copy.deepcopy(effective)
            if result["synthetic_or_unverified_input"]:
                if not isinstance(checked.get("market_data"), dict):
                    checked["market_data"] = {}
                checked["market_data"]["origin"] = "SYNTHETIC_OR_UNVERIFIED_INPUT"
            result["evaluation"] = subjective_protocol.evaluate_validation(style, result["curve"],
                inputs["dataset"]["calendar"], evidence=checked, frozen_protocol=protocol)
            if not result["universe_suitability_verified"]:
                result["evaluation"]["blocked_reasons"].append("UNIVERSE_SUITABILITY_NOT_VERIFIED_BY_CONNECTION")
                result["evaluation"].update(evidence_gate_pass=False, target_achieved=False)
        return effective

    def load(phase):
        inputs = load_phase(phase)
        required = {"dataset", "observations", "candidates_by_date", "rules_by_date", "labels"}
        if not isinstance(inputs, dict) or not required.issubset(inputs):
            raise ValueError("COMPLETE_EXPLICIT_PHASE_INPUT_BUNDLE_REQUIRED")
        calendar = inputs["dataset"].get("calendar")
        if (not isinstance(calendar, list) or not calendar
                or any(_day(day) > protocol["contract"][phase]["end"] for day in calendar)):
            raise ValueError("LOADED_PHASE_CONTAINS_FUTURE_CALENDAR")
        return inputs

    try:
        training_inputs = load("training")
        stage = "TRAIN_FACTOR_LIFECYCLE_AND_FREEZE"
        training_lifecycle = lifecycle(training_inputs, "training")
        model = subjective_factors.freeze_factor_model(training_lifecycle, style, **(factor_selection or {}))
        stage = "TRAIN_BACKTEST"
        training = run_phase(training_inputs, "training", model)
        stage = "REVIEW_TRAINING_EXECUTION"
        training_evidence = review(training_inputs, training, training_inputs.get("evidence"))
        frozen = training["frozen_execution_model"]
        stage = "PERSIST_TRAINING"
        save("training", {"backtest": training, "factor_lifecycle": training_lifecycle},
             "SYNTHETIC_TRAINING_RESULT" if training["synthetic_or_unverified_input"] else "OBSERVED_TRAINING_RESULT")
        stage = "PERSIST_FREEZE"
        freeze_receipt = save("freeze", frozen, "FROZEN_MODEL", frozen["sha256"])
        training_reviewed = _training_evidence_complete(training_evidence, training)
        # Nothing above can load validation via this orchestrator. Both durable
        # training and freeze acknowledgments are required before this call.
        stage = "LOAD_VALIDATION"
        validation_inputs = load("validation")
        stage = "VALIDATE_FROZEN_INPUT_BASES"
        subjective_factors.validate_input_bases(validation_inputs["observations"], validation_inputs["labels"],
                                                 frozen_model=model)
        evidence = copy.deepcopy(validation_inputs.get("evidence") or {})
        evidence["model_freeze"] = {"status": "VERIFIED", "complete": training_reviewed,
            "sha256": frozen["sha256"], "source_refs": freeze_receipt["source_refs"],
            "coverage_start": subjective_protocol.TRAIN_START, "coverage_end": subjective_protocol.TRAIN_END,
            "selected_on": "TRAIN_ONLY", "training_end": subjective_protocol.TRAIN_END,
            "frozen_before_validation": True, "style": style, "protocol_sha256": protocol["sha256"]}
        # Never relabel an execution proof from another policy with our hash.
        # The validation loader may use the already persisted freeze receipt
        # to load a truly matching proof; missing/mismatched hashes fail closed.
        stage = "VALIDATION_BACKTEST"
        validation = run_phase(validation_inputs, "validation", model, frozen, evidence)
        stage = "REVIEW_VALIDATION_EXECUTION"
        review(validation_inputs, validation, evidence)
        if not training_reviewed:
            validation["evaluation"]["blocked_reasons"].append("TRAINING_EVIDENCE_INCOMPLETE")
            validation["evaluation"].update(evidence_gate_pass=False, target_achieved=False)
        stage = "VALIDATION_FACTOR_LIFECYCLE"
        validation_lifecycle = lifecycle(validation_inputs, "validation", model)
        stage = "PERSIST_VALIDATION"
        save("validation", validation,
             "SYNTHETIC_VALIDATION_RESULT" if validation["synthetic_or_unverified_input"] else "OBSERVED_VALIDATION_RESULT")
        stage = "PERSIST_FACTOR_LIFECYCLE"
        save("factor_lifecycle", {"training": training_lifecycle, "validation": validation_lifecycle},
             "FACTOR_LIFECYCLE_RESULT")
        record["evaluation"] = validation["evaluation"]
        record["status"] = "COMPLETE" if validation["evaluation"]["evidence_gate_pass"] else "PREPARING"
        record["backtests"] = {"training": training, "validation": validation}
        record["factor_lifecycle"] = {"training": training_lifecycle, "validation": validation_lifecycle}
        record["stage"] = "COMPLETE" if record["status"] == "COMPLETE" else "AWAITING_EVIDENCE_REVIEW"
    except Exception as exc:
        # External loader/store exceptions can contain credentials or private
        # responses. Preserve stage/type only; the caller owns sanitized logs.
        record.update(status="FAILED", stage=stage, error_type=type(exc).__name__,
                      error_details="REDACTED_EXTERNAL_CALLBACK_OR_EXECUTION_FAILURE_NO_AUTOMATIC_RETRY")
    record["round_budget"] = subjective_protocol.round_status(style, [*prior_rounds, record])
    record["completed_round"] = record["round_budget"]["completed_rounds"] > budget["completed_rounds"]
    return record
