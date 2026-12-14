"""Public creator feed and video identity; no credential extraction or media download."""
from datetime import datetime, timezone
import json
import re

from ..persistence import persist_source_documents

CREATOR_ID='3706972811561025'
CREATOR_NAME='土豆看财报'


def request(path,params):
    import requests
    from .sync_worker import allowed
    allowed()
    with requests.get('https://api.bilibili.com/'+path,params=params,
                      headers={'User-Agent':'Mozilla/5.0','Referer':'https://www.bilibili.com/'},
                      timeout=(5,12),allow_redirects=False,stream=True) as response:
        if response.status_code!=200:raise ValueError('SOURCE_BILIBILI_HTTP_'+str(response.status_code))
        raw=bytearray()
        for chunk in response.iter_content(65536):
            raw.extend(chunk)
            if len(raw)>3_000_000:raise ValueError('SOURCE_BILIBILI_TOO_LARGE')
    from .market import _raw_path
    raw_path=_raw_path('bilibili','public_api',suffix='json');raw_path.write_bytes(raw)
    try:payload=json.loads(raw)
    except ValueError:raise ValueError('SOURCE_BILIBILI_LOGIN_OR_ACCESS_CHECK') from None
    if payload.get('code')!=0:raise ValueError('SOURCE_BILIBILI_CODE_'+str(payload.get('code')))
    return payload.get('data') or {},bytes(raw)


def video_identity(bvid):
    if not re.fullmatch(r'BV[0-9A-Za-z]{10}',bvid):raise ValueError('SOURCE_INVALID_BVID')
    info,raw=request('x/web-interface/view',{'bvid':bvid})
    if str(info.get('owner',{}).get('mid'))!=CREATOR_ID:raise ValueError('SOURCE_VIDEO_NOT_FROM_SELECTED_CREATOR')
    doc=dict(document_type='social_video_metadata',title=info['title'],body=info.get('desc') or '',
             source_url='https://www.bilibili.com/video/'+bvid,source_name=CREATOR_NAME,
             source_item_id=bvid,published_at=datetime.fromtimestamp(info['pubdate'],timezone.utc).isoformat(),
             metadata={'source_key':'bilibili','creator_id':CREATOR_ID,'bvid':bvid,'cid':info.get('cid'),
                       'duration':info.get('duration'),'content_stage':'metadata','pages':info.get('pages',[])})
    persist_source_documents('bilibili','social_video_metadata',bvid,[doc],raw,initialize_database=False)
    return info


def feed_documents(payload):
    for item in (payload.get('items') or [])[:20]:
        modules=item.get('modules') or {};author=modules.get('module_author') or {}
        if str(author.get('mid'))!=CREATOR_ID:continue
        dynamic=modules.get('module_dynamic') or {};major=dynamic.get('major') or {}
        archive=major.get('archive') or {};article=major.get('article') or {};opus=major.get('opus') or {}
        text=(dynamic.get('desc') or {}).get('text') or (opus.get('summary') or {}).get('text') or article.get('desc') or ''
        identifier=str(item.get('id_str') or '')
        bvid=archive.get('bvid');title=archive.get('title') or article.get('title') or opus.get('title') or text[:100]
        if not title or not identifier:continue
        yield dict(document_type='social_video_metadata' if bvid else 'social_article',title=title,
                   body=text,source_url='https://www.bilibili.com/video/'+bvid if bvid else 'https://www.bilibili.com/opus/'+identifier,
                   source_name=CREATOR_NAME,source_item_id=identifier,
                   published_at=datetime.fromtimestamp(author['pub_ts'],timezone.utc).isoformat() if author.get('pub_ts') else None,
                   metadata={'source_key':'bilibili','creator_id':CREATOR_ID,'bvid':bvid,
                             'images':opus.get('pics') or (major.get('draw') or {}).get('items') or article.get('covers') or [],
                             'content_stage':'metadata' if bvid else 'feed_text','provider_record':item})


def collect():
    try:
        payload,raw=request('x/polymer/web-dynamic/v1/feed/space',{'host_mid':CREATOR_ID})
    except ValueError as exc:
        if str(exc)=='SOURCE_BILIBILI_HTTP_412':
            raise ValueError('SOURCE_BILIBILI_BROWSER_REQUIRED_HTTP_412') from None
        raise
    result=persist_source_documents('bilibili','social_creator',CREATOR_ID,feed_documents(payload),raw,initialize_database=False)
    return {**result,'status':'SUCCESS' if result['rows'] else 'EMPTY'}
