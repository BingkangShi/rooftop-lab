"""Application adapter for the backend's video-to-article data operator."""
import hashlib
import re
from urllib.parse import quote

from . import data_backend_client as backend


TASK_DEFAULTS = {'transcription_task': 'audio_transcribe', 'understanding_task': 'audio_understand', 'vision_task': 'chart_verify'}
STATUSES = {'queued': 'QUEUED', 'running': 'RUNNING', 'succeeded': 'COMPLETE', 'failed': 'FAILED',
            'timed_out': 'TIMED_OUT', 'interrupted': 'INTERRUPTED'}


def enabled():
    return backend.enabled()


def _inputs(bvid, tasks=None):
    if not isinstance(bvid, str) or not re.fullmatch(r'BV[0-9A-Za-z]{10}', bvid):
        raise ValueError('请填写有效的 B站 BV 号')
    tasks = tasks or {}
    if not isinstance(tasks, dict) or set(tasks) - set(TASK_DEFAULTS):
        raise ValueError('视频模型只接受转写、音频理解和图表核对的任务名称')
    result = {'bvid': bvid, **TASK_DEFAULTS, **tasks}
    if any(not isinstance(result[key], str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]{0,79}', result[key]) for key in TASK_DEFAULTS):
        raise ValueError('模型任务名称格式无效')
    return result


def _document_id(bvid):
    source = 'https://www.bilibili.com/video/' + bvid
    identity = hashlib.sha256(('bilibili\n' + source).encode()).hexdigest()
    return 10**12 + int(identity[:12], 16)


def _status(job):
    if not isinstance(job, dict) or job.get('operator') != 'bilibili.video_article':
        raise ValueError('未找到对应的视频转图文任务')
    ident = str(job.get('job_id', ''))
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', ident):
        raise ValueError('数据后端返回的任务编号无效')
    bvid = (job.get('input') or {}).get('bvid')
    _inputs(bvid)
    status = STATUSES.get(job.get('status'), 'UNKNOWN')
    result = {'job_id': ident, 'status': status, 'backend': 'data_backend', 'operator': job['operator'],
              'bvid': bvid, 'created_at': job.get('created_at'), 'started_at': job.get('started_at'),
              'finished_at': job.get('finished_at'), 'status_url': '/api/video-articles/jobs/' + ident,
              'record_count': job.get('record_count', 0)}
    if status == 'COMPLETE':
        doc_ids = [int(value.split(':', 1)[1]) for value in job.get('record_ids', [])
                   if isinstance(value, str) and re.fullmatch(r'source-document:[0-9]+', value)]
        document_id = doc_ids[0] if doc_ids else _document_id(bvid)
        result.update(document_id=document_id, article_url='/?view=reports&article=' + str(document_id))
    elif status in {'FAILED', 'TIMED_OUT', 'INTERRUPTED'}:
        code = str(job.get('error') or status)
        result['error'] = code if re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', code) else 'VIDEO_OPERATOR_FAILED'
    return result


def submit(bvid, *, tasks=None, request_key=None):
    inputs = _inputs(bvid, tasks)
    if request_key is None:
        # Ambiguous submissions and repeated clicks resolve to the same job.
        fingerprint = '\n'.join(inputs[key] for key in sorted(inputs))
        request_key = 'video-article-v1:' + hashlib.sha256(fingerprint.encode()).hexdigest()
    if not isinstance(request_key, str) or not re.fullmatch(r'[A-Za-z0-9:_.-]{1,160}', request_key):
        raise ValueError('任务幂等标识格式无效')
    job = backend.request('/v1/operator-jobs', body={'operator': 'bilibili.video_article', 'input': inputs,
                                                  'idempotency_key': request_key}, timeout=30)
    return _status(job)


def submit_from_payload(payload):
    allowed = {'bvid', 'request_key', 'use_api', *TASK_DEFAULTS}
    if not isinstance(payload, dict) or set(payload) - allowed:
        raise ValueError('视频任务只接受 BV 号、任务名称和幂等标识')
    if payload.get('use_api') is not True:
        raise ValueError('视频转换会调用模型，请明确启用 API')
    return submit(payload.get('bvid'), tasks={key: payload[key] for key in TASK_DEFAULTS if key in payload},
                  request_key=payload.get('request_key'))


def job_status(job_id):
    if not isinstance(job_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', job_id):
        raise ValueError('视频任务编号无效')
    return _status(backend.request('/v1/operator-jobs/' + quote(job_id, safe=''), timeout=30))
