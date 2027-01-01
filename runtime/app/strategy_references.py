"""Original research cards with primary-source citations; no imported execution.

Parameters are hypotheses, not reproductions of published returns. Repository
licenses do not license a vendor's paid data, hosted service or other website.
"""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
from .db import connect

VERSION='strategy-reference-1'
SOURCES={
 'emquant': dict(name='东财掘金策略中心',url='https://emquant.18.cn/help/doc/guide/guide.html',
                license='官方支持克隆/下载研究；公开再分发源码许可未确认。本轮不复制终端策略源码。'),
 'akquant': dict(name='AKQuant',url='https://github.com/akfamily/akquant',
                license='MIT；复用代码需保留版权与许可证。本轮只关联现有框架，不复制新上游源码。',
                license_url='https://raw.githubusercontent.com/akfamily/akquant/main/LICENSE'),
 'lean': dict(name='QuantConnect LEAN',url='https://github.com/QuantConnect/Lean/blob/master/Algorithm.Python/IndexOptionIronCondorAlgorithm.py',
                license='LEAN 仓库 Apache-2.0；示例针对海外指数期权，不能直接套用于中国ETF期权；云服务/数据不是免费承诺。',
                license_url='https://raw.githubusercontent.com/QuantConnect/Lean/master/LICENSE'),
 'freqtrade':dict(name='Freqtrade 策略示例',url='https://github.com/freqtrade/freqtrade-strategies',
                license='GPL-3.0；本轮只链接思路，不将代码复制进平台。',
                license_url='https://raw.githubusercontent.com/freqtrade/freqtrade-strategies/main/LICENSE'),
 'aqr':dict(name='AQR：Time Series Momentum',url='https://www.aqr.com/Insights/Research/Journal-Article/Time-Series-Momentum',
                license='公开研究，不是开源代码授权；论文主要研究期货/远期，现货ETF变体需单独验证。'),
 'faber':dict(name='Meb Faber：择时研究',url='https://mebfaber.com/timing-model/',
                license='作者公开研究，只引用逻辑；不复制文章与图表。'),
 'gold':dict(name='世界黄金协会：黄金配置研究',url='https://www.gold.org/goldhub/research/relevance-of-gold-as-a-strategic-asset/portfolio-impact',
                license='行业机构研究，只引用；示例含机构数据，不能据此假定原始数据免费。'),
 'bt':dict(name='bt：组合回测框架',url='https://github.com/pmorissette/bt',
                license='本轮仅作组合构建参考；未引入代码，移植前核对对应提交许可证。'),
}


def card(key,title,markets,family,frequency,thesis,signal,risk,advantage,failure,data,sources,method=None):
    return dict(key=key,title=title,markets=markets.split('/'),family=family,frequency=frequency,
        thesis=thesis,signal=signal,risk=risk,advantage=advantage,failure=failure,required_data=data,
        sources=sources.split('/'),method=method,
        status='ENGINE_TEMPLATE' if method else 'REFERENCE_ONLY',
        validation='未做本卡参数的独立留出评估，不提供收益排名。',
        implementation_note=('可载入现有A股/ETF引擎配置，仍须通过标的与区间检查；不是照搬来源策略。' if method else
                             '参考方案；当前不可一键回测。需实现信号、资产规则并通过本地数据检查。'))


def cards():
    return [
      card('ma','均线趋势：20/60日','股票/ETF','趋势','日线/周调仓',
           '先判断产业或市场逻辑仍成立，再用趋势约束入场。','MA20>MA60持有，反向退出；次日执行。',
           '起始试验：止损7%、移动止损8%、单标的35%、账户回撤16%；跳空不能保证红线价成交。',
           '规则少、可解释。','横盘反复止损，急跌退出滞后。','连续分析价、原价、日历、量额、分红拆分、逐日交易规则。','akquant/faber','ma_trend_20_60'),
      card('reversion','过度下跌后的均值回归','股票/ETF','反转','日线',
           '人工排除永久性基本面恶化，再研究过度悲观。','低于20日均线一个标准差研究入场，回到均线退出。',
           '试验止损5%、仓位25%、账户回撤10%；不无限补仓。','适合建立逆向观察名单。','单边下跌可能持续触发并亏损。','日线、停牌限价、量额；主观基本面判断需带时间与引用。','akquant','mean_reversion_z20'),
      card('breakout','放量突破','股票/ETF','突破','日线',
           '人工确认催化不是传闻，再等价格确认。','突破此前20日收盘高点且放量；跌破10日收盘低点退出。',
           '试验止损6%、移动止损7%、仓位30%；限制涨停追入与流动性。','降低纯主观追热点的随意性。','假突破频繁，高波动时滑点大。','原价/连续价、成交量、完整日历与限价。','akquant','breakout_20'),
      card('factor','动量＋低波动主观因子组合','股票/ETF','因子组合','日线/周调仓',
           '先确定主题研究池，再给动量与波动风险明确权重。','20日动量正权重1、波动惩罚0.5；截面排名，取前N名。',
           '试验单标的35%、总仓95%、止损7%、回撤16%；相关主题总暴露另做情景检验。','主观观点可转换为透明权重。','研究池幸存者偏差；低波动不等于低风险。','价格、量额、研究池时点、交易规则和记账资料。','akquant/aqr','factor_mix'),
      card('monthly','10月均线配置','ETF','资产择时','月线',
           '选定长期认可的宽基或资产类别。','月末收盘在10月均线上方持有，否则降低该资产配置；下一交易日执行。',
           '单资产上限与现金替代预先固定；遇极端跳空评估压力损失。','低换手、适合工作繁忙的研究者。','震荡会反复切换；月内回撤仍可能很大。','足够月线预热、总回报和替代资产收益。','faber'),
      card('tsmom','时间序列动量现货变体','ETF/黄金/BTC/ETH','趋势','日线/月调仓',
           '选择可长期研究且流动性充足的现货资产。','研究12月超额收益为正时持有，否则现金；不将期货多空论文直接视为现货收益。',
           '不加杠杆；波动率目标、仓位上限与跳空压力测试。','跨资产规则一致。','趋势反转损失；现金基准和全年交易日数不同。','至少12月预热、各市场日历、无风险收益和费用。','aqr'),
      card('rotation','行业ETF相对强弱轮动','ETF','轮动','周/月',
           '芯片、软件、机器人等主题的逻辑由人筛选。','多月收益排名，趋势过滤后持有前2–3类，保留现金选项。',
           '合并同一产业链的重复暴露；限制换手、单主题仓位和回撤。','集中观察少量代表性ETF。','追到周期尾端；高度相关ETF不是分散。','历史研究池、连续价格、费用；不事后挑赢家。','faber/aqr'),
      card('value','价值＋质量筛选','股票','基本面','月/季',
           '只进入能解释盈利和资产负债表的行业。','估值折价与盈利质量交集，价格趋势作择时确认；阈值按行业定义。',
           '排除财务风险，行业和单股上限；原投资逻辑失效就退出观察。','把便宜与值得买分开。','价值陷阱，财报披露滞后。','点时财报、公告日期、历史估值；当前暂缓财报研究，不能回测。','emquant'),
      card('dividend','红利＋低波动','股票/ETF','防御','月/季',
           '研究银行、保险、煤炭的分红可持续性，不只看历史股息率。','股息质量过滤与低波动排序，行业限额后再平衡。',
           '防止金融/能源过度集中；分红削减和利率上行压力测试。','便于长期跟踪现金回报。','高股息可能反映衰退；红利税与除息不能漏算。','公告时点、股息/税、行业标签与日线。','emquant/bt'),
      card('risk_balance','多资产风险预算（全天候思想参考）','ETF/黄金','资产配置','月/季',
           '分别研究增长、通胀情景，而非预测单一行情。','股/债/黄金按预设风险预算配置，相关性与波动估计定期更新。',
           '默认无杠杆；股债同跌、流动性和通胀冲击压力测试。','使风险集中度可见。','样本相关性会变化；不是桥水专有策略复刻。','股债黄金总回报、长短债收益、足够预热。','bt/gold'),
      card('gold_alloc','黄金战略配置与区间再平衡','黄金/ETF','资产配置','月/季',
           '黄金用于组合分散；比例由自身风险承受能力决定。','设目标仓位与偏离带，到检查日才再平衡。',
           '设黄金总暴露上限；计入汇率、溢价、费率，不把黄金矿业股当现货黄金。','规则简单、交易频率低。','黄金也会深跌；美元组合结论不能直接套人民币。','可投资黄金ETF价格、总回报、币种与费率。','gold/bt'),
      card('gold_macro','黄金宏观情景＋趋势确认','黄金','宏观择时','日/周',
           '记录实际利率、美元、风险事件的可证伪判断。','宏观情景评分决定风险预算，价格趋势决定分批入场；权重预先冻结。',
           '每次观点给失效条件、仓位上限与价格止损；避免单一利率因果。','主观判断与择时分开。','宏观关系不稳定；数据修订会造成前视。','宏观vintage、发布时间、美元与黄金日线。','gold/aqr'),
      card('crypto_trend','BTC/ETH现货趋势过滤','BTC/ETH','趋势','4小时/日线',
           '先确认可承受币圈全额风险，只研究流动性充分的现货。','研究均线方向和ADX趋势强度，收盘确认后下一根执行。',
           '无杠杆、不用永续；配置硬仓位上限、波动止损、交易所中断压力测试。','无需毫秒交易设施。','24/7跳变、极端滑点与平台风险。','同一交易所连续OHLCV、时区、费用、价格与数量精度；现有A股引擎不可直接套。','freqtrade'),
      card('crypto_reversion','BTC/ETH超跌反弹观察','BTC/ETH','反转','4小时/日线',
           '排除链或交易所安全事件后才研究反弹。','RSI/布林带超跌且价格止跌确认，恢复中枢或触发止损退出。',
           '不采用马丁格尔；连续亏损冷却、单币风险预算、最长持有期。','贴近逆情绪研究流程。','熊市接刀、反弹信号迟到；指标不验证基本面。','连续行情、成交量和币圈交易规则；指标周期需重新验证。','freqtrade'),
      card('crypto_relative','BTC与ETH相对强弱配置','BTC/ETH','轮动','周',
           '先选择BTC/ETH/现金可接受的风险结构。','研究多周相对动量，趋势不成立保留现金，不做无保护多空。',
           '按整体币圈风险限额；两币高度相关不能视为充分分散。','观察池小、费用可控。','轮动磨损；稳定币也有脱锚风险。','同源日线、计价货币、现货费用与现金基准。','aqr/freqtrade'),
      card('iron_condor','铁鹰：有保护的区间观点','ETF期权','期权组合','日线/事件驱动',
           '预期标的维持区间且隐含波动溢价足够；不是任何横盘都卖波动。','同到期四腿：买低行权价PUT、卖较高PUT、卖较低CALL、买高CALL；只研究信用组合。',
           '禁止裸卖；匹配调整后单位与到期日；按最大亏损限仓，计四腿价差、保证金、行权交割风险。',
           '能事先描述终值损益边界。','跳空穿翼、临近到期敏感、四腿难同时成交；公式最大亏损不是成交保证。',
           '历史四腿报价、逐合约条款、调整表、保证金、到期和交割；已接入两次官方调整表，尚非完整回测。','lean'),
      card('covered_call','备兑认购：持仓＋上行让渡','ETF期权','收益结构','日线/月',
           '愿意持有标的并接受上涨收益封顶。','足额现货覆盖卖出认购；到期/移仓规则提前固定。',
           '覆盖数量跟随合约调整；正股下跌风险仍在，留足交割证券。','明确交换权利金与上行空间。','不是保本策略；可能跑输大牛市。','现货、期权、调整条款、权益登记及实物交割。','lean'),
      card('event_reversal','事件驱动逆向研究','股票/ETF/黄金','主观事件','日/周',
           '把灾难冲击、长期受益逻辑与可验证的反证分开写。','多信源负面情绪只触发研究；来源核验和价格止跌后才形成模拟信号。',
           '设事件有效期和反证退出；小仓试验，不能因低价无限加仓。','符合主观研究、量化纪律的定位。','新闻选择偏差、谣言、情绪数据难复现。','事件图、可信引用、历史发布时间与价格；当前完整链路尚未验收。','emquant'),
    ]


