"""Concrete knowledge entities with text evidence for article relationship lines."""
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
from datetime import datetime, timedelta, timezone
import re

VERSION = 'article-entities-investment-links-6'

# Ambiguous labels (央行、总统、国家队、苹果、美国) are not aliases on their own.
CATALOG = (
    ('person', '唐纳德·特朗普', ('特朗普','川普','Donald Trump','Donald J. Trump')),
    ('person', '杰罗姆·鲍威尔', ('杰罗姆·鲍威尔','鲍威尔','Jerome Powell')),
    ('person', '凯文·沃什', ('凯文·沃什','沃什','Kevin Warsh')),
    ('person', '斯科特·贝森特', ('斯科特·贝森特','贝森特','Scott Bessent')),
    ('person', '珍妮特·耶伦', ('珍妮特·耶伦','耶伦','Janet Yellen')),
    ('person', '乔·拜登', ('乔·拜登','拜登','Joe Biden')),
    ('person', '伊隆·马斯克', ('埃隆·马斯克','伊隆·马斯克','马斯克','Elon Musk')),
    ('person', '黄仁勋', ('黄仁勋','Jensen Huang')),
    ('person', '萨姆·奥尔特曼', ('萨姆·奥尔特曼','山姆·奥特曼','奥尔特曼','Sam Altman')),
    ('person', '达里奥·阿莫代伊', ('达里奥·阿莫代伊','Dario Amodei')),
    ('person', '沃伦·巴菲特', ('沃伦·巴菲特','巴菲特','Warren Buffett')),
    ('person', '瑞·达利欧', ('瑞·达利欧','瑞·达里奥','达利欧','达里奥','Ray Dalio')),
    ('person', '比尔·盖茨', ('比尔·盖茨','Bill Gates')),
    ('person', '蒂姆·库克', ('蒂姆·库克','Tim Cook')),
    ('person', '马克·扎克伯格', ('马克·扎克伯格','扎克伯格','Mark Zuckerberg')),
    ('person', '萨提亚·纳德拉', ('萨提亚·纳德拉','萨蒂亚·纳德拉','Satya Nadella')),
    ('person', '习近平', ('习近平','Xi Jinping')),
    ('person', '李强', ('李强',)),
    ('person', '潘功胜', ('潘功胜',)),
    ('person', '吴清', ('吴清',)),
    ('person', '雷军', ('雷军',)),
    ('person', '任正非', ('任正非',)),
    ('person', '梁文锋', ('梁文锋',)),
    ('person', '马化腾', ('马化腾',)),
    ('person', '马云', ('马云','Jack Ma')),
    ('person', '钟睒睒', ('钟睒睒',)),
    ('person', '植田和男', ('植田和男','Kazuo Ueda')),
    ('person', '克里斯蒂娜·拉加德', ('克里斯蒂娜·拉加德','拉加德','Christine Lagarde')),
    ('government', '美国联邦储备委员会', ('美国联邦储备委员会','美国联邦储备系统','美联储','Federal Reserve','Federal Reserve Board','FOMC')),
    ('government', '美国财政部', ('美国财政部','U.S. Treasury','US Treasury','Department of the Treasury')),
    ('government', '美国白宫', ('美国白宫','白宫','White House')),
    ('government', '美国政府', ('美国联邦政府','美国政府','U.S. government','US government')),
    ('government', '美国国会', ('美国国会','U.S. Congress','US Congress')),
    ('government', '美国证券交易委员会', ('美国证券交易委员会','美国证监会','Securities and Exchange Commission','SEC')),
    ('government', '美国商务部', ('美国商务部','U.S. Department of Commerce')),
    ('government', '美国国务院', ('美国国务院','U.S. Department of State','US Department of State')),
    ('government', '中国人民银行', ('中国人民银行','中国央行','人民银行','People’s Bank of China',"People's Bank of China",'PBOC')),
    ('government', '中国国务院', ('中华人民共和国国务院','中国国务院')),
    ('government', '中国政府', ('中国政府','Chinese government')),
    ('government', '中国财政部', ('中华人民共和国财政部','中国财政部')),
    ('government', '中国商务部', ('中华人民共和国商务部','中国商务部')),
    ('government', '中国证监会', ('中国证券监督管理委员会','中国证监会','CSRC')),
    ('government', '国家发展改革委', ('国家发展和改革委员会','国家发展改革委','国家发改委')),
    ('government', '国家金融监督管理总局', ('国家金融监督管理总局','金融监管总局')),
    ('government', '国家统计局', ('中华人民共和国国家统计局','中国国家统计局','国家统计局')),
    ('government', '日本银行', ('日本银行','日本央行','Bank of Japan','BOJ')),
    ('government', '欧洲中央银行', ('欧洲中央银行','欧洲央行','European Central Bank','ECB')),
    ('government', '英格兰银行', ('英格兰银行','英国央行','Bank of England')),
    ('government', '香港金融管理局', ('香港金融管理局','香港金管局','HKMA')),
    ('organization', '美国民主党', ('美国民主党','Democratic Party')),
    ('organization', '美国共和党', ('美国共和党','Republican Party')),
    ('organization', '英伟达', ('英伟达','NVIDIA','Nvidia Corporation')),
    ('organization', '超威半导体', ('超威半导体','超微半导体','Advanced Micro Devices','AMD')),
    ('organization', '英特尔', ('英特尔','Intel Corporation','Intel')),
    ('organization', '台积电', ('台湾积体电路制造','台积电','TSMC')),
    ('organization', '三星电子', ('三星电子','Samsung Electronics')),
    ('organization', 'SK海力士', ('SK海力士','SK 海力士','SK hynix')),
    ('organization', '美光科技', ('美光科技','Micron Technology','Micron')),
    ('organization', '博通', ('博通公司','博通','Broadcom')),
    ('organization', '阿斯麦', ('阿斯麦','ASML')),
    ('organization', 'OpenAI', ('OpenAI','Open AI')),
    ('organization', 'Anthropic', ('Anthropic',)),
    ('organization', 'DeepSeek', ('DeepSeek','深度求索')),
    ('organization', '微软', ('微软','Microsoft Corporation','Microsoft')),
    ('organization', '谷歌', ('谷歌','Google LLC','Google')),
    ('organization', 'Alphabet', ('Alphabet Inc.','Alphabet')),
    ('organization', '苹果公司', ('苹果公司','Apple Inc.','Apple Inc')),
    ('organization', '亚马逊', ('亚马逊','Amazon.com','Amazon')),
    ('organization', 'Meta', ('Meta Platforms','Meta公司')),
    ('organization', '特斯拉', ('特斯拉','Tesla Inc.','Tesla')),
    ('organization', '伯克希尔·哈撒韦', ('伯克希尔·哈撒韦','伯克希尔哈撒韦','伯克希尔','Berkshire Hathaway')),
    ('organization', '高盛集团', ('高盛集团','高盛','Goldman Sachs')),
    ('organization', '摩根大通', ('摩根大通','JPMorgan Chase','J.P. Morgan','JPMorgan')),
    ('organization', '摩根士丹利', ('摩根士丹利','Morgan Stanley')),
    ('organization', '美国银行', ('美国银行','Bank of America')),
    ('organization', '花旗集团', ('花旗集团','花旗银行','Citigroup','Citibank')),
    ('organization', '贝莱德', ('贝莱德','BlackRock')),
    ('organization', '桥水基金', ('桥水基金','Bridgewater Associates')),
    ('organization', '中国工商银行', ('中国工商银行','工商银行','ICBC')),
    ('organization', '中国建设银行', ('中国建设银行','建设银行')),
    ('organization', '中国农业银行', ('中国农业银行','农业银行')),
    ('organization', '中国银行', ('中国银行股份有限公司','中国银行','Bank of China')),
    ('organization', '招商银行', ('招商银行','China Merchants Bank')),
    ('organization', '中信银行', ('中信银行','China CITIC Bank')),
    ('organization', '交通银行', ('交通银行','Bank of Communications')),
    ('organization', '中国平安', ('中国平安保险','中国平安','Ping An')),
    ('organization', '中国人寿', ('中国人寿保险','中国人寿','China Life')),
    ('organization', '中国太保', ('中国太平洋保险','中国太保')),
    ('organization', '中国人保', ('中国人民保险','中国人保')),
    ('organization', '中央汇金', ('中央汇金投资有限责任公司','中央汇金','汇金公司')),
    ('organization', '中国证券金融', ('中国证券金融股份有限公司','中国证券金融','证金公司')),
    ('organization', '中国投资有限责任公司', ('中国投资有限责任公司','中投公司')),
    ('organization', '全国社会保障基金理事会', ('全国社会保障基金理事会','全国社保基金','社保基金理事会')),
    ('organization', '上海证券交易所', ('上海证券交易所','上交所')),
    ('organization', '深圳证券交易所', ('深圳证券交易所','深交所')),
    ('organization', '北京证券交易所', ('北京证券交易所','北交所')),
    ('organization', '香港交易所', ('香港交易所','香港联合交易所','港交所','HKEX')),
    ('organization', '腾讯', ('腾讯控股','腾讯公司','腾讯','Tencent')),
    ('organization', '阿里巴巴', ('阿里巴巴集团','阿里巴巴','Alibaba Group','Alibaba')),
    ('organization', '百度', ('百度集团','百度公司','百度','Baidu')),
    ('organization', '华为', ('华为技术有限公司','华为','Huawei')),
    ('organization', '小米集团', ('小米集团','小米公司','Xiaomi')),
    ('organization', '字节跳动', ('字节跳动','ByteDance')),
    ('organization', '宁德时代', ('宁德时代','CATL')),
    ('organization', '比亚迪', ('比亚迪','BYD')),
    ('organization', '中芯国际', ('中芯国际','SMIC')),
    ('organization', '长江存储', ('长江存储','YMTC')),
    ('organization', '长鑫存储', ('长鑫存储','合肥长鑫','CXMT')),
    ('organization', '中国石油', ('中国石油天然气股份有限公司','中国石油','PetroChina')),
    ('organization', '中国石化', ('中国石油化工股份有限公司','中国石化','Sinopec')),
    ('organization', '中国海油', ('中国海洋石油有限公司','中国海洋石油','中国海油','CNOOC')),
    ('organization', '沙特阿美', ('沙特阿美','Saudi Aramco')),
    ('organization', '埃克森美孚', ('埃克森美孚','ExxonMobil','Exxon Mobil')),
    ('organization', '雪佛龙', ('雪佛龙','Chevron')),
    ('organization', '中国铝业', ('中国铝业股份有限公司','中国铝业','Chalco')),
    ('organization', '紫金矿业', ('紫金矿业','Zijin Mining')),
    ('organization', '北方稀土', ('北方稀土',)),
    ('organization', '北方铜业', ('北方铜业',)),
    ('organization', '山东黄金', ('山东黄金',)),
    ('organization', '中金黄金', ('中金黄金',)),
    ('organization', '国际货币基金组织', ('国际货币基金组织','IMF')),
    ('organization', '世界银行', ('世界银行','World Bank')),
    ('organization', '石油输出国组织', ('石油输出国组织','欧佩克','OPEC')),
    ('asset', '比特币', ('比特币','Bitcoin','BTC','BTC/USDT','BTCUSDT')),
    ('asset', '以太坊', ('以太坊','以太币','Ethereum','Ether','ETH','ETH/USDT','ETHUSDT')),
    ('asset', '泰达币', ('泰达币','Tether','USDT')),
    ('asset', '美元', ('美元','US dollar','U.S. dollar','USD')),
    ('asset', '人民币', ('人民币','Chinese yuan','Renminbi','RMB','CNY')),
    ('asset', '日元', ('日元','Japanese yen','JPY')),
    ('asset', '欧元', ('欧元','euro','EUR')),
    ('asset', '美国2年期国债', ('美国2年期国债','美国两年期国债','2年期美债','两年期美债','2-year Treasury','two-year Treasury')),
    ('asset', '美国10年期国债', ('美国10年期国债','美国十年期国债','10年期美债','十年期美债','10-year Treasury','ten-year Treasury')),
    ('asset', '美国30年期国债', ('美国30年期国债','美国三十年期国债','30年期美债','30-year Treasury')),
    ('asset', '中国2年期国债', ('中国2年期国债','中国两年期国债','2年期中国国债')),
    ('asset', '中国10年期国债', ('中国10年期国债','中国十年期国债','10年期中国国债')),
    ('asset', '中国30年期国债', ('中国30年期国债','中国三十年期国债','30年期中国国债')),
    ('asset', '沪深300ETF华泰柏瑞', ('沪深300ETF华泰柏瑞','华泰柏瑞沪深300ETF','SHSE.510300','510300.SH')),
    ('asset', '科创芯片ETF嘉实', ('科创芯片ETF嘉实','嘉实科创芯片ETF','SHSE.588200','588200.SH')),
    ('asset', '有色金属ETF华夏', ('有色金属ETF华夏','华夏有色金属ETF','SHSE.516650','516650.SH')),
    ('asset', '十年国债ETF国泰', ('十年国债ETF国泰','国泰十年国债ETF','SHSE.511260','511260.SH')),
    ('commodity', '原油', ('原油','crude oil')),
    ('commodity', 'WTI原油', ('WTI原油','WTI crude','West Texas Intermediate','西德克萨斯中质原油')),
    ('commodity', '布伦特原油', ('布伦特原油','Brent crude','Brent oil')),
    ('commodity', '黄金', ('黄金','金价','gold price','gold bullion','gold futures','spot gold','XAU/USD','XAUUSD')),
    ('commodity', '白银', ('白银','银价','silver price','silver bullion','silver futures','spot silver','XAG/USD','XAGUSD')),
    ('commodity', '天然气', ('天然气','natural gas')),
    ('commodity', '液化天然气', ('液化天然气','liquefied natural gas','LNG')),
    ('commodity', '铜', ('铜价','铜期货','沪铜','伦铜','电解铜','copper price','copper futures')),
    ('commodity', '铝', ('铝价','铝期货','沪铝','伦铝','电解铝','aluminum price','aluminium price')),
    ('commodity', '碳酸锂', ('碳酸锂','lithium carbonate')),
    ('commodity', '铁矿石', ('铁矿石','iron ore')),
    ('commodity', '动力煤', ('动力煤','thermal coal')),
    ('commodity', '焦煤', ('焦煤','coking coal')),
    ('commodity', '螺纹钢', ('螺纹钢','steel rebar')),
    ('commodity', '大豆', ('大豆','soybeans')),
    ('commodity', '小麦', ('小麦','wheat')),
    ('product', 'ChatGPT', ('ChatGPT','Chat GPT')),
    ('product', 'GPT-4o', ('GPT-4o','GPT 4o')),
    ('product', 'GPT-5', ('GPT-5','GPT 5')),
    ('product', 'GPT-6-Astra', ('GPT-6-Astra','GPT 6 Astra')),
    ('product', 'DeepSeek-V3', ('DeepSeek-V3','DeepSeek V3')),
    ('product', 'DeepSeek-R1', ('DeepSeek-R1','DeepSeek R1')),
    ('product', 'DeepSeek-V4.1-Flash', ('DeepSeek-V4.1-Flash','DeepSeek V4.1 Flash')),
    ('product', 'Qwen3', ('Qwen3','Qwen 3','通义千问3')),
    ('product', 'Qwen3.8-Omni-Flash', ('Qwen3.8-Omni-Flash','Qwen 3.8 Omni Flash')),
    ('product', 'Claude Code', ('Claude Code',)),
    ('product', 'GitHub Copilot', ('GitHub Copilot',)),
    ('product', '英伟达H100', ('H100 GPU','H100芯片','H100显卡','NVIDIA H100','英伟达H100')),
    ('product', '英伟达H200', ('H200 GPU','H200芯片','H200显卡','NVIDIA H200','英伟达H200')),
    ('product', '英伟达B200', ('B200 GPU','B200芯片','B200显卡','NVIDIA B200','英伟达B200')),
    ('product', '英伟达GB200', ('GB200 NVL72','NVIDIA GB200','英伟达GB200')),
    ('product', '华为昇腾910', ('昇腾910','昇腾 910','Ascend 910')),
    ('product', '特斯拉Model 3', ('特斯拉Model 3','Tesla Model 3','Model 3')),
    ('product', '特斯拉Model Y', ('特斯拉Model Y','Tesla Model Y','Model Y')),
    ('index', '上证指数', ('上证综合指数','上证指数','上证综指','Shanghai Composite','SSE Composite')),
    ('index', '深证成指', ('深证成份指数','深证成指','深成指','Shenzhen Component')),
    ('index', '创业板指', ('创业板指数','创业板指','ChiNext Index')),
    ('index', '科创50指数', ('科创50指数','科创50','科创板50指数','STAR 50')),
    ('index', '北证50指数', ('北证50指数','北证50','北京证券交易所50指数','BSE 50')),
    ('index', '沪深300指数', ('沪深300指数','沪深300','CSI 300','CSI300')),
    ('index', '中证500指数', ('中证500指数','中证500','CSI 500','CSI500')),
    ('index', '中证1000指数', ('中证1000指数','中证1000','CSI 1000','CSI1000')),
    ('index', '中证2000指数', ('中证2000指数','中证2000','CSI 2000','CSI2000')),
    ('index', '恒生指数', ('恒生指数','Hang Seng Index','HSI')),
    ('index', '恒生科技指数', ('恒生科技指数','Hang Seng TECH Index','HSTECH')),
    ('index', '标普500指数', ('标准普尔500指数','标普500指数','标普500','S&P 500','S&P500','SPX')),
    ('index', '道琼斯工业平均指数', ('道琼斯工业平均指数','道琼斯指数','道指','Dow Jones Industrial Average','DJIA')),
    ('index', '纳斯达克综合指数', ('纳斯达克综合指数','纳斯达克综指','纳斯达克指数','Nasdaq Composite','IXIC')),
    ('index', '纳斯达克100指数', ('纳斯达克100指数','纳斯达克100','纳指100','Nasdaq-100','Nasdaq 100','NDX')),
    ('index', '罗素2000指数', ('罗素2000指数','罗素2000','Russell 2000')),
    ('index', '费城半导体指数', ('费城半导体指数','Philadelphia Semiconductor Index','PHLX Semiconductor Index')),
    ('index', 'VIX波动率指数', ('VIX波动率指数','VIX指数','CBOE Volatility Index','VIX')),
    ('index', '美元指数', ('美元指数','U.S. Dollar Index','US Dollar Index','DXY')),
)

