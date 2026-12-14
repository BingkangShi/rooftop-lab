# L1 子技能 02：资产负债与现金流财务排雷安全度、PE/PB 估值水位核验（Step 3 & Step 4）

- **所属异构 Skill**：`da-stock-target-analysis`（A股个股五步选股与深度诊断数据分析 Skill）
- **绑定底层算子**：[../operators/stock_target_ops.py](../operators/stock_target_ops.py)（`rank --sort-by safety|valuation` / `diagnose`）

---

## 1. 步骤 3：资产负债表安全与现金流排雷审计（`step3_safety_audit`，权重 20%）

高表观利润若缺乏真实现金流支撑或伴随高危资产负债恶化，极易演化为“价值陷阱”。本模块区分 **非金融企业** 与 **商业银行** 执行差异化排雷审计，输出 `safety_score`（0–100 分）及红绿旗清单（`audit_flags`）：

### 1.1 非金融实体企业审计指标
- **杠杆水平（`debt_ratio_pct`）**：资产负债率是否处于同行业稳健区间，防范高有息负债财务费用侵蚀利润。
- **利润含金量（`cashflow_to_profit` 净现比）**：`经营活动现金流量净额 / 净利润`。当 `净现比 >= 1.0` 时授予 `经营现金流充沛` 绿旗；持续显著低于 `0.70` 且伴随应收激增时触发排雷降分。
- **营运周转健康度**：`inventory_turnover_days`（存货周转天数）与 `receivable_turnover_days`（应收账款周转天数），甄别下游渠道压货或赊销虚增收入风险。

### 1.2 商业银行专项审计指标
- **不良贷款率（`bank_npl_ratio`）**：核验信贷资产质量是否保持低位或连续季度下行。
- **拨备覆盖率（`bank_provision_coverage`）**：核验风险抵补缓冲垫厚度。
- **净息差（`bank_nim`）**：核验生息资产收益率与付息成本差是否企稳。

### 1.3 自动化红绿旗标签（`green_flags` / `red_flags`）
- **绿旗质量认证（`green_flags`）**：如 `ROE>=15%高盈利质量`、`扣非净利同比高增`、`单季扣非环比高增`、`经营现金流充沛(净现比>1.0)`、`营运周转高效`、`高股息安全垫` 等。
- **红旗风险警示（`red_flags`）**：如扣非净利大幅下滑、净现比持续偏弱、资产负债率高企、存货/应收周转异常拉长或估值严重透支等，辅助投研第一时间排雷。

---

## 2. 步骤 4：估值安全边际与三年历史分位核验（`step4_valuation`，权重 20%）

基于近 3 年日频历史估值序列，多维交叉评估当前股价的安全边际，输出 `valuation_score`（0–100 分）与 `valuation_status`（如 `低估高性价比`、`合理偏低`、`估值均衡`、`溢价偏高`）：

1. **绝对与相对倍数**：`pe_ttm`（滚动市盈率）、`pb`（市净率）、`market_cap_yi`（总市值，亿元）。
2. **三年历史纵向分位数**：`pe_percentile`（近 3 年 PE 分位 %）与 `pb_percentile`（近 3 年 PB 分位 %），避免在周期顶部低表观 PE 或情绪亢奋高分位追高。
3. **盈利-估值匹配性价比**：
   - `pb_roe_ratio`：衡量单位净资产溢价与净资产回报率的匹配度；
   - `peg_implied`：衡量成长赛道估值倍数相对扣非增速的透支程度；
   - `dy_ttm`（滚动股息率 %）：衡量高股息红利底仓的现金回报保护垫。

---

## 3. 算子执行入口

调用 [../operators/stock_target_ops.py](../operators/stock_target_ops.py) 的 `rank --sort-by safety` 可筛选全市场或指定行业内财务最干净、零红旗的高安全度个股；调用 `rank --sort-by valuation` 可定位估值分位最低、性价比最优的候选标的。
