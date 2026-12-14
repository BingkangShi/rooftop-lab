# L1 子技能 03：底层资产穿透检验器 —— 重仓券种结构、杠杆率与二级资本债/永续债/次级债信用风险排查

- **所属异构 Skill**：`da-bond-target-analysis`（债基与固收利率期限结构及底层穿透数据分析 Skill）
- **绑定底层算子**：[../operators/bond_target_ops.py](../operators/bond_target_ops.py)（`penetrate`）与沙箱算子 [../generated_analysis.py](../generated_analysis.py)

---

## 1. 为什么债基必须做“底层资产穿透”？

许多投资者仅凭基金名称中的“纯债”或“稳健”二字买入，却忽略了季报底层持仓中的三类隐蔽风险源：

1. **银行二级资本债与永续债（次级清偿顺位与不赎回/利差走阔风险）**：
   虽然发行主体多为商业银行、表观主体评级达 AAA，但含有**减记/转股次级条款与赎回权博弈**。在债市理财赎回负反馈（如 2022 年末）或低票息环境下，二级资本债与永续债的信用利差走阔弹性远大于国开债，极易造成纯债基金出现 `-2% ~ -4%` 的意外回撤。
2. **股票与可转债含权敞口（名债实股风险）**：
   一级/二级债基若持仓 `10%–20%` 股票或高估值转债，在权益熊市中无法提供避险对冲保护。
3. **次级贷 / 不良或低等级 ABS 次级档敞口（实质信用违约风险）**：
   底层若涉足消费次级贷 ABS 次级档或低评级弱资质城投/民企私募债，一旦底层现金流恶化将发生不可逆的净值减记。

---

## 2. 逐只逐券三级穿透审计清单（`penetrate`）

在 [../operators/bond_target_ops.py](../operators/bond_target_ops.py) 的 `penetrate` 动作中，算子对目标债基输出完整三级穿透报告：

### 第一级：大类资产与跨季度杠杆轨迹（`asset_allocation`）
- 当前报告期 `bond_pct`（债券占基金资产净值比 = 组合杠杆率）、`stock_pct`（股票占比）、`cash_pct`（现金占比）；
- 过去 4 个季度（`history_dates`、`history_bond_pct`、`history_stock_pct`）杠杆率增减变化，识别基金经理是否在低利率高位激进加杠杆。

### 第二级：重仓券结构与次级条款定量汇总（`penetration_summary`）
- `top_holdings_total_pct`：前五大重仓债券合计占净值比例；
- 分类占比拆解：`rate_bond_top_pct`（国债/政策性金融债占比）、`cd_top_pct`（同业存单占比）、`credit_bond_top_pct`（普通高等级信用债占比）、`convertible_top_pct`（可转债占比）；
- 风险专项核查：
  - `subordinated_perpetual_top_pct` & `has_subordinated_or_perpetual`：次级债/二级资本债/永续债占比与检出标记；
  - `subprime_loan_abs_top_pct` & `has_subprime_or_low_grade`：次级贷/ABS次级档敞口与检出标记；
  - `subprime_audit_conclusion` 与 `subprime_badge`：一句式穿透审计定性结论，配合 `investment_verdict` 给出明确配置定位。

### 第三级：前五大/十大重仓债券逐笔档案（`top_bond_holdings`）
逐笔列出 `bond_code`、`bond_name`、`nav_ratio_pct`（占净值比）、`market_value_wan`（持仓市值万元）、`category`（券种分类）、`credit_level`（信用与清偿顺位）、`is_subordinated`、`is_subprime_or_abs_sub` 与 `risk_note` 风险提示。

---

## 3. 沙箱固收净值尾部冲击因果诊断（[../generated_analysis.py](../generated_analysis.py)）

在「数据处理skill测试」沙箱中，针对债券 ETF 或固收净值时间序列，[../generated_analysis.py](../generated_analysis.py) 计算严格无未来函数的 **票息平滑度失真（Carry-to-Volatility Breakdown）× 下行半方差跳跃（Rate/Credit Shock Downside Jump）× 水下回撤加速斜率** 联合预警分，客观核验其对事后 `T+H` 左尾净值回撤（`left_tail`）的提前检出率与抗噪能力。