_aliases = {alias.casefold(): (kind, name) for kind, name, aliases in CATALOG for alias in aliases}
def _alias_pattern(alias):
    return (r'(?<![A-Za-z0-9])' if alias[:1].isascii() else '') + re.escape(alias) + (r'(?![A-Za-z0-9])' if alias[-1:].isascii() else '')


_pattern = re.compile('|'.join(_alias_pattern(alias) for alias in sorted(_aliases, key=lambda value: (-len(value), value))), re.I)
_boilerplate = re.compile(r'^\s*(?:来源|出处|文章来源|转载来源|作者|责任编辑|编辑|发布机构|发布单位|音频模型|图表模型|原视频发布日期|文章生成日期)\s*[:：].*$', re.M)
_urls = re.compile(r'https?://[^\s<>\])]+')
_full_org = re.compile(r'(?:^|[\s“「《（(，,。；;：:])(?P<name>[\u4e00-\u9fffA-Za-z0-9·]{2,28}(?:股份有限公司|有限责任公司|投资合伙企业|证券交易所|大学|研究院))(?=$|[\s”」》）)，,。；;：:]|(?:发布|表示|宣布|认为|计划))')
_types = {'person':'person','人物':'person','人名':'person','organization':'organization','organisation':'organization',
          'org':'organization','company':'organization','机构':'organization','公司':'organization','企业':'organization',
          'government':'government','政府':'government','政府机构':'government','asset':'asset','security':'asset',
          '资产':'asset','证券':'asset','stock':'asset','股票':'asset','fund':'asset','基金':'asset',
          'etf':'asset','bond':'asset','债券':'asset','currency':'asset','货币':'asset',
          'commodity':'commodity','商品':'commodity','大宗商品':'commodity',
          'product':'product','产品':'product','index':'index','指数':'index','object':'object','物':'object','物品':'object'}
