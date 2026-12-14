# L1 数据分析 Skill 统计显著性、因果一致性与鲁棒性验收规约

本文档定义 `rooftop-data-skill-tester` 对任意 `data_analysis_skill` 执行自动化验收的四维数学与工程判定标准。

---

## 1. 函数契约与 AST 静态沙箱门控 (`Contract & AST Gate`)

- **标准入口签名**：
  ```python
  def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
  ```
- **输入列契约**：`df_bars` 按交易日升序排列，包含浮点列 `['open', 'high', 'low', 'close', 'volume', 'amount']`。
- **输出列契约**：返回与 `df_bars.index` 严格对齐的 `pd.DataFrame`，包含精确四列：
  - `score` (`float`)：连续标准化诊断/事件得分（无 `±Inf`）；
  - `upper_thresh` (`float`)：滚动触发上界；
  - `lower_thresh` (`float`)：滚动触发下界；
  - `detected` (`bool`)：当日信号是否触发。
- **AST 安全白名单**：仅允许导入 `math`、`numpy`、`pandas`；严禁 `os`、`sys`、`subprocess`、`socket`、`eval`、`exec`、`open`、`getattr` 及未来函数调用（`.shift(-k)`、`center=True`、`.bfill()`）。

---

## 2. 零前视因果前缀一致性门控 (`Zero-Lookahead Causality Gate`)

设长度为 $T$ 的历史日线序列为 $X_{1:T}$，任取截断点 $t_0 \in [\max(40, 2W), T - 10]$：

$$\Delta_{\text{prefix}}(t_0) = \max_{1 \le \tau \le t_0} \left| f(X_{1:T})_{\tau} - f(X_{1:t_0})_{\tau} \right|$$

- **通过判据**：`max_prefix_diff <= 1e-9`（理想纯滚动算子为精确 `0.0`），确保 $t$ 时刻信号绝不引用 $t+1 \dots T$ 未来行情或全样本均值/标准差。

---

## 3. 统计显著性与条件效应门控 (`Statistical Significance Gate`)

在评估区间 `[start_date, end_date]` 与前瞻窗口 $H$（`--horizon`，默认 `10` 个交易日）上，对比信号触发样本集 $S_1 = \{t : \text{detected}_t = \text{True}\}$ 与未触发基线集 $S_0 = \{t : \text{detected}_t = \text{False}\}$ 的事后客观目标响应 $Y_{t, t+H}$：

$$t_{\text{stat}} = \frac{\bar{Y}_{S_1} - \bar{Y}_{S_0}}{\sqrt{\frac{s_{S_1}^2}{|S_1|} + \frac{s_{S_0}^2}{|S_0|} + \epsilon}}$$

- 由自由度 $\nu$ 计算双侧 $p\text{-value}$ 与显著性强度 $-\log_{10}(p)$。
- **显著性参考阈值**：双侧 `p_value < alpha`（默认 `alpha = 0.05`，即 $-\log_{10}(p) > 1.301$）。当特定极小样本标的池内触发次数稀少时，结合 `ROC-AUC` 与因果鲁棒性综合给出了明确分级诊断。

---

## 4. 事件校准与二分类混淆矩阵 (`Event Calibration Gate`)

以每个 `data_analysis_skill` 绑定的事后客观真值模式（`ground_truth_mode`：如 `breakout_hold`、`reversal_bounce`、`atr_inflection`、`left_tail`）构造二元真值标签 $G_t \in \{0, 1\}$：

- **混淆矩阵**：`TP`（真阳性）、`FP`（假阳性）、`FN`（假阴性）、`TN`（真阴性）
- **核心校准指标**：
  - $\text{Precision} = \frac{TP}{TP + FP}$，$\text{Recall} = \frac{TP}{TP + FN}$
  - $F_1 = \frac{2 \cdot \text{Precision} \cdot \text{Recall}}{\text{Precision} + \text{Recall}}$
  - $\text{ROC-AUC}$：基于 Mann-Whitney 秩统计量衡量连续 `score` 对真值事件的排序区分度
  - $\text{Brier Score} = \frac{1}{N} \sum_{t=1}^{N} (\hat{p}_t - G_t)^2$（越小代表概率校准越准确）

---

## 5. 脏数据与极端尖峰注入压测 (`Dirty-Data Robustness Gate`)

按 `--dirty-noise-pct`（默认 `5.0%`）对真实 K 线面板施加多组对抗扰动：

1. **随机 `NaN` 缺失段注入**：随机抹除单日与连续多日 OHLCV 数值，验证因果前推清洗无异常抛错且输出无 `Inf`；
2. **`±5σ` 极端异常尖峰注入**：注入孤立乌龙指尖峰，验证 MAD / 分位数缩尾防护门不会导致全局阈值坍塌；
3. **高斯微幅噪声抖动**：叠加微幅价格扰动，测量扰动前后 `score` 序列秩相关保持率与布尔信号一致率；
4. **综合鲁棒性通过判据**：5 项代码鲁棒性子测试（语法/AST、零前视因果、缺失值 `NaN` 容错、极端尖峰抗噪、零方差平坦序列保护）全部通过。
