# L2 算子子 Skill · 红利十年通道分位数与红利-科技跷跷板配比器 (F_R05)

- **所属投研体系**: `RoofTop官方投研`
- **节点层级标识**: `L2_F_R05_DIVIDEND_BARBELL`
- **核心职责摘要**: 通过无量纲通道分位数（0~1）与科技拥挤度动态调配高股息红利防守端与科技成长进攻端仓位。

## 触发判据与边界条件

```text
Channel_Pos <= 0.25 & Tech_Overheated -> 70/30 防守 | Tech_Washed_Out -> 30/70 进攻 | 50/50 均衡
```

## 绑定确定性量化算子函数 (`calc_dividend_channel_and_barbell_weights`)

```python
def calc_dividend_channel_and_barbell_weights(div_channel_pos: float, tech_val_percentile: float, chive_pct: float
) -> dict:
    channel_pos = round(max(0.0, min(1.0, div_channel_pos)), 3)
    div_cheap = channel_pos <= 0.25
    tech_overheated = (tech_val_percentile >= 0.80) or (chive_pct >= 72.0)
    if div_cheap and tech_overheated:
        div_w, tech_w, regime = 0.70, 0.30, "defensive_dividend_overweight"
    elif (not div_cheap) and (tech_val_percentile <= 0.35) and (chive_pct <= 42.0):
        div_w, tech_w, regime = 0.30, 0.70, "offensive_tech_overweight"
    else:
        div_w, tech_w, regime = 0.50, 0.50, "balanced_barbell"
    return {
        "channel_pos": channel_pos,
        "div_cheap": div_cheap,
        "tech_overheated": tech_overheated,
        "dividend_weight": div_w,
        "tech_weight": tech_w,
        "regime": regime,
    }
```