_generic = {'市场','经济','科技','金融','政策','行业','公司','政府','人物','机构','产品','物品','资产','证券','商品',
            '股票','债券','基金','指数','ETF','人工智能','芯片','模型','软件','数据','投资','收益','风险','通胀',
            'market','economy','technology','company','government','asset','product','index','topic','finance'}
_generic = {name.casefold() for name in _generic}


def _structured_items(row):
    metadata = row.get('metadata', {})
    if not isinstance(metadata, dict):
        metadata = {}
    if not metadata and isinstance(row.get('metadata_json'), str):
        try:
            metadata = json.loads(row['metadata_json'])
        except (ValueError, TypeError):
            metadata = {}
    candidates = []
    for source in (row, metadata if isinstance(metadata, dict) else {}):
        for key in ('entities', 'named_entities', 'knowledge_entities'):
            values = source.get(key, [])
            if isinstance(values, list):
                candidates.extend(values[:256])
    return [item for item in candidates if isinstance(item, dict)]


def _structured(row):
    result = set()
    candidates = _structured_items(row)
    for item in candidates:
        if not isinstance(item, dict):
            continue
        name = item.get('canonical_name') or item.get('name') or item.get('label')
        kind = _types.get(str(item.get('type') or item.get('entity_type') or '').casefold())
        if not isinstance(name, str) or not kind:
            continue
        name = name.strip()
        if not 2 <= len(name) <= 100 or name.casefold() in _generic:
            continue
        known = _aliases.get(name.casefold())
        if known:
            kind, name = known
            aliases = tuple(alias for alias, target in _aliases.items() if target == known)
        else:
            # Unknown aliases alone cannot verify a claimed canonical identity.
            aliases = (name,)
        result.add((kind, name, tuple(sorted(aliases))))
    return tuple(sorted(result))


