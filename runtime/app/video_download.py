"""Bilibili download adapted to the sibling video-downloader's Standard approach.

Reference: BingkangShi/video-downloader, commit 83c666dd5e0eae2d4fffb879fbc7b9cac183d53d.
Reuse its installed aria2/FFmpeg tools; media stays in this project's data lake.
"""
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import shutil

from .db import ROOT

DOWNLOADER_ROOT=ROOT.parent/'video-downloader'


def ffmpeg_tool(name):
    bundled=DOWNLOADER_ROOT/'bin'/(name+'.exe')
    return str(bundled) if bundled.is_file() else shutil.which(name)


def options(root,workers,downloader_root=DOWNLOADER_ROOT):
    root=Path(root);binary=Path(downloader_root)/'bin'
    value=dict(format='bv*[height<=1080]+ba/b[height<=1080]',outtmpl=str(root/'source.%(ext)s'),
               merge_output_format='mp4',noplaylist=True,quiet=True,no_warnings=True,
               socket_timeout=15,retries=3,fragment_retries=3,max_filesize=600_000_000,
               concurrent_fragment_downloads=int(workers),continuedl=True)
    if (binary/'ffmpeg.exe').is_file():value['ffmpeg_location']=str(binary)
    if (binary/'aria2c.exe').is_file():
        # aria2 caps per-server connections at 16; the platform worker setting is unchanged.
        count=max(1,min(16,int(workers)))
        value['external_downloader']={'default':str(binary/'aria2c.exe'),'dash':'native','m3u8':'native'}
        value['external_downloader_args']={'aria2c':['--async-dns=false','--disable-ipv6=true',
            f'--max-connection-per-server={count}',f'--split={count}','--min-split-size=1M',
            '--file-allocation=none','--connect-timeout=15','--timeout=30','--max-tries=10','--retry-wait=2']}
    return value


def download(bvid,root,workers):
    import yt_dlp
    if not re.fullmatch(r'BV[0-9A-Za-z]{10}',bvid):raise ValueError('SOURCE_INVALID_BVID')
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    existing=next((p for p in root.glob('source.*') if p.suffix in ('.mp4','.mkv','.webm','.flv') and p.stat().st_size),None)
    if existing:return existing
    settings=options(root,workers)
    def progress(event):
        # Signed CDN URLs and browser credentials never enter the progress file.
        state={k:event.get(k) for k in ('status','downloaded_bytes','total_bytes','speed','eta')}
        state.update(bvid=bvid,at=datetime.now(timezone.utc).isoformat(),engine='yt-dlp + aria2' if 'external_downloader' in settings else 'yt-dlp',
                     fragment_workers=int(workers))
        (root/'download-progress.json').write_text(json.dumps(state,ensure_ascii=False),encoding='utf-8')
    class QuietLogger:
        def debug(self,*args):pass
        def warning(self,*args):pass
        def error(self,*args):pass
    settings.update(logger=QuietLogger(),progress_hooks=[progress])
    try:
        with yt_dlp.YoutubeDL(settings) as downloader:downloader.download(['https://www.bilibili.com/video/'+bvid])
    except yt_dlp.utils.DownloadError:
        raise ValueError('B站下载未完成，已保留续传文件；检查公开视频访问状态后重试') from None
    result=next((p for p in root.glob('source.*') if p.suffix in ('.mp4','.mkv','.webm','.flv') and p.stat().st_size),None)
    if not result:raise ValueError('未取得完整视频文件')
    return result
