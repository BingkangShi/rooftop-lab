# L2 算子子 Skill · 实物黄金央行托底背离与2Y利率拐点扳机 (M_R03)

- **所属创作者体系**: `RoofTop官方投研`
- **节点层级标识**: `L2_M_R03_GOLD_CB_FLOOR`
- **核心职责摘要**: 剥离矿企个股噪音，仅配置实物黄金ETF/期货；在央行托底支撑位建底仓，在牛陡切换时右侧加仓。

## 触发判据与边界条件

```text
(ETF_Flow <= 0 AND Close >= 0.985 * MA60) OR (US2Y_10D_Delta <= -0.05 AND Spread_10Y2Y_Delta >= 0.04)
```

## 绑定确定性 量化算子 算子函数 (`calc_gold_cb_floor_and_curve_trigger`)

```python
def calc_gold_cb_floor_and_curve_trigger(gold_close: float,
    gold_ma60: float,
    us2y_delta_10d: float,
    spread_10y2y_delta_10d: float,
    etf_flow_delta: float = -1.0,
) -> dict:
    cb_floor_resilience = (etf_flow_delta <= 0) and (gold_close >= 0.985 * gold_ma60)
    curve_bull_steepening = (us2y_delta_10d <= -0.05) and (spread_10y2y_delta_10d >= 0.04)
    signal_score = (0.55 if cb_floor_resilience else 0.0) + (0.45 if curve_bull_steepening else 0.0)
    return {
        "cb_floor_resilience": cb_floor_resilience,
        "curve_bull_steepening": curve_bull_steepening,
        "signal_score": round(signal_score, 3),
    }
```