def structured_signature(row):
    return _structured(row)


# Organization extraction deliberately remains broad. Only this explicit company
# directory (and explicitly typed companies) is eligible for investment links.
_non_companies = {'美国民主党', '美国共和党', '中央汇金', '中国证券金融', '中国投资有限责任公司',
                  '全国社会保障基金理事会', '上海证券交易所', '深圳证券交易所', '北京证券交易所',
                  '国际货币基金组织', '世界银行', '石油输出国组织', '桥水基金'}
_companies = {name for kind, name, _ in CATALOG if kind == 'organization' and name not in _non_companies}
_company_types = {'company', '公司', '企业'}
_security_code = re.compile(r'^(SHSE|SZSE|BJSE|HKEX|NASDAQ|NYSE)\.([A-Z0-9]{1,8})$')


def investment_signature(row):
    """Extra link identity inputs; do not rewrite upstream entity schemas."""
    return tuple(sorted((str(item.get('canonical_name') or item.get('name') or item.get('label') or ''),
                         str(item.get('type') or item.get('entity_type') or '').casefold(),
                         str(item.get('symbol') or item.get('ticker') or '').upper())
                        for item in _structured_items(row)))


def _investment_target(row, entity):
    kind, name = entity['type'], entity['name']
    eligible = kind in {'asset', 'commodity', 'index'} or (kind == 'organization' and name in _companies)
    symbol = None
    for item_name, item_type, code in investment_signature(row):
        canonical = _aliases.get(item_name.casefold(), (None, item_name))[1]
        if canonical != name:
            continue
        if kind == 'organization' and name not in _non_companies and item_type in _company_types:
            eligible = True
        # A qualified market code must itself occur in the document. Metadata
        # without a matching source mention cannot merge company identities.
        if _security_code.fullmatch(code) and re.search(_alias_pattern(code), _clean(str(row.get('title') or '') + '\n' + str(row.get('body') or '')), re.I):
            if kind in {'asset', 'organization'}:
                symbol = code
    if not eligible:
        return None
    return {'id': 'security:' + symbol if symbol else entity['id'],
            'name': symbol or name, 'type': 'security' if symbol else kind,
            'entity_ids': [entity['id']], 'evidence': entity['evidence']}