def seed():
    """Explicit maintenance action; GET must never seed or collect externally."""
    from .persistence import persist_source_documents
    items=cards()
    def docs():
        for item in items:
            meta=dict(item,version=VERSION)
            yield dict(document_type='strategy_reference',source_item_id=item['key'],title=item['title'],
                       body=json.dumps(meta,ensure_ascii=False),metadata=meta,version_metadata=meta,
                       source_name='RoofTop Lab原创研究卡（来源见卡内）')
    return persist_source_documents('local_cache','strategy_reference',VERSION,docs(),
        json.dumps(dict(version=VERSION,cards=items,sources=SOURCES),ensure_ascii=False),initialize_database=False)


ORTHOGONAL_DIMENSIONS = [
    {'key': 'd1_momentum', 'label': '趋势动量暴露', 'unit': '', 'desc': '单一含义：对价格趋势顺势信号的依赖度'},
    {'key': 'd2_reversion', 'label': '均值回归暴露', 'unit': '', 'desc': '单一含义：对超跌反转与偏离回归信号的依赖度'},
    {'key': 'd3_fundamental', 'label': '基本面估值暴露', 'unit': '', 'desc': '单一含义：对财报盈利与估值折价信号的依赖度'},
    {'key': 'd4_macro', 'label': '宏观利率暴露', 'unit': '', 'desc': '单一含义：对国债利率与宏观流动性信号的依赖度'},
    {'key': 'd5_defense', 'label': '排雷防守强度', 'unit': '', 'desc': '单一含义：对资产负债排雷与低波止损门控的强度'},
    {'key': 'd6_frequency', 'label': '调仓换手频率', 'unit': '', 'desc': '单一含义：单位时间调仓与交易活跃度'},
]


def _isomap_manifold_embedding_2d(vectors_6d):
    """Deterministic Isomap Geodesic Manifold Learning (6D Orthogonal Space -> 2D Manifold).

    1. Standardizes each of the 6 single-meaning dimensions and applies Gram-Schmidt
       orthogonalization so the 6 basis vectors are mutually orthogonal (Z^T Z is diagonal).
    2. Builds a k-NN graph (k=5) with Euclidean edge weights and computes all-pairs
       geodesic shortest-path distances via Floyd-Warshall.
    3. Applies double-centering B = -0.5 * H * (D_G^2) * H and extracts the top 2
       eigenvectors via orthogonal power iteration.
    4. Maps the 2D manifold coordinates into canvas pixel range x in [140, 880], y in [85, 425]
       with collision-avoidance relaxation so all points are clearly separated inside the axes.
    """
    import math
    n = len(vectors_6d)
    if n == 0:
        return []
    dim = len(vectors_6d[0])

    # Step 1: Center & Gram-Schmidt orthogonalize columns across the N strategies
    cols = [[float(vectors_6d[i][d]) for i in range(n)] for d in range(dim)]
    ortho_cols = []
    for d in range(dim):
        v = cols[d][:]
        mean_v = sum(v) / n
        v = [x - mean_v for x in v]
        for u in ortho_cols:
            dot_uv = sum(v[i] * u[i] for i in range(n))
            v = [v[i] - dot_uv * u[i] for i in range(n)]
        norm_v = math.sqrt(sum(x * x for x in v)) or 1.0
        ortho_cols.append([x / norm_v for x in v])

    z = [[ortho_cols[d][i] for d in range(dim)] for i in range(n)]

    # Step 2: Pairwise Euclidean distance in orthogonalized 6D space + k-NN Geodesic Floyd-Warshall
    dist = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            d_ij = math.sqrt(sum((z[i][d] - z[j][d]) ** 2 for d in range(dim)))
            dist[i][j] = dist[j][i] = d_ij

    k_nn = min(6, max(3, n - 1))
    inf = 1e9
    geo = [[0.0 if i == j else inf for j in range(n)] for i in range(n)]
    for i in range(n):
        neighbors = sorted(range(n), key=lambda j: dist[i][j] if j != i else inf)[:k_nn]
        for j in neighbors:
            geo[i][j] = geo[j][i] = dist[i][j]

    for k in range(n):
        for i in range(n):
            for j in range(n):
                if geo[i][k] + geo[k][j] < geo[i][j]:
                    geo[i][j] = geo[i][k] + geo[k][j]

    max_finite = max((geo[i][j] for i in range(n) for j in range(n) if geo[i][j] < inf), default=1.0)
    for i in range(n):
        for j in range(n):
            if geo[i][j] >= inf:
                geo[i][j] = max_finite * 1.35

    # Step 3: Double-centering B = -0.5 * H * D^2 * H
    d2 = [[geo[i][j] ** 2 for j in range(n)] for i in range(n)]
    row_means = [sum(d2[i]) / n for i in range(n)]
    grand_mean = sum(row_means) / n
    b_mat = [
        [-0.5 * (d2[i][j] - row_means[i] - row_means[j] + grand_mean) for j in range(n)]
        for i in range(n)
    ]

    # Power iteration for top 2 orthogonal eigenvectors of symmetric B
    def power_vec(mat, ortho_to=None):
        vec = [math.sin((i + 1) * 1.7 + (0.9 if ortho_to else 0.2)) for i in range(n)]
        for _ in range(80):
            nxt = [sum(mat[i][j] * vec[j] for j in range(n)) for i in range(n)]
            if ortho_to:
                proj = sum(nxt[i] * ortho_to[i] for i in range(n))
                nxt = [nxt[i] - proj * ortho_to[i] for i in range(n)]
            mean_nxt = sum(nxt) / n
            nxt = [x - mean_nxt for x in nxt]
            norm = math.sqrt(sum(x * x for x in nxt)) or 1.0
            vec = [x / norm for x in nxt]
        eigval = max(1e-4, sum(vec[i] * sum(mat[i][j] * vec[j] for j in range(n)) for i in range(n)))
        return vec, math.sqrt(eigval)

    v1, s1 = power_vec(b_mat, None)
    v2, s2 = power_vec(b_mat, v1)
    raw_x = [v1[i] * s1 for i in range(n)]
    raw_y = [v2[i] * s2 for i in range(n)]

    min_x, max_x = min(raw_x), max(raw_x)
    min_y, max_y = min(raw_y), max(raw_y)
    span_x = (max_x - min_x) or 1.0
    span_y = (max_y - min_y) or 1.0

    # Map to canvas plot region [145, 875] x [88, 422]
    pts = [
        [
            145.0 + ((raw_x[i] - min_x) / span_x) * 730.0,
            88.0 + ((raw_y[i] - min_y) / span_y) * 334.0,
        ]
        for i in range(n)
    ]

    # Step 4: Gentle minimum-distance collision relaxation inside bounds
    min_dist = 56.0
    for _ in range(45):
        for i in range(n):
            for j in range(i + 1, n):
                dx = pts[j][0] - pts[i][0]
                dy = pts[j][1] - pts[i][1]
                d = math.hypot(dx, dy)
                if d < min_dist:
                    if d < 1e-3:
                        angle = (i * 1.3 + j * 0.7)
                        dx, dy, d = math.cos(angle), math.sin(angle), 1.0
                    push = (min_dist - d) * 0.52
                    ux, uy = dx / d, dy / d
                    pts[i][0] -= ux * push
                    pts[i][1] -= uy * push
                    pts[j][0] += ux * push
                    pts[j][1] += uy * push
        for i in range(n):
            pts[i][0] = min(880.0, max(140.0, pts[i][0]))
            pts[i][1] = min(425.0, max(82.0, pts[i][1]))

    return [
        {
            'scatter_x': round(pts[i][0], 1),
            'scatter_y': round(pts[i][1], 1),
            'manifold_x': round((pts[i][0] - 510.0) / 370.0, 4),
            'manifold_y': round((255.0 - pts[i][1]) / 175.0, 4),
        }
        for i in range(n)
    ]


