"""Timestamped audio transcripts and verified chart figures for Bilibili research."""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess

from .db import DATA_LAKE
from .persistence import persist_source_documents

MODEL_ID='openai/whisper-large-v3'
MODEL_PATH=DATA_LAKE/'models'/'whisper-large-v3'
CHART_CUES=('这张图','这个图','看图','图表','曲线','柱状','折线','横轴','纵轴','走势图','资产负债表','现金流量表','利润表','毛利率','净利润','同比','环比','营收')
CHART_WINDOW_SECONDS=30.0


def model_ready(model_path=MODEL_PATH):
    root=Path(model_path)
    required=('config.json','generation_config.json','preprocessor_config.json','tokenizer_config.json','tokenizer.json','model.safetensors')
    return all((root/name).is_file() for name in required) and (root/'model.safetensors').stat().st_size==3_087_130_976


def chart_windows(segments,duration):
    windows=[]
    for segment in segments:
        if not segment.get('chart_expected') and not any(cue in segment['text'] for cue in CHART_CUES):continue
        start=max(0,float(segment['start'])-4);end=min(duration,float(segment['end'])+6)
        while start<end:
            stop=min(end,start+CHART_WINDOW_SECONDS)
            sentence=dict(start=start,end=stop,text=segment['text'])
            if (windows and start<=windows[-1]['end']+2
                    and max(stop,windows[-1]['end'])-min(start,windows[-1]['start'])<=CHART_WINDOW_SECONDS):
                windows[-1]['start']=min(start,windows[-1]['start'])
                windows[-1]['end']=max(stop,windows[-1]['end'])
                windows[-1]['text']+=' '+segment['text']
                windows[-1]['segments'].append(sentence)
            else:
                windows.append(dict(**sentence,status='candidate',segments=[sentence]))
            start=stop
    return sorted(windows,key=lambda w:w['start'])


def figure_samples(window):
    """Keep each chart utterance's frames paired with that utterance, not a whole lecture."""
    seen=set()
    for sentence in window.get('segments', [window]):
        start,end=sentence['start'],sentence['end']
        for point in (start,(start+end)/2,max(start,end-.2)):
            key=(round(point,3),sentence['text'])
            if key in seen:continue
            seen.add(key)
            yield dict(time=round(point,3),start=start,end=end,text=sentence['text'])


def sentence_samples(segments):
    """Pair each spoken sentence with its own midpoint, before the next slide."""
    return [dict(time=round((s['start']+s['end'])/2,3),start=s['start'],end=s['end'],text=s['text'])
            for s in segments if s.get('chart_expected') or any(c in s['text'] for c in CHART_CUES)]


def group_words(chunks):
    output=[]
    for chunk in chunks:
        start,end=chunk.get('timestamp',(None,None));text=chunk.get('text','').strip()
        if start is None or end is None or not text:continue
        if output and start-output[-1]['end']<1.2 and start-output[-1]['start']<18 and not output[-1]['text'].endswith(('。','！','？')):
            output[-1]['end']=float(end);output[-1]['text']+=text
        else:output.append(dict(start=float(start),end=float(end),text=text))
    return output


def transcribe(audio,model_path=MODEL_PATH):
    import torch
    from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor, pipeline
    model_path=Path(model_path)
    if not model_ready(model_path):raise ValueError('完整 Whisper large-v3 模型尚未下载；运行视频 CLI 的 --download-model')
    config=json.loads((model_path/'config.json').read_text(encoding='utf-8'))
    if config.get('model_type')!='whisper' or config.get('decoder_layers')!=32 or config.get('d_model')!=1280 or config.get('num_mel_bins')!=128:
        raise ValueError('仅接受完整 Whisper large-v3；不自动替换为 turbo、small 或 tiny')
    if not torch.cuda.is_available():raise ValueError('未找到 CUDA GPU；不会静默切换到 CPU')
    model=AutoModelForSpeechSeq2Seq.from_pretrained(str(model_path),dtype=torch.float16,local_files_only=True).to('cuda')
    processor=AutoProcessor.from_pretrained(str(model_path),local_files_only=True)
    asr=pipeline('automatic-speech-recognition',model=model,tokenizer=processor.tokenizer,
                 feature_extractor=processor.feature_extractor,batch_size=1,
                 return_timestamps='word',dtype=torch.float16,device=0)
    try:result=asr(str(audio),generate_kwargs={'language':'chinese','task':'transcribe'})
    finally:
        del asr,model
        torch.cuda.empty_cache()
    segments=group_words(result.get('chunks',[]))
    if not segments:raise ValueError('语音转写没有生成有效时间戳')
    return dict(model=MODEL_ID,precision='float16',language='zh',text=result['text'],segments=segments)


