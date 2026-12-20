# L2 算子子 Skill · 美元流动性三方抢钱与准备金枯竭检测器 (M_R02)

- **所属创作者体系**: `RoofTop官方投研`
- **节点层级标识**: `L2_M_R02_LIQUIDITY_DRAIN_TRIAD`
- **核心职责摘要**: 当隔夜逆回购蓄水池耗尽且TGA补库直接抽干商业银行准备金时，触发高Beta科技硬件去杠杆减仓。

## 触发判据与边界条件

```text
ON_RRP / WALCL <= 0.03 AND Net_Liquidity_4W_Delta_Pct < -1.0%
```

## 绑定确定性 量化算子 算子函数 (`calc_usd_net_liquidity_drain`)

```python
def calc_usd_net_liquidity_drain(walcl_bn: float, tga_bn: float, on_rrp_bn: float, prev_net_liq_bn: float) -> dict:
    net_liq_bn = round(walcl_bn - tga_bn - on_rrp_bn, 2)
    delta_pct = round((net_liq_bn - prev_net_liq_bn) / max(abs(prev_net_liq_bn), 1.0) * 100.0, 3)
    rrp_exhausted = (on_rrp_bn / max(walcl_bn, 1.0)) <= 0.03
    triad_squeeze = rrp_exhausted and (delta_pct < -1.0)
    return {
        "net_liquidity_bn": net_liq_bn,
        "delta_pct": delta_pct,
        "rrp_exhausted": rrp_exhausted,
        "triad_squeeze": triad_squeeze,
    }
```