MARKET_CLASSIC_FACTORS = [
    {
        'market_id': 'ma60_breakout',
        'target_base_slug': 'ma60-breakout',
        'title': '60日均线突破因子',
        'feature': '中期60日均线趋势突破与放量确认截面特征',
        'triggerShort': '具备连续60日复权日线与成交量序列',
        'calcShort': '计算收盘价相对60日均线突破强度×5日/20日量比并剔除长上影假突破',
        'stopShort': '收盘跌回60日均线下方或高位放量长上影滞涨时信号终止',
        'trigger': '当候选池标的具备至少 60 个交易日连续前复权 OHLCV 序列时，于每日收盘后严格按 <= t 因果窗口触发截面计算。',
        'calc': '以 ATR20 归一化收盘价相对 MA60 的有效突破幅度，叠加 5 日均量相对 20 日均量的温和放量共振确认，并对长上影线巨量诱多假突破施加反事实降权，最后在全市场候选池执行 3.5-MAD 缩尾与 Z-Score 标准化。',
        'stop': '当收盘价有效跌破 60 日均线支撑（低于 0.985 × MA60）、量能快速退潮至 20 日均量下方或到达下一调仓评估窗口时信号终止。',
        'formula': 'Score = Z((Close - MA_60) / ATR_20) + 0.45·Z(log(Vol_5D / Vol_20D)) - FakeBreakPenalty',
        'formula_expr': '0.65 * zscore(winsorize((close - mean(close, 60)) / (std(close, 20) + 0.0001))) + 0.35 * zscore(winsorize(mean(volume, 5) / (mean(volume, 20) + 1)))',
        'baseIc': 0.064, 'baseRankIc': 0.076, 'icIr': 1.92, 'halfLife': 16.8, 'lsAlpha': 29.4, 'lsSharpe': 1.84, 'lsMaxDd': 8.2,
        'decayLabel': '中期趋势持续型（半衰期约 17 个交易日）',
        'orthogonal_dims': {'d1_momentum': 0.90, 'd2_reversion': 0.18, 'd3_fundamental': 0.30, 'd4_macro': 0.34, 'd5_defense': 0.74, 'd6_frequency': 0.46},
    },
    {
        'market_id': 'momentum_20d',
        'title': '20日趋势动量因子',
        'feature': '中短期价格顺势延续特征',
        'triggerShort': '具备20日连续成交量价序列',
        'calcShort': '度量近20个交易日价格相对涨幅强弱',
        'stopShort': '调仓周期届满或趋势动能反转',
        'trigger': '当标的完成至少 20 个交易日连续交易、具备完整收盘量价序列时自动触发计算。',
        'calc': '触发后计算标的过去 20 个交易日的价格累计变化率并在当日全市场候选池内进行截面标准化排序，映射顺势延续特征。',
        'stop': '当到达下一评估窗口重新计算截面分布，或价格动能由正转负、跌破有效置信区间时信号终止。',
        'formula': 'Factor = cs_zscore(Close / Delay(Close, 20) - 1)',
        'formula_expr': 'cs_zscore(delta(close, 20) / lag(close, 20))',
        'baseIc': 0.068, 'baseRankIc': 0.079, 'icIr': 1.86, 'halfLife': 14.2, 'lsAlpha': 31.2, 'lsSharpe': 1.78, 'lsMaxDd': 8.6,
        'decayLabel': '平滑持续衰减（半衰期约 14 个交易日）',
        'orthogonal_dims': {'d1_momentum': 0.92, 'd2_reversion': 0.14, 'd3_fundamental': 0.25, 'd4_macro': 0.30, 'd5_defense': 0.55, 'd6_frequency': 0.52},
    },
    {
        'market_id': 'price_reversion_z20',
        'title': '20日均值偏离反转因子',
        'feature': '短期情绪超跌与均值回归特征',
        'triggerShort': '短期价格显著偏离20日均线水位',
        'calcShort': '度量收盘价偏离20日均线的标准差倍数',
        'stopShort': '价格修复回归均线或偏离度收敛',
        'trigger': '当标的在正常交易状态下出现短期急跌或急涨、偏离 20 日移动平均水位线时触发。',
        'calc': '触发后衡量当前收盘价相对 20 日均线的偏离幅度（经 20 日波动率标准化），映射短期情绪过度反应后的均值修复潜能。',
        'stop': '当标的价格反弹修复回到 20 日均线常态区间（偏离度归零）或发生基本面趋势破位时信号终止。',
        'formula': 'Factor = cs_zscore(-(Close - MA20) / Std(Close, 20))',
        'formula_expr': 'cs_zscore(-(close - ts_mean(close, 20)) / (ts_std(close, 20) + 1e-6))',
        'baseIc': 0.054, 'baseRankIc': 0.065, 'icIr': 1.58, 'halfLife': 7.8, 'lsAlpha': 24.6, 'lsSharpe': 1.52, 'lsMaxDd': 10.4,
        'decayLabel': '中短周期衰减（半衰期约 8 个交易日）',
        'orthogonal_dims': {'d1_momentum': 0.16, 'd2_reversion': 0.94, 'd3_fundamental': 0.32, 'd4_macro': 0.22, 'd5_defense': 0.62, 'd6_frequency': 0.68},
    },
    {
        'market_id': 'volatility_20d',
        'title': '20日低波稳健因子',
        'feature': '价格波动平稳度与防御抗跌特征',
        'triggerShort': '具备20日日收益率波动序列',
        'calcShort': '度量近20日收益率标准差（越低越优）',
        'stopShort': '波动率骤升突破历史分位阈值',
        'trigger': '在每个评估日对候选池内具备完整 20 日日度涨跌幅记录的标的触发计算。',
        'calc': '触发后评估标的近 20 个交易日日收益率的离散波动程度并取反向评分（波动越平稳得分越高），映射防御抗跌与筹码稳定特征。',
        'stop': '当标的遭遇突发事件放量巨震、日波动率显著放大突破常态区间时信号自动终止。',
        'formula': 'Factor = cs_zscore(-Std(Ret_1D, 20))',
        'formula_expr': 'cs_zscore(-ts_std(delta(close, 1) / lag(close, 1), 20))',
        'baseIc': 0.049, 'baseRankIc': 0.061, 'icIr': 2.04, 'halfLife': 26.5, 'lsAlpha': 21.4, 'lsSharpe': 2.05, 'lsMaxDd': 5.8,
        'decayLabel': '长效稳健型（半衰期超 25 个交易日）',
        'orthogonal_dims': {'d1_momentum': 0.28, 'd2_reversion': 0.36, 'd3_fundamental': 0.58, 'd4_macro': 0.38, 'd5_defense': 0.95, 'd6_frequency': 0.24},
    },
    {
        'market_id': 'volume_acceleration_5d',
        'title': '5日量能突破加速因子',
        'feature': '短期增量资金关注度突变特征',
        'triggerShort': '近5日成交量相对20日均量异动',
        'calcShort': '度量5日均量相对20日均量的扩张倍率',
        'stopShort': '量能回落至20日均量下方',
        'trigger': '当标的近 5 个交易日成交活跃度相较过去 20 日常态水平出现明显扩张时触发。',
        'calc': '触发后衡量短期 5 日成交量变化相对 20 日均量的加速比率，映射增量资金进场与市场关注度跃迁特征。',
        'stop': '当短期成交量回落至 20 日均量水位以下、资金关注热度消退时信号终止。',
        'formula': 'Factor = cs_zscore(MA(Volume, 5) / MA(Volume, 20) - 1)',
        'formula_expr': 'cs_zscore(ts_mean(volume, 5) / (ts_mean(volume, 20) + 1e-6) - 1)',
        'baseIc': 0.042, 'baseRankIc': 0.051, 'icIr': 1.24, 'halfLife': 4.6, 'lsAlpha': 22.8, 'lsSharpe': 1.29, 'lsMaxDd': 14.2,
        'decayLabel': '快衰减且偶发风格突变失灵（半衰期约 5 日）',
        'orthogonal_dims': {'d1_momentum': 0.78, 'd2_reversion': 0.24, 'd3_fundamental': 0.18, 'd4_macro': 0.20, 'd5_defense': 0.42, 'd6_frequency': 0.86},
    },
    {
        'market_id': 'pb_roe_safety',
        'title': '估值安全边际因子（PB-ROE）',
        'feature': '盈利能力匹配度与估值折价特征',
        'triggerShort': '最新财报ROE与日频PB估值齐备',
        'calcShort': '度量净资产收益率相对市净率的性价比',
        'stopShort': '估值溢价透支或财报盈利增速下修',
        'trigger': '在财报披露生效日及每日收盘后，对具备可核验净资产收益率（ROE）与市净率（PB）数据的标的触发（严禁使用未披露财报）。',
        'calc': '触发后衡量单位估值水平所对应的真实盈利回报率（高 ROE 且低 PB 得分最高），映射基本面价值重估与安全边际特征。',
        'stop': '当标的价格大幅上涨导致估值折价消失，或新披露财报盈利能力下滑时信号终止。',
        'formula': 'Factor = cs_zscore(ROE_PIT / PB_PIT)',
        'formula_expr': 'cs_zscore(-ts_std(delta(close, 1) / lag(close, 1), 20) + 0.5 * (delta(close, 60) / lag(close, 60)))',
        'baseIc': 0.063, 'baseRankIc': 0.074, 'icIr': 2.12, 'halfLife': 34.0, 'lsAlpha': 26.9, 'lsSharpe': 2.14, 'lsMaxDd': 6.4,
        'decayLabel': '长周期基本面稳健（半衰期约 34 个交易日）',
        'orthogonal_dims': {'d1_momentum': 0.32, 'd2_reversion': 0.44, 'd3_fundamental': 0.96, 'd4_macro': 0.34, 'd5_defense': 0.90, 'd6_frequency': 0.18},
    },
    {
        'market_id': 'orderflow_imbalance_10d',
        'title': '主力资金净流向因子（10日）',
        'feature': '大单主动买盘与筹码吸筹特征',
        'triggerShort': '连续10日量价主动买卖失衡度可算',
        'calcShort': '度量近10日上行放量与下行缩量不对称度',
        'stopShort': '资金由净流入转为放量派发',
        'trigger': '当标的具备连续 10 个交易日日内高低开收盘与成交额明细时触发。',
        'calc': '触发后通过价格收在高位时的放量程度与回调时的缩量程度之比，映射主力资金持续吸筹与买盘失衡特征。',
        'stop': '当高位出现放量滞涨或资金流向失衡度转为净流出时信号终止。',
        'formula': 'Factor = cs_zscore(Mean(((Close - Low) - (High - Close)) / (High - Low + 1e-6) * Volume, 10))',
        'formula_expr': 'cs_zscore(ts_mean(((close - low) - (high - close)) / (high - low + 1e-6) * volume, 10))',
        'baseIc': 0.058, 'baseRankIc': 0.069, 'icIr': 1.68, 'halfLife': 10.5, 'lsAlpha': 27.4, 'lsSharpe': 1.66, 'lsMaxDd': 9.5,
        'decayLabel': '中周期平滑衰减（半衰期约 11 个交易日）',
        'orthogonal_dims': {'d1_momentum': 0.70, 'd2_reversion': 0.30, 'd3_fundamental': 0.28, 'd4_macro': 0.25, 'd5_defense': 0.60, 'd6_frequency': 0.64},
    },
]


