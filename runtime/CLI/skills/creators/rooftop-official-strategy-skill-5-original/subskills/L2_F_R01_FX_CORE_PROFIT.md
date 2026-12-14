# L2 算子子 Skill · 扣非净利汇兑还原与双季环比排雷器 (F_R01)

- **所属投研体系**: `RoofTop官方投研`
- **节点层级标识**: `L2_F_R01_FX_CORE_PROFIT`
- **核心职责摘要**: 严格使用 notice_date <= t_0 已披露季报，区分汇率导致的业绩假摔错杀与连续两个单季度主业恶化。

## 触发判据与边界条件

```text
Restored_NP = Deduct_NP + FX_Loss; Two_Quarter_Deterioration == True -> VETO
```

## 绑定确定性量化算子函数 (`calc_fx_restored_core_profit`)

```python
def calc_fx_restored_core_profit(deduct_np: float, prev_deduct_np: float, fx_loss: float = 0.0, prev_q4_deduct_np: float = 1.0
) -> dict:
    restored_np = round(deduct_np + fx_loss, 4)
    reported_yoy = round((deduct_np - prev_deduct_np) / max(abs(prev_deduct_np), 1e-6) * 100.0, 2)
    restored_yoy = round((restored_np - prev_deduct_np) / max(abs(prev_deduct_np), 1e-6) * 100.0, 2)
    two_quarter_deterioration = (prev_q4_deduct_np <= 0) and (restored_yoy < 0)
    fx_false_drop = (reported_yoy < -15.0) and (restored_yoy > 10.0) and (not two_quarter_deterioration)
    return {
        "restored_np": restored_np,
        "reported_yoy_pct": reported_yoy,
        "restored_yoy_pct": restored_yoy,
        "fx_false_drop": fx_false_drop,
        "two_quarter_deterioration": two_quarter_deterioration,
    }
```

