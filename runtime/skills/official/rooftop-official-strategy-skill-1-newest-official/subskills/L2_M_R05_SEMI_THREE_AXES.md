# L2 算子子 Skill · 高Beta半导体三板斧与云软件现金流轮动 (M_R05)

- **所属创作者体系**: `RoofTop官方投研`
- **节点层级标识**: `L2_M_R05_SEMI_THREE_AXES`
- **核心职责摘要**: 当上游算力硬件逼近前高密集成交区（空间<=4%）或下游现金流云软件相对走强时，锁定波段浮盈并切换防守。

## 触发判据与边界条件

```text
Upside_To_60D_High <= 4.0% OR (Cloud_Ret_20D - Semi_Ret_20D) >= 2.0%
```

## 绑定确定性 量化算子 算子函数 (`calc_semi_three_axes_risk_gate`)

```python
def calc_semi_three_axes_risk_gate(semi_close: float, semi_high_60d: float, semi_ret_20d: float, cloud_ret_20d: float
) -> dict:
    upside_room_pct = round((semi_high_60d - semi_close) / max(semi_close, 1e-6) * 100.0, 2)
    poor_reward_risk = upside_room_pct <= 4.0 and semi_ret_20d > 8.0
    cloud_outperforming = (cloud_ret_20d - semi_ret_20d) >= 2.0
    trigger_three_axes = poor_reward_risk or (cloud_outperforming and semi_ret_20d > 0)
    return {
        "upside_room_pct": upside_room_pct,
        "poor_reward_risk": poor_reward_risk,
        "cloud_outperforming": cloud_outperforming,
        "trigger_three_axes": trigger_three_axes,
    }
```