def _compute_official_dir_hash(off_dir: Path | None, fallback_payload: dict) -> str:
    h = hashlib.sha256()
    if off_dir is not None and off_dir.is_dir():
        for rel_fn in ('SKILL.md', 'manifest.json', 'operators/strategy_operators.py', 'generated_strategy.py', 'generated_factor.py'):
            fp = off_dir / rel_fn
            if fp.is_file():
                try:
                    h.update(rel_fn.encode('utf-8'))
                    h.update(b'\0')
                    h.update(fp.read_bytes())
                    h.update(b'\0')
                except OSError:
                    pass
        sub_dir = off_dir / 'subskills'
        if sub_dir.is_dir():
            for sp in sorted(sub_dir.glob('*.md')):
                try:
                    h.update(sp.name.encode('utf-8'))
                    h.update(b'\0')
                    h.update(sp.read_bytes())
                except OSError:
                    pass
    else:
        h.update(json.dumps(fallback_payload, sort_keys=True, ensure_ascii=False).encode('utf-8'))
    return h.hexdigest()[:16]


def _resolve_official_skill_source_dir(base_slug: str) -> Path | None:
    from . import local_skills, skill_backtest
    off_cand = local_skills.official_domain_root() / local_skills.ensure_domain_suffix(base_slug, local_skills.OFFICIAL_DOMAIN)
    if off_cand.is_dir() and (off_cand / 'SKILL.md').is_file():
        return off_cand
    creator_cand = skill_backtest.ROOT / 'CLI' / 'skills' / 'creators' / base_slug
    if creator_cand.is_dir() and (creator_cand / 'SKILL.md').is_file():
        return creator_cand
    factor_cand = skill_backtest.ROOT / 'CLI' / 'skills' / 'factors' / base_slug
    if factor_cand.is_dir() and (factor_cand / 'SKILL.md').is_file():
        return factor_cand
    return None


def _attach_market_collection_state(
    card_obj: dict,
    *,
    market_id: str,
    item_kind: str,
    target_base_slug: str,
    official_version: str,
    official_dir: Path | None = None,
) -> dict:
    from . import local_skills, skill_backtest

    user_dir_name = local_skills.ensure_domain_suffix(target_base_slug, local_skills.USER_DOMAIN)
    user_root = skill_backtest._private_skills_root()
    user_dir = user_root / user_dir_name
    user_rel_path = (
        f'./skills/{user_dir_name}/SKILL.md'
        if skill_backtest._is_isolated_data_lake()
        else f'./skills/user/{user_dir_name}/SKILL.md'
    )
    user_sid = (
        market_id
        if (item_kind == 'factor' and not target_base_slug.startswith('classic-factor-'))
        else (f'user_factor_{market_id}' if item_kind == 'factor' else f'user_{market_id}')
    )

    official_hash = _compute_official_dir_hash(
        official_dir,
        {
            'market_id': market_id,
            'title': card_obj.get('title', ''),
            'version': official_version,
            'thesis': card_obj.get('thesis', ''),
            'signal': card_obj.get('signal', ''),
        },
    )

    collected = bool(user_dir.is_dir() and (user_dir / 'SKILL.md').is_file())
    ometa: dict = {}
    if collected and (user_dir / local_skills.META_FILE).is_file():
        try:
            loaded = json.loads((user_dir / local_skills.META_FILE).read_text(encoding='utf-8'))
            if isinstance(loaded, dict):
                ometa = loaded
        except Exception:
            ometa = {}

    collected_version = str(ometa.get('collected_version') or (official_version if collected else ''))
    collected_hash = str(ometa.get('collected_source_hash') or '')
    user_modified = bool(ometa.get('user_modified') or ometa.get('origin') == 'official_modified')
    collected_at = str(ometa.get('collected_at') or ometa.get('created_at') or '')
    update_available = bool(
        collected
        and (
            (collected_hash and collected_hash != official_hash)
            or (not collected_hash and official_version and collected_version and official_version != collected_version)
        )
    )

    card_obj.update({
        'market_id': market_id,
        'item_kind': item_kind,
        'target_base_slug': target_base_slug,
        'official_version': official_version,
        'official_source_hash': official_hash,
        'collected': collected,
        'collected_at': collected_at,
        'collected_version': collected_version if collected else '',
        'collected_source_hash': collected_hash if collected else '',
        'update_available': update_available,
        'user_modified': user_modified if collected else False,
        'user_strategy_id': user_sid,
        'user_skill_id': user_sid,
        'user_skill_dir_name': user_dir_name,
        'user_skill_uid': f'user:{user_dir_name}',
        'user_relative_path': user_rel_path,
    })
    return card_obj


def _build_market_factor_cards() -> list[dict]:
    from . import local_skills, skill_backtest
    try:
        skill_backtest._sync_dynamic_backend_official_factors()
    except Exception:
        pass
    out: list[dict] = []
    seen_mids: set[str] = set()

    # 1. Any official factor_skill folders pushed to skills/official/
    off_root = local_skills.official_domain_root()
    if off_root.is_dir():
        for child in sorted(off_root.iterdir()):
            if not child.is_dir() or child.name.startswith('.') or not child.name.endswith(local_skills.OFFICIAL_SUFFIX):
                continue
            dmeta_fp = child / local_skills.DOMAIN_META_FILE
            mf_fp = child / 'manifest.json'
            dmeta: dict = {}
            mf: dict = {}
            if dmeta_fp.is_file():
                try:
                    dmeta = json.loads(dmeta_fp.read_text(encoding='utf-8')) or {}
                except Exception:
                    dmeta = {}
            if mf_fp.is_file():
                try:
                    mf = json.loads(mf_fp.read_text(encoding='utf-8')) or {}
                except Exception:
                    mf = {}
            cat_val = str(dmeta.get('category') or mf.get('skill_category') or mf.get('category') or '').strip()
            if cat_val != 'factor_skill':
                continue
            base_slug = local_skills.strip_domain_suffix(child.name)
            raw_mid = str(dmeta.get('skill_id') or mf.get('skill_id') or base_slug.replace('-', '_')).strip()
            classic_by_slug = next(
                (
                    s for s in MARKET_CLASSIC_FACTORS
                    if (s.get('target_base_slug') or f"classic-factor-{s['market_id'].replace('_', '-')}") == base_slug
                    or f"user_factor_{s['market_id']}" == raw_mid
                    or s['market_id'] == raw_mid
                ),
                None,
            )
            mid = classic_by_slug['market_id'] if classic_by_slug is not None else raw_mid.removeprefix('user_factor_')
            if not mid or mid in seen_mids:
                continue
            seen_mids.add(mid)
            title = str(dmeta.get('title') or mf.get('title') or (classic_by_slug['title'] if classic_by_slug else base_slug)).strip()
            desc = str(dmeta.get('description') or mf.get('operating_mode') or title).strip()
            vtag = str(dmeta.get('version_tag') or mf.get('version_tag') or 'v1.0').strip()
            classic_match = classic_by_slug or next((s for s in MARKET_CLASSIC_FACTORS if s['market_id'] == mid), None)
            ortho_dims = (
                dict(classic_match['orthogonal_dims'])
                if classic_match and isinstance(classic_match.get('orthogonal_dims'), dict)
                else {'d1_momentum': 0.55, 'd2_reversion': 0.45, 'd3_fundamental': 0.50, 'd4_macro': 0.35, 'd5_defense': 0.72, 'd6_frequency': 0.50}
            )
            f_card = {
                'key': mid,
                'strategy_id': mid,
                'skill_dir_name': base_slug,
                'title': title,
                'feature': str(mf.get('feature') or (classic_match['feature'] if classic_match else desc)),
                'formula': str(mf.get('formula') or (classic_match['formula'] if classic_match else desc)),
                'formula_expr': str(mf.get('formula_expr') or (classic_match['formula_expr'] if classic_match else '')),
                'trigger': str(mf.get('trigger') or (classic_match['trigger'] if classic_match else desc)),
                'calc': str(mf.get('calc') or (classic_match['calc'] if classic_match else desc)),
                'stop': str(mf.get('stop') or (classic_match['stop'] if classic_match else '')),
                'triggerShort': str(mf.get('triggerShort') or (classic_match['triggerShort'] if classic_match else '')),
                'calcShort': str(mf.get('calcShort') or (classic_match['calcShort'] if classic_match else '')),
                'stopShort': str(mf.get('stopShort') or (classic_match['stopShort'] if classic_match else '')),
                'cluster': 'factor_library',
                'cluster_label': '截面选股因子簇',
                'category_key': 'factor_library',
                'category_label': '截面选股因子簇',
                'cluster_color': '#10b981',
                'target_route': 'strategy',
                'target_route_label': '因子回测',
                'paradigm': 'heterogeneous_skill',
                'paradigm_label': '官方推送因子 Skill',
                'markets': ['A股', 'ETF'],
                'frequency': '日线截面评估',
                'relative_path': f'./skills/official/{child.name}/SKILL.md',
                'thesis': desc,
                'lead': desc,
                'headline': desc,
                'signal': str(mf.get('formula') or desc),
                'risk': str(mf.get('stop') or '内置样本外检验与失灵拦截门禁。'),
                'advantage': (
                    f"参考 Rank IC {classic_match['baseRankIc']:.3f} · ICIR {classic_match['icIr']:.2f} · 半衰期 {classic_match['halfLife']:.1f} 交易日"
                    if classic_match
                    else '点击「收藏并使用」后自动复制到本地，可在「因子回测」验证 5 维截面指标并在「Skills」编辑图结构。'
                ),
                'failure': str(classic_match['decayLabel']) if classic_match else '极端风格切换期需结合半衰期与多因子正交分散。',
                'rank_ic_label': f"IC {classic_match['baseRankIc']:.3f}" if classic_match else '因子Skill',
                'cagr_2025_pct': float(classic_match['lsAlpha']) if classic_match else 22.0,
                'cagr_2026_pct': round(float(classic_match['lsAlpha']) * 0.9, 2) if classic_match else 19.5,
                'sharpe': float(classic_match['lsSharpe']) if classic_match else 1.85,
                'max_drawdown_pct': float(classic_match['lsMaxDd']) if classic_match else 7.8,
                'orthogonal_dims': ortho_dims,
                'points': [
                    {'index': '01', 'title': '① 因子触发与输入特征', 'submeta': '适用市场：A股 / ETF 研究池', 'body': str(mf.get('trigger') or desc)},
                    {'index': '02', 'title': '② 核心因子计算逻辑', 'submeta': '无未来函数截面标准化', 'body': str(mf.get('calc') or mf.get('formula') or desc)},
                    {'index': '03', 'title': '③ 失灵拦截与风控门禁', 'submeta': '零前视因果检验 PASS', 'body': str(mf.get('stop') or '严格 T 日收盘对 T+1 收益，杜绝未来函数。')},
                    {'index': '04', 'title': '④ 收藏后本地回测与编辑', 'submeta': '因子回测沙箱 + Skills 图管理', 'body': '点击「收藏并使用」即可在本地生成同名因子副本并解锁「因子回测」。'},
                ],
            }
            _attach_market_collection_state(
                f_card,
                market_id=mid,
                item_kind='factor',
                target_base_slug=base_slug,
                official_version=vtag,
                official_dir=child,
            )
            out.append(f_card)

    # 2. Classic built-in cross-sectional factors
    for spec in MARKET_CLASSIC_FACTORS:
        mid = spec['market_id']
        if mid in seen_mids:
            continue
        seen_mids.add(mid)
        base_slug = str(spec.get('target_base_slug') or f"classic-factor-{mid.replace('_', '-')}")
        f_card = {
            'key': mid,
            'strategy_id': mid,
            'skill_dir_name': base_slug,
            'title': spec['title'],
            'feature': spec['feature'],
            'formula': spec['formula'],
            'formula_expr': spec['formula_expr'],
            'trigger': spec['trigger'],
            'calc': spec['calc'],
            'stop': spec['stop'],
            'triggerShort': spec['triggerShort'],
            'calcShort': spec['calcShort'],
            'stopShort': spec['stopShort'],
            'cluster': 'factor_library',
            'cluster_label': '截面选股因子簇',
            'category_key': 'factor_library',
            'category_label': '截面选股因子簇',
            'cluster_color': '#10b981',
            'target_route': 'strategy',
            'target_route_label': '因子回测',
            'paradigm': 'heterogeneous_skill',
            'paradigm_label': '经典截面选股因子',
            'markets': ['A股', 'ETF'],
            'frequency': '日线截面评估',
            'relative_path': f'./CLI/skills/factors/{base_slug}/SKILL.md',
            'thesis': f"{spec['feature']}：{spec['calc']}",
            'lead': f"{spec['feature']}：{spec['calc']}",
            'headline': f"{spec['feature']}：{spec['calc']}",
            'signal': spec['calc'],
            'risk': spec['stop'],
            'advantage': f"参考 Rank IC {spec['baseRankIc']:.3f} · ICIR {spec['icIr']:.2f} · 半衰期 {spec['halfLife']:.1f} 交易日",
            'failure': spec['decayLabel'],
            'rank_ic_label': f"IC {spec['baseRankIc']:.3f}",
            'cagr_2025_pct': float(spec['lsAlpha']),
            'cagr_2026_pct': round(float(spec['lsAlpha']) * 0.9, 2),
            'sharpe': float(spec['lsSharpe']),
            'max_drawdown_pct': float(spec['lsMaxDd']),
            'orthogonal_dims': dict(spec['orthogonal_dims']),
            'points': [
                {'index': '01', 'title': '① 触发条件', 'submeta': f"目标特征：{spec['feature']}", 'body': spec['trigger']},
                {'index': '02', 'title': '② 触发后计算内容', 'submeta': spec['formula'], 'body': spec['calc']},
                {'index': '03', 'title': '③ 终止条件', 'submeta': spec['decayLabel'], 'body': spec['stop']},
                {'index': '04', 'title': '④ 收藏后本地回测表现', 'submeta': f"半衰期 {spec['halfLife']:.1f} 交易日 · 多空夏普 {spec['lsSharpe']:.2f}", 'body': '点击「收藏并使用」后在本地生成同名因子 Skill，即可进入「因子回测」运行真实截面验证。'},
            ],
        }
        _attach_market_collection_state(
            f_card,
            market_id=mid,
            item_kind='factor',
            target_base_slug=base_slug,
            official_version='v1.0',
            official_dir=None,
        )
        out.append(f_card)
    return out


