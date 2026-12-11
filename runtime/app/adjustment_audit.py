"""One declared, whole-series price reconstruction after evidence validation.

This module does not authenticate events or create a verified bundle. The caller
must first pass the archive/hash/coverage and accounting-schema gates. It checks
the AFFINE_CASH_SUBTRACTION convention supported by the current Tencent qfq
evidence; it never switches formulas per day or fits a free endpoint offset.
"""
from datetime import date
from decimal import Decimal, InvalidOperation
from fractions import Fraction

VERSION = "adjustment-audit-1"
MODEL = "AFFINE_CASH_SUBTRACTION"
QUOTE_QUANTUM = Fraction(1, 1000)
HALF_QUOTE = QUOTE_QUANTUM / 2


class AdjustmentAuditError(ValueError):
    pass


def _fail(symbol, detail):
    raise AdjustmentAuditError(f"{symbol} 无法按已声明复权模型 {MODEL} 核对：{detail}；禁止记账")


def _number(value, symbol, field):
    try:
        value = Decimal(str(value)) if not isinstance(value, bool) else Decimal("NaN")
        if not value.is_finite() or value <= 0:
            raise ValueError
        return Fraction(value)
    except (InvalidOperation, ValueError, TypeError, OverflowError):
        _fail(symbol, f"{field} 须为有限正数")


def _fraction_text(value):
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def reconstruct_adjustment(symbol, calendar, raw_rows, qfq_rows, verified_events):
    """Check every close using a single anchored affine model and exact rationals.

    At the final close a=1,b=0. Moving backwards across cash D changes
    b <- b-a*D; across split R changes a <- a/R, leaving b unchanged.
    Action amounts/ratios are exact verified terms. A quote's only uncertainty
    is half its fixed CNY 0.001 display quantum: |q-(a*r+b)| <= (|a|+1)/2000.
    There is no daily re-fitting, event-dependent tolerance, or accumulated noise.
    """
    if not calendar or list(calendar) != sorted(set(calendar)):
        _fail(symbol, "交易日历为空、重复或未递增")
    try:
        if any(date.fromisoformat(d).isoformat() != d for d in calendar):
            raise ValueError
    except (TypeError, ValueError):
        _fail(symbol, "交易日历不是 ISO 日期")
    days = set(calendar)
    events = {}
    for event in verified_events:
        if event.get("symbol") != symbol:
            continue
        ex_day = event.get("ex_date")
        try:
            if not isinstance(ex_day, str) or date.fromisoformat(ex_day).isoformat() != ex_day:
                raise ValueError
        except (TypeError, ValueError):
            _fail(symbol, "行动除权除息日期非法")
        if not calendar[0] <= ex_day <= calendar[-1]:
            continue
        if ex_day not in days:
            _fail(symbol, f"{ex_day} 行动日期不在待核对交易日历内")
        if ex_day in events:
            _fail(symbol, f"{ex_day} 不支持同日多行动或重复行动")
        kind = event.get("kind")
        if kind == "CASH_DIVIDEND":
            value = _number(event.get("cash_per_share_gross"), symbol, "每份税前分红")
        elif kind == "SPLIT":
            numerator, denominator = event.get("ratio_numerator"), event.get("ratio_denominator")
            if (type(numerator) is not int or type(denominator) is not int
                    or min(numerator, denominator) <= 0 or numerator == denominator):
                _fail(symbol, "拆分比例须为非平凡正整数比")
            value = Fraction(numerator, denominator)
        else:
            _fail(symbol, f"{ex_day} 未支持的行动种类")
        events[ex_day] = (event, value)

    a, b = Fraction(1), Fraction(0)
    residual_max, relative_max = Fraction(0), Fraction(0)
    worst_day = calendar[-1]
    transitions = []
    for index in range(len(calendar)-1, -1, -1):
        day = calendar[index]
        if day not in raw_rows or day not in qfq_rows:
            _fail(symbol, f"{day} 缺少原始或复权价格，不能补值")
        raw = _number(raw_rows[day].get("close"), symbol, f"{day} 原始收盘")
        qfq = _number(qfq_rows[day].get("close"), symbol, f"{day} 复权收盘")
        predicted = a*raw+b
        residual = abs(qfq-predicted)
        budget = (abs(a)+1)*HALF_QUOTE
        if residual > budget:
            where = "尾部基准未锚定 raw=qfq" if index == len(calendar)-1 else "整段复权重建残差超出报价精度"
            _fail(symbol, f"{day} {where}（偏差{float(residual):.9g}元，精度传播界限{float(budget):.9g}元）；需核对源口径与行动覆盖")
        if residual > residual_max:
            residual_max, worst_day = residual, day
        relative_max = max(relative_max, residual / budget)
        if day in events and index > 0:
            event, value = events[day]
            if event["kind"] == "CASH_DIVIDEND":
                prior_raw = _number(raw_rows[calendar[index-1]].get("close"), symbol, "前一交易日原始收盘")
                if value >= prior_raw:
                    _fail(symbol, f"{day} 分红金额不低于前一原始收盘，无法重建")
                b -= a*value
            else:
                a /= value
            transitions.append({"event_id": event.get("id"), "date": day, "kind": event["kind"],
                                "a_before": _fraction_text(a), "b_before": _fraction_text(b)})
    return {"version": VERSION, "model": MODEL, "symbol": symbol, "status": "WHOLE_SERIES_RECONCILED",
            "start": calendar[0], "end": calendar[-1], "checked_days": len(calendar),
            "anchor": {"date": calendar[-1], "a": "1", "b": "0", "basis": "RAW_EQUALS_QFQ"},
            "quote_quantum_cny": "0.001", "rounding_rule": "HALF_QUANTUM_PER_PRICE_PROPAGATED_BY_ABS_A_NO_DAILY_ACCUMULATION",
            "max_absolute_residual_cny": float(residual_max), "max_rounding_budget_fraction": float(relative_max),
            "max_residual_date": worst_day, "transitions": list(reversed(transitions)),
            "start_boundary_event_not_cross_checked": events.get(calendar[0], ({},))[0].get("id"),
            "limitation": "Price reconstruction only, after a separately verified bundle; current qfq snapshot is not point-in-time evidence or settlement proof."}
