# L2 算子子 Skill · 存货+预付款锁产能验证与渠道压货排雷门 (F_R03)

- **所属投研体系**: `RoofTop官方投研`
- **节点层级标识**: `L2_F_R03_INVENTORY_PREPAID`
- **核心职责摘要**: 对上游瓶颈原厂锁产能赋予加分，对下游模组高价补库或消费品渠道塞货（净现比<0.70）执行一票否决排雷。

## 触发判据与边界条件

```text
Upstream & Prepaid_Delta>=20% & OCF/NP>=0.75 (Bull) | Downstream & Inv_Days_Delta>=12% & OCF/NP<0.70 (Landmine)
```

## 绑定确定性量化算子函数 (`calc_inventory_prepaid_forensic_score`)

```python
def calc_inventory_prepaid_forensic_score(inv_days_delta_pct: float, prepaid_ratio_delta_pct: float, ocf_to_np: float, is_upstream_fab_or_chip: bool
) -> dict:
    supply_chain_lock_bull = is_upstream_fab_or_chip and (prepaid_ratio_delta_pct >= 20.0) and (ocf_to_np >= 0.75)
    channel_stuffing_landmine = (not is_upstream_fab_or_chip) and (inv_days_delta_pct >= 12.0) and (ocf_to_np < 0.70)
    return {
        "supply_chain_lock_bull": supply_chain_lock_bull,
        "channel_stuffing_landmine": channel_stuffing_landmine,
        "ocf_to_np": round(ocf_to_np, 3),
    }
```