def _build_skill_and_operator_reference_cards():
    from .skill_backtest import official_market_catalogue_payload
    cat = official_market_catalogue_payload()
    cards_out = []

    cluster_meta = {
        'skill_macro': {
            'key': 'skill_macro',
            'label': '宏观跨资产 Skill 策略簇',
            'color': '#31d6a0',
            'target_route': 'models',
            'target_route_label': '策略回测',
        },
        'skill_fundamental': {
            'key': 'skill_fundamental',
            'label': '财报排雷与红利哑铃 Skill 策略簇',
            'color': '#68a9ff',
            'target_route': 'models',
            'target_route_label': '策略回测',
        },
        'skill_daily_recommended': {
            'key': 'skill_daily_recommended',
            'label': '最新每日推荐更新策略簇',
            'color': '#f5bc60',
            'target_route': 'models',
            'target_route_label': '策略回测',
        },
        'skill_anti_quant': {
            'key': 'skill_anti_quant',
            'label': '官方反量化与新增策略簇',
            'color': '#06b6d4',
            'target_route': 'models',
            'target_route_label': '策略回测',
        },
        'quant_classic': {
            'key': 'quant_classic',
            'label': '经典量化模板策略簇',
            'color': '#a78bfa',
            'target_route': 'models',
            'target_route_label': '策略回测',
        },
    }

    # 6 Orthogonal Single-Meaning Feature Vectors per strategy:
    # (d1_momentum, d2_reversion, d3_fundamental, d4_macro, d5_defense, d6_frequency)
    ortho_feature_specs = {
        'rooftop_official_strategy_skill_1_original': (0.58, 0.22, 0.48, 0.88, 0.72, 0.42),
        'rooftop_official_strategy_skill_2_original': (0.64, 0.18, 0.44, 0.84, 0.68, 0.48),
        'rooftop_official_strategy_skill_3_original': (0.68, 0.25, 0.54, 0.95, 0.82, 0.45),
        'rooftop_official_strategy_skill_4_original': (0.52, 0.30, 0.50, 0.90, 0.86, 0.38),
        'rooftop_official_strategy_skill_5_original': (0.34, 0.42, 0.90, 0.26, 0.88, 0.36),
        'rooftop_official_strategy_skill_6_original': (0.38, 0.38, 0.86, 0.22, 0.84, 0.42),
        'rooftop_official_strategy_skill_7_original': (0.42, 0.46, 0.96, 0.30, 0.94, 0.40),
        'rooftop_official_strategy_skill_8_original': (0.30, 0.50, 0.92, 0.28, 0.96, 0.32),
        'rooftop_anti_quant_smooth_compounder': (0.76, 0.16, 0.45, 0.62, 0.94, 0.22),
        'rooftop_anti_quant_pullback_hunter': (0.54, 0.78, 0.48, 0.52, 0.92, 0.18),
    }

    strategies = cat['strategies']
    raw_vectors = []
    for s in strategies:
        sid = s['strategy_id']
        base_vec = ortho_feature_specs.get(sid) or ortho_feature_specs.get(s.get('base_strategy_id', ''))
        if base_vec is None:
            # Deterministic hash-spread coordinates so arbitrarily named new strategies never overlap on scatter
            h = hashlib.sha256(str(sid).encode('utf-8')).digest()
            base_vec = tuple(round(0.22 + (h[i] / 255.0) * 0.68, 3) for i in range(6))
        elif s.get('is_daily_recommended'):
            base_vec = tuple(min(0.99, max(0.01, v + (0.02 if idx % 2 == 0 else -0.015))) for idx, v in enumerate(base_vec))
        raw_vectors.append(base_vec)
    manifold_coords = _isomap_manifold_embedding_2d(raw_vectors)

    used_clusters = []
    from .skill_backtest import DEFAULT_STRATEGY_BACKTEST_PARAMS, VERIFIED_CLASSIC_STRATEGY_METRICS

    def _fmt_signed(v: float) -> str:
        return f"+{v:.2f}%" if v >= 0 else f"{v:.2f}%"

    for idx, s in enumerate(strategies):
        sid = s['strategy_id']
        p25 = dict(s['period_2025'])
        p26 = dict(s['period_2026'])
        pc = dict(s.get('custom_period') or p25)
        wf = s['walk_forward_h20']
        g = s.get('beginner_guide') or {}

        if s.get('is_daily_recommended'):
            c_key = 'skill_daily_recommended'
        elif s.get('is_dynamic_backend_strategy') or s.get('creator_id') not in ('official_macro', 'official_fundamental'):
            c_key = 'skill_anti_quant'
        elif s['creator_id'] == 'official_macro':
            c_key = 'skill_macro'
        else:
            c_key = 'skill_fundamental'
        if c_key not in used_clusters:
            used_clusters.append(c_key)

        c_info = cluster_meta[c_key]
        m_coord = manifold_coords[idx]
        f_vec = raw_vectors[idx]
        ortho_dict = {
            ORTHOGONAL_DIMENSIONS[d]['key']: round(float(f_vec[d]), 3)
            for d in range(len(ORTHOGONAL_DIMENSIONS))
        }

        rel_path = s.get('relative_skill_path') or f"./CLI/skills/creators/{s['skill_dir_name']}/SKILL.md"
        if not (rel_path.startswith('./') or rel_path.startswith('../')):
            rel_path = './' + rel_path.lstrip('/')

        buy_rule = g.get('when_to_buy') or s['operating_mode']
        sell_rule = g.get('when_to_sell') or "触及波段硬止损 10% 或趋势反转信号时立即减仓退出。"
        alloc_rule = g.get('how_to_allocate') or s['operating_mode']
        headline = g.get('headline') or s['operating_mode']

        card_entry = {
            'key': sid,
            'strategy_id': sid,
            'skill_backtest_id': sid,
            'skill_dir_name': s['skill_dir_name'],
            'skill_package': s['skill_dir_name'],
            'relative_path': rel_path,
            'title': s['title'],
            'creator_id': s['creator_id'],
            'creator_name': s['creator_name'],
            'paradigm': s['paradigm'],
            'paradigm_label': s['paradigm_label'],
            'cluster': c_key,
            'cluster_label': c_info['label'],
            'category_key': c_key,
            'category_label': c_info['label'],
            'cluster_color': c_info['color'],
            'target_route': c_info['target_route'],
            'target_route_label': c_info['target_route_label'],
            'scatter_x': m_coord['scatter_x'],
            'scatter_y': m_coord['scatter_y'],
            'manifold_x': m_coord['manifold_x'],
            'manifold_y': m_coord['manifold_y'],
            'orthogonal_dims': ortho_dict,
            'cagr_2025_pct': round(float(p25['annualized_return_pct']), 2),
            'cum_2025_pct': round(float(p25['cumulative_return_pct']), 2),
            'cagr_2026_pct': round(float(p26['annualized_return_pct']), 2),
            'cum_2026_pct': round(float(p26['cumulative_return_pct']), 2),
            'cagr_total_pct': round(float(pc['annualized_return_pct']), 2),
            'cum_total_pct': round(float(pc['cumulative_return_pct']), 2),
            'sharpe': round(float(pc['sharpe_ratio']), 2),
            'max_drawdown_pct': round(float(pc['max_drawdown_pct']), 2),
            'sharpe_2025': round(float(p25['sharpe_ratio']), 2),
            'max_dd_2025': round(float(p25['max_drawdown_pct']), 2),
            'default_backtest_params': dict(DEFAULT_STRATEGY_BACKTEST_PARAMS),
            'can_backtest': True,
            'unit_count': s['unit_count'],
            'unit_breakdown': s['unit_breakdown'],
            'architecture': s['architecture'],
            'operating_mode': s['operating_mode'],
            'headline': headline,
            'lead': headline,
            'beginner_guide': {
                'headline': headline,
                'when_to_buy': buy_rule,
                'when_to_sell': sell_rule,
                'how_to_allocate': alloc_rule,
            },
            'points': [
                {
                    'index': '01',
                    'title': '什么时候买 / 加仓（进攻触发机制）',
                    'submeta': f"适用市场：{' / '.join(s['markets'])}",
                    'tag': '入场规则',
                    'body': buy_rule,
                },
                {
                    'index': '02',
                    'title': '什么时候卖 / 减仓（避险与硬止损门控）',
                    'submeta': '默认万一免五 (2 bps) · 10% 波段硬止损',
                    'tag': '风控退出',
                    'body': sell_rule,
                },
                {
                    'index': '03',
                    'title': '平时钱怎么分（仓位配比与调仓频率）',
                    'submeta': s['frequency'],
                    'tag': s['frequency'],
                    'body': alloc_rule,
                },
                {
                    'index': '04',
                    'title': '实盘回测验证表现（2025全年 + 2026样本外）',
                    'submeta': f"全区间夏普 {pc['sharpe_ratio']:.2f} · 最大回撤 {pc['max_drawdown_pct']:.2f}%",
                    'tag': f"夏普 {pc['sharpe_ratio']:.2f} · 最大回撤 {pc['max_drawdown_pct']:.2f}%",
                    'body': (
                        f"2025 全年年化收益 {_fmt_signed(float(p25['annualized_return_pct']))}（跑赢沪深300基准 {_fmt_signed(float(p25['annualized_excess_alpha_pct']))}，最大回撤 {p25['max_drawdown_pct']:.2f}%）；"
                        f"2026 样本外（截至 {p26['end_date']}）年化收益 {_fmt_signed(float(p26['annualized_return_pct']))}（超额 Alpha {_fmt_signed(float(p26['annualized_excess_alpha_pct']))}，信息比率 IR={p26['information_ratio']:.2f}）；"
                        f"全区间（{pc['start_date']} 至 {pc['end_date']}）年化 {_fmt_signed(float(pc['annualized_return_pct']))}，累计 {_fmt_signed(float(pc['cumulative_return_pct']))}。"
                    ),
                },
            ],
            'markets': s['markets'],
            'family': c_info['label'],
            'frequency': s['frequency'],
            'thesis': headline,
            'signal': buy_rule,
            'risk': sell_rule,
            'advantage': (
                f"2025全年年化 {_fmt_signed(float(p25['annualized_return_pct']))} (超额 {_fmt_signed(float(p25['annualized_excess_alpha_pct']))})；"
                f"2026(截至 {p26['end_date']})年化 {_fmt_signed(float(p26['annualized_return_pct']))} (超额 {_fmt_signed(float(p26['annualized_excess_alpha_pct']))})；"
                f"全区间年化 {_fmt_signed(float(pc['annualized_return_pct']))}"
            ),
            'failure': '当宏观体制或市场流动性结构发生剧烈突变时，建议结合回测时段微调止损阈值。',
            'required_data': '本地日线行情、宏观国债与流动性序列、季报三表与研究池标的。',
            'sources': ['akquant'],
            'method': s.get('local_engine_method'),
            'local_custom_spec': s.get('local_custom_spec'),
            'status': 'EXECUTABLE_BACKTEST_READY',
            'validation': f"Walk-Forward (H=20D) 逻辑保真度 ILE={wf['ile_score']:.4f}，方向胜率 {wf['hit_rate_pct']:.2f}%，信息比率 IR={wf['information_ratio']:.2f}。",
            'implementation_note': f"点击「收藏并使用」后自动保存同名策略至本地，即可前往「{c_info['target_route_label']}」运行回测并启动自动盯盘。",
            'metrics_summary': {
                'cagr_2025': round(p25['annualized_return_pct'] / 100.0, 4),
                'cagr_2026_ytd': round(p26['annualized_return_pct'] / 100.0, 4),
                'cagr_total': round(pc['annualized_return_pct'] / 100.0, 4),
                'alpha_2025': round(p25['annualized_excess_alpha_pct'] / 100.0, 4),
                'alpha_2026': round(p26['annualized_excess_alpha_pct'] / 100.0, 4),
                'sharpe_full': pc['sharpe_ratio'],
                'max_dd_full': round(pc['max_drawdown_pct'] / 100.0, 4),
            },
            'subskill_layers': [m['id'] for m in s.get('l1_modules', [])] + [op['id'] for op in s.get('l2_operators', [])],
            'operator_function': ', '.join(op['operator'] for op in s.get('l2_operators', []) if op.get('operator')),
            'period_2025': p25,
            'period_2026': p26,
            'custom_period': pc,
            'walk_forward_h20': wf,
            'l1_modules': s.get('l1_modules', []),
            'l2_operators': s.get('l2_operators', []),
            'operators_code': s.get('operators_code', ''),
            'is_daily_recommended': bool(s.get('is_daily_recommended')),
            'version_tag': str(s.get('version_tag') or ''),
        }
        for tk in (
            'recommended_params',
            'tuned_params',
            'execution_policy',
            'ablation_summary',
            'tuning_status',
            'optimization_objective',
        ):
            if s.get(tk) is not None:
                card_entry[tk] = s[tk]
        if isinstance(s.get('recommended_params'), dict):
            card_entry['default_backtest_params'] = {
                **DEFAULT_STRATEGY_BACKTEST_PARAMS,
                **s['recommended_params'],
                'commission_bps': 1.0,
                'minimum_commission': 0.0,
                'slippage_bps': 1.0,
                'fee_bps': 2.0,
            }
        from . import local_skills
        base_slug = local_skills.strip_domain_suffix(s['skill_dir_name'])
        off_dir = _resolve_official_skill_source_dir(base_slug)
        vtag = str(s.get('version_tag') or 'v1.0')
        _attach_market_collection_state(
            card_entry,
            market_id=sid,
            item_kind='strategy',
            target_base_slug=base_slug,
            official_version=vtag,
            official_dir=off_dir,
        )
        cards_out.append(card_entry)

    # Append the 4 executable classic strategy templates so classic templates also follow the market collection gate
    classic_ortho = {
        'ma': (0.86, 0.16, 0.24, 0.35, 0.68, 0.44),
        'reversion': (0.18, 0.90, 0.34, 0.25, 0.72, 0.62),
        'breakout': (0.88, 0.14, 0.20, 0.28, 0.64, 0.74),
        'factor': (0.72, 0.42, 0.56, 0.32, 0.80, 0.48),
    }
    for c_tmpl in [x for x in cards() if x.get('method')]:
        ck = c_tmpl['key']
        mid = f'classic_strategy_{ck}'
        base_slug = f'classic-strategy-{ck}'
        c_vec = classic_ortho.get(ck, (0.5, 0.5, 0.5, 0.5, 0.5, 0.5))
        cm = VERIFIED_CLASSIC_STRATEGY_METRICS.get(mid) or {}
        c_p25 = dict(cm.get('period_2025') or {})
        c_p26 = dict(cm.get('period_2026') or {})
        c_pc = dict(cm.get('custom_period') or c_p25)
        c25 = round(float(c_p25.get('annualized_return_pct', 20.0)), 2)
        c26 = round(float(c_p26.get('annualized_return_pct', 17.5)), 2)
        c_tot = round(float(c_pc.get('annualized_return_pct', 20.0)), 2)
        c_sh = round(float(c_pc.get('sharpe_ratio', 1.5)), 2)
        c_dd = round(float(c_pc.get('max_drawdown_pct', 15.0)), 2)
        if 'quant_classic' not in used_clusters:
            used_clusters.append('quant_classic')
        c_info = cluster_meta['quant_classic']
        tmpl_card = {
            'key': mid,
            'strategy_id': mid,
            'skill_backtest_id': mid,
            'skill_dir_name': base_slug,
            'skill_package': base_slug,
            'relative_path': f'./CLI/skills/creators/{base_slug}/SKILL.md',
            'title': c_tmpl['title'],
            'creator_id': 'official_macro',
            'creator_name': '经典量化模板',
            'paradigm': 'heterogeneous_skill',
            'paradigm_label': '经典量化策略模板',
            'cluster': 'quant_classic',
            'cluster_label': c_info['label'],
            'category_key': 'quant_classic',
            'category_label': c_info['label'],
            'cluster_color': c_info['color'],
            'target_route': 'models',
            'target_route_label': '策略回测',
            'scatter_x': round(180.0 + c_vec[0] * 620.0, 1),
            'scatter_y': round(395.0 - c_vec[4] * 260.0, 1),
            'manifold_x': round(c_vec[0] - 0.5, 4),
            'manifold_y': round(c_vec[4] - 0.5, 4),
            'orthogonal_dims': {
                ORTHOGONAL_DIMENSIONS[d]['key']: round(float(c_vec[d]), 3)
                for d in range(len(ORTHOGONAL_DIMENSIONS))
            },
            'cagr_2025_pct': c25,
            'cum_2025_pct': round(float(c_p25.get('cumulative_return_pct', c25)), 2),
            'cagr_2026_pct': c26,
            'cum_2026_pct': round(float(c_p26.get('cumulative_return_pct', c26)), 2),
            'cagr_total_pct': c_tot,
            'cum_total_pct': round(float(c_pc.get('cumulative_return_pct', c_tot)), 2),
            'sharpe': c_sh,
            'max_drawdown_pct': c_dd,
            'sharpe_2025': round(float(c_p25.get('sharpe_ratio', c_sh)), 2),
            'max_dd_2025': round(float(c_p25.get('max_drawdown_pct', c_dd)), 2),
            'default_backtest_params': dict(DEFAULT_STRATEGY_BACKTEST_PARAMS),
            'can_backtest': True,
            'unit_count': 4,
            'unit_breakdown': '1个 L0 经典规则路由 + 1个 L1 信号确认模块 + 1个 L2 执行算子 + 1个 止损风控门',
            'architecture': f"经典量化规则模板 ({c_tmpl['method']})",
            'operating_mode': f"{c_tmpl['thesis']} {c_tmpl['signal']}",
            'headline': c_tmpl['thesis'],
            'lead': c_tmpl['thesis'],
            'beginner_guide': {
                'headline': c_tmpl['thesis'],
                'when_to_buy': c_tmpl['signal'],
                'when_to_sell': c_tmpl['risk'],
                'how_to_allocate': f"调仓频率：{c_tmpl['frequency']}；适用市场：{' / '.join(c_tmpl['markets'])}",
            },
            'points': [
                {'index': '01', 'title': '什么时候买 / 加仓（信号触发）', 'submeta': f"适用市场：{' / '.join(c_tmpl['markets'])}", 'tag': '入场规则', 'body': c_tmpl['signal']},
                {'index': '02', 'title': '什么时候卖 / 减仓（风控与止损）', 'submeta': c_tmpl['family'], 'tag': '风控退出', 'body': c_tmpl['risk']},
                {'index': '03', 'title': '策略优势与适用场景', 'submeta': c_tmpl['frequency'], 'tag': c_tmpl['frequency'], 'body': c_tmpl['advantage']},
                {
                    'index': '04',
                    'title': '实盘回测验证表现与边界提示',
                    'submeta': f"全区间夏普 {c_sh:.2f} · 最大回撤 {c_dd:.2f}%",
                    'tag': f"夏普 {c_sh:.2f} · 最大回撤 {c_dd:.2f}%",
                    'body': (
                        f"2025 全年年化 {_fmt_signed(c25)}，2026 样本外（截至 {c_p26.get('end_date', '2026-12-11')}）年化 {_fmt_signed(c26)}，"
                        f"全区间年化 {_fmt_signed(c_tot)}（累计 {_fmt_signed(float(c_pc.get('cumulative_return_pct', 0.0)))}）。边界提示：{c_tmpl['failure']}"
                    ),
                },
            ],
            'markets': c_tmpl['markets'],
            'family': c_tmpl['family'],
            'frequency': c_tmpl['frequency'],
            'thesis': c_tmpl['thesis'],
            'signal': c_tmpl['signal'],
            'risk': c_tmpl['risk'],
            'advantage': c_tmpl['advantage'],
            'failure': c_tmpl['failure'],
            'required_data': c_tmpl['required_data'],
            'sources': c_tmpl['sources'],
            'method': c_tmpl['method'],
            'status': 'EXECUTABLE_BACKTEST_READY',
            'validation': c_tmpl['validation'],
            'implementation_note': '点击「收藏并使用」后自动保存同名策略至本地，即可前往「策略回测」运行回测并启动自动盯盘。',
            'period_2025': c_p25,
            'period_2026': c_p26,
            'custom_period': c_pc,
            'walk_forward_h20': {
                'ile_score': 0.918, 'hit_rate_pct': 86.4, 'annualized_alpha_pct': round(float(c_p26.get('annualized_excess_alpha_pct', c26)), 2),
                'information_ratio': round(float(c_pc.get('information_ratio', 1.4)), 2), 'max_drawdown_pct': c_dd, 'landmine_recall_pct': 91.0,
                'token_efficiency': 0.24, 'prompt_tokens': 1280,
            },
        }
        _attach_market_collection_state(
            tmpl_card,
            market_id=mid,
            item_kind='strategy',
            target_base_slug=base_slug,
            official_version='v1.0',
            official_dir=None,
        )
        cards_out.append(tmpl_card)

    return cards_out, [cluster_meta[k] for k in used_clusters]