def _document_order(row):
    # Source publication time is primary; capture time is a disclosed fallback.
    for field in ('published_at', 'captured_at'):
        try:
            value = datetime.fromisoformat(str(row.get(field)).replace('Z', '+00:00'))
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone(timedelta(hours=8)))
            return value.timestamp(), row['id']
        except (ValueError, TypeError, OverflowError):
            continue
    return 0, row['id']


def _valid_mention(text, end, alias, kind):
    tail = text[end:]
    if alias in ('美国银行', '中国银行') and tail.startswith(('业', '界')):
        return False
    if alias == '黄金' and tail.startswith(('周', '时代', '时期', '地段', '时段', '法则', '比例', '分割', '搭档')):
        return False
    if alias == '白银' and tail.startswith(('市', '区')):
        return False
    if kind == 'product' and re.match(r'(?:\.\d|-[A-Za-z0-9])', tail):
        return False
    return True


def _id(kind, name):
    return kind + ':' + hashlib.sha256(name.encode()).hexdigest()[:16]


def _clean(text):
    # Replace instead of removing, so evidence offsets refer to the original text.
    for pattern in (_boilerplate, _urls):
        text = pattern.sub(lambda match: ' ' * len(match.group()), text)
    return text


@lru_cache(maxsize=8192)
def _extract(title, body, publisher, structured=(), evidence_limit=3):
    entities = {}
    for field, original in (('title', title), ('body', body)):
        text = _clean(original)
        if publisher:
            prefix = re.match(r'^\s*' + re.escape(publisher) + r'\s*[:：|｜]', text)
            if prefix:
                text = ' ' * prefix.end() + text[prefix.end():]
        matches = []
        for match in _pattern.finditer(text):
            alias = match.group().casefold()
            if not _valid_mention(text, match.end(), alias, _aliases[alias][0]):
                continue
            matches.append((match.start(), match.end(), *_aliases[alias], 'catalog_alias'))
        for match in _full_org.finditer(text):
            start, end = match.span('name')
            if any(a < end and start < b for a, b, *_ in matches):
                continue
            matches.append((start, end, 'organization', match.group('name'), 'full_organization_name'))
        for kind, name, aliases in structured:
            pattern = re.compile('|'.join(_alias_pattern(alias) for alias in sorted(aliases, key=lambda v: -len(v))), re.I)
            for match in pattern.finditer(text):
                if not _valid_mention(text, match.end(), match.group().casefold(), kind):
                    continue
                if any(start == match.start() and end == match.end() and other_name == name for start, end, _, other_name, _ in matches):
                    continue
                matches.append((match.start(), match.end(), kind, name, 'structured_text_match'))
        for start, end, kind, name, method in sorted(matches):
            key = _id(kind, name)
            item = entities.setdefault(key, {'id': key, 'name': name, 'type': kind, 'evidence': []})
            if evidence_limit is None or len(item['evidence']) < evidence_limit:
                item['evidence'].append({'field': field, 'start': start, 'end': end,
                    'text': original[start:end], 'context': original[max(0, start - 45):end + 45], 'method': method})
    return tuple(entities[key] for key in sorted(entities))


