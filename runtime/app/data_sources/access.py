"""Download groups follow the source endpoint, not the asset's exchange."""

REGIONS = ('domestic', 'overseas', 'all')
PROVIDER_REGIONS = {
    'emquant': 'domestic', 'fund_nav': 'domestic', 'csindex': 'domestic',
    'csindex_bse': 'domestic', 'em_index': 'domestic', 'em_global_index': 'domestic',
    'ths_index': 'domestic', 'cnindex_components': 'domestic', 'chinabond': 'domestic',
    'sina_us': 'domestic', 'sina_hk': 'domestic',
    'yahoo_chart': 'overseas', 'cnn': 'overseas', 'coinbase': 'overseas', 'treasury': 'overseas',
}


def validate_region(region):
    if region not in REGIONS:
        raise ValueError('数据分组须为 domestic、overseas 或 all')
    return region


def region_for(item):
    provider=item.get('provider','emquant')
    if provider not in PROVIDER_REGIONS:
        raise ValueError('数据源尚未登记访问分组：'+provider)
    return PROVIDER_REGIONS[provider]


def select(items,region):
    validate_region(region)
    return [r for r in items if region=='all' or region_for(r)==region]