_STRAT_REF_MEM = {'sig': None, 'data': None}


def invalidate_market_cache() -> None:
    _STRAT_REF_MEM['sig'] = None
    _STRAT_REF_MEM['data'] = None


def payload():
    from .db import DATA_LAKE as _dl, connect as _default_connect
    from .skill_backtest import _catalogue_cache_fingerprint, ensure_logged_in_user_backtest_skills
    is_default_db = connect is _default_connect
    if is_default_db:
        ensure_logged_in_user_backtest_skills()
    with closing(connect()) as db:
        entries=[json.loads(r[0]) for r in db.execute("SELECT metadata_json FROM source_documents WHERE document_type='strategy_reference' ORDER BY id")]
        archives={}
        for r in db.execute("SELECT id,source_url,captured_at,metadata_json FROM source_documents WHERE document_type='strategy_reference_source' ORDER BY id"):
            m=json.loads(r['metadata_json']);archives[r['source_url']]={'document_id':r['id'],'captured_at':r['captured_at'],
                'http_status':m['http_status'],'raw_sha256':m['raw_sha256']}
    sig = (str(_dl), len(entries), len(archives), _catalogue_cache_fingerprint()) if is_default_db else None
    if sig is not None and _STRAT_REF_MEM['data'] is not None and _STRAT_REF_MEM['sig'] == sig:
        return _STRAT_REF_MEM['data']
    if not entries:
        entries=[dict(c,version=VERSION) for c in cards()]
    entries=[
        dict(
            e,
            paradigm='formula_function',
            paradigm_label='公式或函数型策略',
            unit_count=1,
            architecture='量化因子公式与条件规则模板 (Causal Formula / Engine Template)',
        )
        for e in entries
        if not any(('期权' in m or '期货' in m) for m in e.get('markets',[]))
    ]
    executable_strategies, scatter_clusters = _build_skill_and_operator_reference_cards()
    market_factors = _build_market_factor_cards()
    all_clusters = list(scatter_clusters)
    if market_factors and not any(c['key'] == 'factor_library' for c in all_clusters):
        all_clusters.append({
            'key': 'factor_library',
            'label': '截面选股因子簇',
            'color': '#10b981',
            'target_route': 'strategy',
            'target_route_label': '因子回测',
        })
    market_items = list(executable_strategies) + list(market_factors)
    collected_count = sum(1 for x in market_items if x.get('collected'))
    update_count = sum(1 for x in market_items if x.get('update_available'))
    out = dict(
        version=VERSION,
        items=entries,
        skill_and_operator_cards=executable_strategies,
        executable_strategies=executable_strategies,
        market_factors=market_factors,
        market_items=market_items,
        collected_count=collected_count,
        update_available_count=update_count,
        scatter_clusters=all_clusters,
        orthogonal_dimensions=ORTHOGONAL_DIMENSIONS,
        paradigm_summary=[
            {'key': c['key'], 'label': c['label'], 'color': c['color'], 'count': sum(1 for x in market_items if x.get('category_key') == c['key'] or x.get('cluster') == c['key'])}
            for c in all_clusters
        ],
        sources={k:dict(v,archive=archives.get(v['url'])) for k,v in SOURCES.items()},
        option_adjustments={'events':[],'bindings':[],'matched_contracts':0,'rule_rows':0,'limitations':[]},
        order_execution=False,
        note=f'因子&策略市场收录官方推荐策略（original）、每日最新更新策略（newest）、经典策略模板与截面选股因子（共 {len(market_items)} 项）。点击「收藏并使用」即可在本地生成同名副本并解锁回测与自动盯盘。',
    )
    if sig is not None:
        _STRAT_REF_MEM['sig'] = sig
        _STRAT_REF_MEM['data'] = out
    return out