def media_command(args):
    from . import platform_adapter
    result=subprocess.run(args,capture_output=True,timeout=1800,**platform_adapter.popen_background_kwargs())
    if result.returncode:raise ValueError('VIDEO_FFMPEG_FAILED')


def media_timing(media):
    from .video_download import ffmpeg_tool
    probe=ffmpeg_tool('ffprobe')
    if not probe:raise ValueError('未找到 FFprobe，不能核对音画时间轴')
    from . import platform_adapter
    result=subprocess.run([probe,'-v','error','-show_entries','format=duration,start_time:stream=codec_type,start_time',
                           '-of','json',str(media)],capture_output=True,timeout=30,
                          **platform_adapter.popen_background_kwargs())
    if result.returncode:raise ValueError('视频文件无法读取')
    info=json.loads(result.stdout);audio=next((s for s in info.get('streams',[]) if s.get('codec_type')=='audio'),None)
    if not audio or not any(s.get('codec_type')=='video' for s in info.get('streams',[])):
        raise ValueError('文件必须同时包含视频和音轨')
    if 'start_time' not in audio:raise ValueError('音轨缺少起始时间，不能直接映射图表时间戳')
    origin=float(info['format'].get('start_time',0))
    duration=float(info['format']['duration']);offset=float(audio['start_time'])-origin
    if not math.isfinite(duration) or duration<=0 or not math.isfinite(offset):raise ValueError('视频时间信息无效')
    return dict(duration=duration,audio_offset_seconds=offset)


