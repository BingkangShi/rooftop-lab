# L1 子技能 01：中债 1Y/10Y/30Y 收益率期限结构、期限利差与中美利差宏观锚及久期配置建议

- **所属异构 Skill**：`da-bond-target-analysis`（债基与固收利率期限结构及底层穿透数据分析 Skill）
- **绑定底层算子**：[../operators/bond_target_ops.py](../operators/bond_target_ops.py)（`overview` / `rates`）

---

## 1. 主权国债收益率曲线四大核心监测锚

固收组合的收益来源由 **票息收入（Carry）**、**期限结构骑乘收益（Roll-down）** 与 **利率变动资本利得（Duration Gain/Loss）** 三部分构成。配置债基前必须首先锚定无风险利率曲线所处的历史分位与斜率：

| 核心利率/利差指标 | 字段标识 | 宏观与债市定价含义 |
| :--- | :--- | :--- |
| **中国 10 年期国债收益率** | `cngb_10y_latest_pct` (`CNGB.10Y`) | 国内长端无风险定价总锚；结合近 1 年历史分位（`percentile_1y`）与 20D/60D 变动 `bps` 判断长债交易拥挤度 |
| **中国 1 年期国债收益率** | `cngb_1y_latest_pct` (`CNGB.1Y`) | 银行间短端资金面与货币政策松紧风向标，决定短债/同业存单底仓票息水平 |
| **中债 `10Y - 1Y` 期限利差** | `cngb_10y_1y_spread_bps` | 衡量曲线陡峭度（Steepness）：利差 > `40 bps` 正斜率充分时，5–10Y 政金债/国债具备显著骑乘保护；利差极度平坦时拉长久期赔率下降 |
| **中债 `30Y - 10Y` 超长端利差** | `cngb_30y_10y_spread_bps` | 衡量超长久期国债相对 10Y 国债的期限溢价补偿是否充足 |
| **中美 `10Y` 国债利差 (`US - CN`)** | `us_cn_10y_spread_bps` | 反映跨境利差倒挂幅度与外部汇率约束，决定国内短端政策利率进一步大幅下调的空间与节奏 |

---

## 2. 收益率曲线形态演化（当前 vs 60 日前）与久期配置矩阵

算子通过 `yield_curve_points` 对比全期限关键节点当前收益率 `cngb` 与 60 交易日前收益率 `cngb_60d_ago`：

- **牛陡（Bull Steepening）**：短端利率快速下行、`10Y-1Y` 利差走阔 → 中长久期利率债主升窗口；
- **牛平 / 低利率窄幅震荡（Low-Rate Bull Flattening / Range）**：长端处于历史低分位、票息保护变薄，但正斜率仍在 → 推荐 **`3.0Y – 6.5Y` 哑铃型配置**（一端配零信用风险短端存单/短债保流动性，另一端配 5–10 年国开/国债指数博取骑乘与波段，严控高溢价次级信用债）；
- **熊陡 / 熊平（Bear Steepening / Flattening）**：资金面收紧或通胀/供给冲击推动长端快速上行 → 迅速缩短组合久期至 `1.0Y – 2.5Y`，规避高久期与高杠杆信用债估值双杀。

---

## 3. 算子执行入口

调用 [../operators/bond_target_ops.py](../operators/bond_target_ops.py) 的 `rates` 子命令，可输出最新 `rate_environment` 全量指标、各期限节点分位数与变动 `bps`、`yield_curve_points` 60 日前后曲线对比以及结构化久期建议 `recommended_duration` 与 `rate_regime_summary`。