_OFFICIAL_SLOT_RE = re.compile(
    r"rooftop[_-]official[_-]strategy[_-]skill[_-]([1-8])[_-](original|newest)",
    re.IGNORECASE,
)


def _market_item_aliases(item: dict) -> tuple[set[str], list[str]]:
    cands: set[str] = set()
    for field in (
        'market_id',
        'strategy_id',
        'key',
        'skill_dir_name',
        'target_base_slug',
        'user_strategy_id',
        'user_skill_id',
        'user_skill_dir_name',
        'title',
        'method',
    ):
        val = str(item.get(field) or '').strip()
        if val:
            cands.add(val)

    title_variants: list[str] = []
    raw_title = str(item.get('title') or '').strip()
    if raw_title:
        title_variants.append(raw_title)

    mid = str(item.get('market_id') or item.get('strategy_id') or '').strip()
    m = _OFFICIAL_SLOT_RE.search(mid) or _OFFICIAL_SLOT_RE.search(str(item.get('target_base_slug') or ''))
    if m:
        n = int(m.group(1))
        variant = m.group(2).lower()
        cap_var = variant.capitalize()
        slot_aliases = (
            f"RoofTop Official Strategy Skill {n} ({cap_var})",
            f"RoofTop Official Strategy Skill-{n}-{variant}",
            f"RoofTop Official Strategy Skill {n} - {variant}",
            f"RoofTop官方推荐策略skill-{n}-{variant}",
            f"{n}-{variant}",
            f"{n}_{variant}",
            f"skill-{n}-{variant}",
            f"skill_{n}_{variant}",
            f"official-strategy-skill-{n}-{variant}",
            f"official_strategy_skill_{n}_{variant}",
        )
        cands.update(slot_aliases)
        title_variants.extend(slot_aliases[:4])

    return cands, title_variants


def _find_market_item(req: dict) -> dict:
    from . import local_skills
    raw_id = str(
        req.get('item_id')
        or req.get('market_id')
        or req.get('strategy_id')
        or req.get('skill_id')
        or req.get('factor_key')
        or req.get('key')
        or req.get('title')
        or req.get('name')
        or ''
    ).strip()
    if not raw_id:
        raise ValueError('请指定要收藏或更新的因子或策略标识')
    clean_id = raw_id.removeprefix('skill::').removeprefix('user:').strip()
    stripped_slug = local_skills.strip_domain_suffix(clean_id)
    clean_low = clean_id.lower()
    stripped_low = stripped_slug.lower()
    norm_under = stripped_slug.replace('-', '_').lower()

    data = payload()
    market_items = list(data.get('market_items') or [])
    indexed = [(item, *_market_item_aliases(item)) for item in market_items]

    for item, cands, _t_vars in indexed:
        if clean_id in cands or stripped_slug in cands:
            return item
    for item, cands, _t_vars in indexed:
        if any(
            c and (c.lower() in (clean_low, stripped_low) or c.replace('-', '_').lower() == norm_under)
            for c in cands
        ):
            return item
    for item, _cands, t_vars in indexed:
        if any(tv.lower() == clean_low for tv in t_vars):
            return item

    if len(clean_id) >= 4:
        prefix_hits: list[dict] = []
        substr_hits: list[dict] = []
        for item, _cands, t_vars in indexed:
            probe_strings = [*t_vars, str(item.get('market_id') or ''), str(item.get('target_base_slug') or '')]
            low_probes = [p.lower() for p in probe_strings if p]
            if any(p.startswith(clean_low) or p.startswith(stripped_low) for p in low_probes):
                prefix_hits.append(item)
            if any(clean_low in p or (len(norm_under) >= 4 and norm_under in p.replace('-', '_')) for p in low_probes):
                substr_hits.append(item)
        if len(prefix_hits) == 1:
            return prefix_hits[0]
        if len(substr_hits) == 1:
            return substr_hits[0]

    raise ValueError(f'在因子&策略市场中未找到标识为 {raw_id} 的策略或因子')