def run(bvid,model_path=MODEL_PATH,*,transcript_response=None,verifier=None,prepare_only=False,use_api=False,api_models=None,model_tasks=None,request_key=None):
    from . import video_backend
    if video_backend.enabled():
        if not use_api:
            raise ValueError('远端视频转换会调用模型，请使用 --run --api')
        if prepare_only or transcript_response is not None or verifier is not None or api_models:
            raise ValueError('远端视频算子只接收 BV 号和模型任务名；模型配置在数据后端管理')
        return video_backend.submit(bvid,tasks=model_tasks,request_key=request_key)
    if model_tasks or request_key:
        raise ValueError('模型任务名和任务查询需要先连接数据后端')
    from .data_sources.bilibili_public import video_identity, CREATOR_NAME
    from .data_sync import settings
    from .video_download import download,ffmpeg_tool
    if use_api and not prepare_only and not api_models:
        from .model_router import chain
        if not chain('audio_transcribe') or not chain('chart_verify'):
            raise ValueError('请先配置语音与图表核对任务的模型路由')
    if not prepare_only and not use_api and transcript_response is None and not model_ready(model_path):raise ValueError('请先配置模型路由并使用 --api，或导入带时间戳的音频 API 响应')
    ffmpeg=ffmpeg_tool('ffmpeg')
    if not ffmpeg:raise ValueError('未找到 FFmpeg')
    info=video_identity(bvid)
    if len(info.get('pages',[]))!=1:raise ValueError('多分P视频需要逐P处理，当前入口只接单P视频')
    if not 0<float(info.get('duration',0))<=1800:raise ValueError('单次处理限30分钟以内的视频')
    root=DATA_LAKE/'research'/'video_articles'/bvid;root.mkdir(parents=True,exist_ok=True)
    state_path=root/'state.json'
    def state(stage,**details):state_path.write_text(json.dumps(dict(stage=stage,at=datetime.now(timezone.utc).isoformat(),**details),ensure_ascii=False),encoding='utf-8')
    try:
        state('DOWNLOADING')
        media=download(bvid,root,settings()['download_workers'])
        timing=media_timing(media)
        if abs(timing['duration']-float(info['duration']))>3:raise ValueError('视频时长与来源不符，请检查本地文件是否完整')
        original_audio=root/'audio-original.mka';state('EXTRACTING_AUDIO')
        media_command([ffmpeg,'-y','-i',str(media),'-map','0:a:0','-c:a','copy',str(original_audio)])
        if prepare_only:
            manifest=dict(bvid=bvid,video=str(media),audio=str(original_audio),**timing)
            (root/'audio_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
            state('AUDIO_READY',**manifest)
            return dict(status='AUDIO_READY',**manifest)
        if use_api and transcript_response is None:
            from .video_api import transcribe_audio, transcribe_pinned
            state('TRANSCRIBING_API')
            args=(original_audio,timing['duration']-max(0,timing['audio_offset_seconds']),root)
            transcript=transcribe_pinned(*args,api_models) if api_models else transcribe_audio(*args)
        elif transcript_response is None:
            audio=root/'audio-asr.wav'
            media_command([ffmpeg,'-y','-i',str(original_audio),'-ac','1','-ar','16000',str(audio)])
            state('TRANSCRIBING',model=MODEL_ID);transcript=transcribe(audio,model_path)
        else:
            transcript=dict(transcript_response)
        from .video_evidence import segments_from_response,accepted_figures
        offset=0 if transcript.get('time_origin')=='video' else timing['audio_offset_seconds']
        transcript['segments']=segments_from_response(transcript,timing['duration'],offset_seconds=offset)
        transcript['time_origin']='video';transcript['audio_offset_seconds']=timing['audio_offset_seconds']
        (root/'transcript.json').write_text(json.dumps(transcript,ensure_ascii=False,indent=2),encoding='utf-8')
        windows=chart_windows(transcript['segments'],float(info['duration']));state('EXTRACTING_FIGURES',windows=len(windows))
        figures=[]
        candidate_groups=windows if not api_models else [dict(samples=[sample]) for sample in sentence_samples(transcript['segments'])]
        for index,window in enumerate(candidate_groups):
            samples=window['samples'] if api_models else figure_samples(window)
            for number,sample in enumerate(samples):
                point=sample['time']
                path=root/f'figure-{index+1:03}-{number+1}{"-2" if api_models else ""}.jpg'
                media_command([ffmpeg,'-y','-ss',str(point),'-i',str(media),'-frames:v','1','-q:v','2',str(path)])
                if not path.is_file():continue
                figures.append(dict(**sample,status='candidate',file=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
        (root/'figures.json').write_text(json.dumps(figures,ensure_ascii=False,indent=2),encoding='utf-8')
        if use_api and verifier is None:
            from .video_api import verify_chart,credential_route
            def verifier(image,text):
                key=hashlib.sha256(image.read_bytes()+text.encode()).hexdigest()
                cache=root/('verification-'+key+'.json')
                if cache.exists():return json.loads(cache.read_text(encoding='utf-8'))
                value=verify_chart(image,text,pinned_model=credential_route(api_models['chart'],'vlm') if api_models else None,
                    context=info['title']+'；视频发布于'+datetime.fromtimestamp(info['pubdate'],timezone.utc).isoformat())
                cache.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
                print(json.dumps({'stage':'chart_verified','file':image.name,'verdict':value['verdict']},ensure_ascii=False),flush=True)
                return value
        if verifier:
            state('VERIFYING_FIGURES')
            for figure in figures:
                figure['verification']=verifier(root/figure['file'],figure['text'])
            (root/'figures.json').write_text(json.dumps(figures,ensure_ascii=False,indent=2),encoding='utf-8')
        approved=accepted_figures(figures,root)
        source='https://www.bilibili.com/video/'+bvid
        model=transcript.get('model','外部音频响应')
        from .video_article_render import RENDER_VERSION,article_paragraphs,render_html,render_markdown
        generated_at=datetime.now(timezone.utc).isoformat()
        published_at=datetime.fromtimestamp(info['pubdate'],timezone.utc).isoformat()
        presentation=dict(source_name=CREATOR_NAME,published_at=published_at,generated_at=generated_at)
        article=render_markdown(info['title'],source,transcript,approved,**presentation)
        path=root/'article.md';path.write_text(article,encoding='utf-8')
        html_path=root/'article.html'
        html_path.write_text(render_html(info['title'],source,transcript,approved,**presentation),encoding='utf-8')
        doc=dict(document_type='social_video_article',title=info['title'],body=article,source_url=source,source_name=CREATOR_NAME,
                 source_item_id=bvid+':transcript',published_at=published_at,metadata={'source_key':'bilibili','model':model,'article_path':str(path),'html_path':str(html_path),
                  'transcript_path':str(root/'transcript.json'),'figures':approved,'candidate_count':len(figures),
                  'summary':transcript.get('summary',''),'generated_at':generated_at,'render_version':RENDER_VERSION,
                  'paragraph_groups':transcript.get('paragraph_groups',[]),
                  'paragraph_segments':[p['segment_ids'] for p in article_paragraphs(transcript)],
                  'content_stage':'verified_figures' if verifier else 'transcript_only'})
        saved=persist_source_documents('bilibili','video_article',bvid,[doc],json.dumps(transcript,ensure_ascii=False),initialize_database=False)
        state('COMPLETE',document_ids=saved['ids'],article_path=str(path),figures=len(approved),candidate_count=len(figures))
        return dict(status='SUCCESS',**saved,article_path=str(path),html_path=str(html_path),figures=len(approved),candidate_count=len(figures))
    except Exception as exc:
        state('FAILED',error=str(exc) if isinstance(exc,ValueError) else type(exc).__name__)
        raise


def rebuild_saved_article(document_id, *, paragraph_groups=None):
    """Reformat one stored video without downloading media or calling a model."""
    import sqlite3
    from contextlib import closing
    from .db import connect, DB_PATH
    from .video_article_render import RENDER_VERSION, article_paragraphs, render_html, render_markdown
    from .video_evidence import accepted_figures

    changed_at=datetime.now(timezone.utc).isoformat()
    with closing(connect()) as conn:
        conn.execute('BEGIN')
        row=conn.execute('SELECT * FROM source_documents WHERE id=?',(int(document_id),)).fetchone()
        if not row or row['document_type']!='social_video_article':
            raise ValueError('请选择已生成的本地视频文章')
        row=dict(row)
        versions=[dict(v) for v in conn.execute('SELECT * FROM source_document_versions WHERE document_id=?',(int(document_id),))]
        schemas={name:conn.execute('SELECT sql FROM sqlite_master WHERE type=? AND name=?',('table',name)).fetchone()[0]
                 for name in ('source_documents','source_document_versions')}
        conn.rollback()
    metadata=json.loads(row['metadata_json'])
    root=Path(metadata['article_path']).resolve().parent
    base=(DATA_LAKE/'research'/'video_articles').resolve()
    if not root.is_relative_to(base):
        raise ValueError('文章文件不在本地视频文章目录')
    transcript=json.loads((root/'transcript.json').read_text(encoding='utf-8'))
    if paragraph_groups is not None:
        transcript['paragraph_groups']=paragraph_groups
    elif metadata.get('paragraph_groups'):
        # Original sentence IDs, not copied or rewritten article paragraphs.
        groups=metadata['paragraph_groups']
        if [i for group in groups for i in group]==list(range(1,len(transcript['segments'])+1)):
            transcript['paragraph_groups']=groups
    figures=accepted_figures(json.loads((root/'figures.json').read_text(encoding='utf-8')),root)
    generated_at=metadata.get('generated_at') or row['captured_at']
    presentation=dict(source_name=row['source_name'],published_at=row['published_at'],generated_at=generated_at)
    article=render_markdown(row['title'],row['source_url'],transcript,figures,**presentation)
    page=render_html(row['title'],row['source_url'],transcript,figures,**presentation)
    metadata.update(summary=transcript.get('summary',''),generated_at=generated_at,rendered_at=changed_at,
                    render_version=RENDER_VERSION,figures=figures,
                    paragraph_groups=transcript.get('paragraph_groups',[]),
                    paragraph_segments=[p['segment_ids'] for p in article_paragraphs(transcript)])
    content_hash=hashlib.sha256((row['title']+'\n'+article.strip()).encode()).hexdigest()
    metadata_json=json.dumps(metadata,ensure_ascii=False,sort_keys=True)
    snapshot=None
    with closing(connect()) as conn:
        updated=conn.execute('UPDATE source_documents SET body=?,content_hash=?,metadata_json=? WHERE id=? AND content_hash=? AND metadata_json=?',
                            (article.strip(),content_hash,metadata_json,int(document_id),row['content_hash'],row['metadata_json']))
        if updated.rowcount!=1:
            raise ValueError('文章已被其他任务修改，请读取最新版本后重试')
        conn.execute('INSERT INTO source_document_versions (document_id,captured_at,title,body,content_hash,metadata_json,raw_path) VALUES (?,?,?,?,?,?,?)',
                     (int(document_id),changed_at,row['title'],article.strip(),content_hash,metadata_json,row['raw_path']))
        conn.commit()
    for name,value in (('article.html',page),('article.md',article)):
        temporary=root/(name+'.render-tmp')
        temporary.write_text(value,encoding='utf-8')
        temporary.replace(root/name)
    return dict(document_id=int(document_id),figures=len(figures),paragraphs=len(article_paragraphs(transcript)),
                snapshot=str(snapshot),published_at=row['published_at'],captured_at=row['captured_at'],generated_at=generated_at)