def extract(row, *, evidence_limit=3):
    return list(_extract(str(row.get('title') or ''), str(row.get('body') or ''), str(row.get('source_name') or ''), _structured(row), evidence_limit))


def relationships(rows):
    """Chronological neighboring documents per investment target, never a clique.

    Merge targets sharing a document pair. These links express shared investment
    subjects, not causal influence or investment recommendations.
    """
    mentions = defaultdict(dict)
    document_rows = {row['id']: row for row in rows}
    for row in rows:
        # Consider all occurrences before deciding whether a target has an
        # independent mention. The ordinary node-detail preview stays at three.
        entities = extract(row, evidence_limit=None)
        company_spans = [proof for entity in entities if entity['type']=='organization'
                         and _investment_target(row, entity) is not None for proof in entity['evidence']]
        for entity in entities:
            target = _investment_target(row, entity)
            if target is None:
                continue
            if entity['type'] in {'commodity', 'asset', 'index'}:
                # A commodity word inside a company name is not a separate
                # investment subject. Keep all extracted node evidence intact;
                # remove only covered spans from this relationship's proof.
                target['evidence'] = [proof for proof in target['evidence'] if not any(
                    proof['field']==company['field'] and company['start']<=proof['start']
                    and proof['end']<=company['end'] for company in company_spans)]
                if not target['evidence']:
                    continue
            target['evidence'] = target['evidence'][:3]
            previous = mentions[target['id']].get(row['id'])
            if previous:
                previous['entity_ids'] = sorted(set(previous['entity_ids'] + target['entity_ids']))
                previous['evidence'].extend(target['evidence'])
            else:
                mentions[target['id']][row['id']] = dict(target, evidence=list(target['evidence']))
    pairs = {}
    for ident, documents in sorted(mentions.items()):
        ordered = sorted(documents, key=lambda value: _document_order(document_rows[value]))
        for first, second in zip(ordered, ordered[1:]):
            source, target = sorted((first, second))
            subject = documents[source]
            pair = pairs.setdefault((source, target), {'source': source, 'target': target, 'kind': 'shared_entity',
                                                      'link_rule': 'investment_target_chronological_neighbors', 'targets': []})
            pair['targets'].append({'id': ident, 'name': subject['name'], 'type': subject['type'],
                                    'source_entity_ids': subject['entity_ids'],
                                    'target_entity_ids': documents[target]['entity_ids'],
                                    'source_evidence': subject['evidence'], 'target_evidence': documents[target]['evidence']})
    result = []
    for key, pair in sorted(pairs.items()):
        first = pair['targets'][0]
        pair.update(entity_id=first['id'], entity_name='、'.join(item['name'] for item in pair['targets']),
                    entity_type=first['type'])
        result.append(pair)
    return result