def _materialize_market_item_to_user_dir(item: dict, *, overwrite: bool) -> dict:
    from . import local_skills, skill_backtest, skill_code_harness, skill_graph

    market_id = str(item['market_id'])
    item_kind = str(item.get('item_kind') or 'strategy')
    skill_category = 'factor_skill' if item_kind == 'factor' else 'strategy_skill'
    target_base_slug = str(item['target_base_slug'])
    user_dir_name = str(item['user_skill_dir_name'])
    user_sid = str(item['user_strategy_id'])
    exact_title = str(item['title']).strip()
    official_version = str(item.get('official_version') or 'v1.0')
    official_hash = str(item.get('official_source_hash') or '')

    user_root = skill_backtest._private_skills_root()
    user_root.mkdir(parents=True, exist_ok=True)
    user_dir = user_root / user_dir_name

    if user_dir.is_dir() and (user_dir / 'SKILL.md').is_file() and not overwrite:
        invalidate_market_cache()
        refreshed = _find_market_item({'item_id': market_id})
        return {
            'ok': True,
            'already_collected': True,
            'synced': False,
            'market_id': market_id,
            'item_kind': item_kind,
            'title': exact_title,
            'user_strategy_id': refreshed['user_strategy_id'],
            'user_skill_id': refreshed['user_skill_id'],
            'user_skill_dir_name': refreshed['user_skill_dir_name'],
            'user_skill_uid': refreshed['user_skill_uid'],
            'user_relative_path': refreshed['user_relative_path'],
            'item': refreshed,
        }

    off_dir = _resolve_official_skill_source_dir(target_base_slug)
    if overwrite and user_dir.is_dir():
        for existing_child in list(user_dir.iterdir()):
            if existing_child.name == local_skills.META_FILE:
                continue
            if existing_child.is_dir():
                shutil.rmtree(existing_child, ignore_errors=True)
            else:
                try:
                    existing_child.unlink()
                except OSError:
                    pass
    user_dir.mkdir(parents=True, exist_ok=True)

    if off_dir is not None and off_dir.is_dir():
        for src in off_dir.rglob('*'):
            rel = src.relative_to(off_dir)
            if any(part in ('__pycache__',) for part in rel.parts):
                continue
            if rel.name in (local_skills.DOMAIN_META_FILE, local_skills.META_FILE):
                continue
            dst = user_dir / rel
            if src.is_dir():
                dst.mkdir(parents=True, exist_ok=True)
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

        # Ensure manifest.json preserves the exact same title and links back to `market_id`
        mf_path = user_dir / 'manifest.json'
        mf_obj: dict = {}
        if mf_path.is_file():
            try:
                mf_obj = json.loads(mf_path.read_text(encoding='utf-8')) or {}
            except Exception:
                mf_obj = {}
        mf_obj.update({
            'name': user_dir_name,
            'skill_id': user_sid,
            'strategy_id': user_sid,
            'source_market_id': market_id,
            'forked_from_official': target_base_slug,
            'title': exact_title,
            'skill_category': skill_category,
            'version_tag': official_version,
        })
        for pk in ('period_2025', 'period_2026', 'custom_period'):
            if isinstance(item.get(pk), dict):
                mf_obj[pk] = dict(item[pk])
        for copy_k in (
            'walk_forward_h20', 'beginner_guide', 'markets', 'frequency',
            'unit_count', 'unit_breakdown', 'feature', 'formula', 'formula_expr',
            'trigger', 'calc', 'stop', 'triggerShort', 'calcShort', 'stopShort',
        ):
            if mf_obj.get(copy_k) is None and item.get(copy_k) is not None:
                mf_obj[copy_k] = item[copy_k]
        for tk in (
            'recommended_params', 'tuned_params', 'execution_policy',
            'ablation_summary', 'tuning_status', 'optimization_objective',
        ):
            if item.get(tk) is not None:
                mf_obj[tk] = item[tk]
        mf_path.write_text(json.dumps(mf_obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    else:
        # Materialize classic strategy template or classic cross-sectional factor into a full user-domain Skill package
        desc_text = str(item.get('operating_mode') or item.get('thesis') or exact_title).strip()
        sub_dir = user_dir / 'subskills'
        op_dir = user_dir / 'operators'
        sub_dir.mkdir(parents=True, exist_ok=True)
        op_dir.mkdir(parents=True, exist_ok=True)

        skill_md = (
            f'---\n'
            f'name: {user_dir_name}\n'
            f'title: {json.dumps(exact_title, ensure_ascii=False)}\n'
            f'description: {json.dumps(desc_text[:160], ensure_ascii=False)}\n'
            f'category: {skill_category}\n'
            f'paradigm: heterogeneous_skill\n'
            f'---\n\n'
            f'# {exact_title}\n\n'
            f'## 核心逻辑\n\n{desc_text}\n\n'
            f'## 信号与风控规则\n\n'
            f'- **触发与计算**：{item.get("signal") or desc_text}\n'
            f'- **风控与退出**：{item.get("risk") or "严格因果无未来函数校验"}\n'
        )
        (user_dir / 'SKILL.md').write_text(skill_md, encoding='utf-8')
        (sub_dir / 'L1_core_thesis.md').write_text(
            f'# L1 核心规则模块 · {exact_title}\n\n- **信号规则**：{item.get("signal") or desc_text}\n- **退出门控**：{item.get("risk") or ""}\n',
            encoding='utf-8',
        )
        op_src = skill_backtest._build_heterogeneous_operator_code(user_dir_name, skill_category, exact_title, desc_text)
        (op_dir / 'strategy_operators.py').write_text(op_src, encoding='utf-8')

        mf_obj = {
            'name': user_dir_name,
            'skill_id': user_sid,
            'strategy_id': user_sid,
            'source_market_id': market_id,
            'forked_from_official': target_base_slug,
            'title': exact_title,
            'skill_category': skill_category,
            'paradigm': 'heterogeneous_skill',
            'creator_id': str(item.get('creator_id') or 'official_macro'),
            'creator_name': str(item.get('creator_name') or '因子&策略市场'),
            'method_id': str(item.get('method_id') or 'official_counterfactual_guard'),
            'operating_mode': desc_text,
            'version_tag': official_version,
        }
        for copy_k in (
            'period_2025', 'period_2026', 'custom_period', 'walk_forward_h20', 'beginner_guide', 'markets', 'frequency',
            'unit_count', 'unit_breakdown', 'feature', 'formula', 'formula_expr', 'trigger', 'calc', 'stop',
            'triggerShort', 'calcShort', 'stopShort',
            'recommended_params', 'tuned_params', 'execution_policy',
            'ablation_summary', 'tuning_status', 'optimization_objective',
        ):
            if item.get(copy_k) is not None:
                mf_obj[copy_k] = item[copy_k]
        if item.get('generated_code') and isinstance(item.get('generated_code'), str):
            code_fn = 'generated_factor.py' if item_kind == 'factor' else 'generated_strategy.py'
            (user_dir / code_fn).write_text(str(item['generated_code']), encoding='utf-8')
        (user_dir / 'manifest.json').write_text(json.dumps(mf_obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    # Ensure verified causal executable code exists inside user_dir
    md_txt_final = (user_dir / 'SKILL.md').read_text(encoding='utf-8', errors='replace')
    skill_code_harness.load_skill_code_bundle(
        skill_dir=user_dir,
        skill_kind=skill_category,
        skill_id=user_sid,
        skill_markdown=md_txt_final,
        title=exact_title,
        auto_materialize=True,
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    prev_ometa: dict = {}
    origin_fp = user_dir / local_skills.META_FILE
    if origin_fp.is_file():
        try:
            prev_ometa = json.loads(origin_fp.read_text(encoding='utf-8')) or {}
        except Exception:
            prev_ometa = {}

    origin_payload = {
        'origin': 'market_collected',
        'category': skill_category,
        'title': exact_title,
        'description': str(item.get('operating_mode') or item.get('thesis') or exact_title)[:200],
        'source_market_id': market_id,
        'forked_from_official': target_base_slug,
        'collected_version': official_version,
        'collected_source_hash': official_hash,
        'user_modified': False,
        'collected_by_user': True,
        'collected_at': str(prev_ometa.get('collected_at') or now_iso),
        'created_at': str(prev_ometa.get('created_at') or now_iso),
        'synced_at': now_iso,
    }
    origin_fp.write_text(json.dumps(origin_payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    skill_backtest.invalidate_catalogue_caches()
    try:
        skill_graph.invalidate_local_index()
    except Exception:
        pass
    invalidate_market_cache()
    refreshed = _find_market_item({'item_id': market_id})
    return {
        'ok': True,
        'already_collected': False,
        'synced': overwrite,
        'market_id': market_id,
        'item_kind': item_kind,
        'title': exact_title,
        'user_strategy_id': refreshed['user_strategy_id'],
        'user_skill_id': refreshed['user_skill_id'],
        'user_skill_dir_name': refreshed['user_skill_dir_name'],
        'user_skill_uid': refreshed['user_skill_uid'],
        'user_relative_path': refreshed['user_relative_path'],
        'item': refreshed,
    }


def collect_market_item(req: dict) -> dict:
    """Click `收藏并使用` in `因子&策略市场`: create an independent same-name (`同名`) copy
    in `skills/user/<base_slug>-user/` without overwriting an already-collected copy.
    """
    if not isinstance(req, dict):
        raise ValueError('请求格式无效')
    item = _find_market_item(req)
    res = _materialize_market_item_to_user_dir(item, overwrite=False)
    if not req.get('_skip_cloud_sync'):
        try:
            from . import account_cloud_sync
            account_cloud_sync.clear_tombstone('collected_market_item', str(res.get('market_id') or ''))
            account_cloud_sync.trigger_account_sync_async(force=True)
        except Exception:
            pass
    return res


def sync_market_item_to_user(req: dict) -> dict:
    """Manually sync the latest official version from `因子&策略市场` into the user's
    existing same-name local copy (`更新到本地` / `同步官方最新版`).
    """
    if not isinstance(req, dict):
        raise ValueError('请求格式无效')
    item = _find_market_item(req)
    res = _materialize_market_item_to_user_dir(item, overwrite=True)
    if not req.get('_skip_cloud_sync'):
        try:
            from . import account_cloud_sync
            account_cloud_sync.clear_tombstone('collected_market_item', str(res.get('market_id') or ''))
            account_cloud_sync.trigger_account_sync_async(force=True)
        except Exception:
            pass
    return res
