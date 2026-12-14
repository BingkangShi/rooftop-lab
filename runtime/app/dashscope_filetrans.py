"""Non-streaming Filetrans tasks and explicit temporary uploads for diagnostics.

Protocol: https://help.aliyun.com/zh/model-studio/qwen-asr-api-reference
Temporary storage: https://help.aliyun.com/zh/model-studio/get-temporary-file-url
"""
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit, urlunsplit
import uuid

import requests

from . import model_router as router


def _oss_url(value):
    """Only Alibaba OSS receives upload policies or provides transcript files."""
    parts = urlsplit(value)
    if (parts.scheme not in ('http', 'https') or not parts.hostname
            or not parts.hostname.endswith('.aliyuncs.com')
            or '.oss-' not in parts.hostname or parts.username or parts.password
            or parts.port not in (None, 443) or parts.fragment):
        raise router.RouteError('INVALID_OSS_ENDPOINT')
    return urlunsplit(parts._replace(scheme='https'))


def _request(method, url, *, timeout=60, headers=None, **kwargs):
    started = time.monotonic()
    try:
        with requests.Session() as session:
            with session.request(method, url, headers=headers or {}, timeout=(10, timeout),
                                 allow_redirects=False, stream=True, **kwargs) as response:
                raw = bytearray()
                for block in response.iter_content(65536):
                    raw.extend(block)
                    if len(raw) > router.MAX_RESPONSE:
                        raise router.RouteError('RESPONSE_TOO_LARGE')
                    if time.monotonic() - started > timeout:
                        raise router.RouteError('TIMEOUT')
                try:
                    result = json.loads(raw) if raw else {}
                except ValueError:
                    if 200 <= response.status_code < 300:
                        raise router.RouteError('INVALID_JSON') from None
                    result = {}
                if not 200 <= response.status_code < 300:
                    raise router.provider_error(response.status_code, result,
                                                elapsed_seconds=time.monotonic() - started)
                # Never persist an upstream echo of an authentication header.
                bearer = (headers or {}).get('Authorization', '').removeprefix('Bearer ')
                if bearer and bearer.encode() in raw:
                    raise router.RouteError('CREDENTIAL_IN_RESPONSE')
                if raw and not isinstance(result, dict):
                    raise router.RouteError('INVALID_JSON')
                return result
    except requests.Timeout:
        raise router.RouteError('TIMEOUT') from None
    except requests.RequestException:
        raise router.RouteError('NETWORK_ERROR') from None


def _auth(row):
    key = router._key(row)
    if not key:
        raise router.RouteError('MISSING_CREDENTIAL')
    return {'Authorization': 'Bearer ' + key}


def upload_temporary(row, path):
    """Explicit diagnostic upload; expires after 48h, not a production store."""
    base = router._url(row['base_url'])
    host = urlsplit(base).hostname
    if not (host == 'dashscope.aliyuncs.com' or host.endswith('.maas.aliyuncs.com')):
        raise router.RouteError('TEMP_UPLOAD_REQUIRES_ALIBABA_ENDPOINT')
    path = Path(path)
    if path.suffix.lower() not in ('.wav', '.mp3', '.flac') or not 0 < path.stat().st_size <= 14_000_000:
        raise router.RouteError('INVALID_AUDIO_FILE')
    policy = _request('GET', base + '/uploads', headers=_auth(row),
                      params={'action': 'getPolicy', 'model': row['model']}).get('data', {})
    required = ('upload_host', 'upload_dir', 'oss_access_key_id', 'signature', 'policy',
                'x_oss_object_acl', 'x_oss_forbid_overwrite')
    if any(not isinstance(policy.get(k), str) or not policy[k] for k in required):
        raise router.RouteError('INVALID_UPLOAD_POLICY')
    if policy['x_oss_object_acl'] != 'private':
        raise router.RouteError('UPLOAD_MUST_BE_PRIVATE')
    host = _oss_url(policy['upload_host'])
    name = uuid.uuid4().hex + path.suffix.lower()
    object_key = policy['upload_dir'].rstrip('/') + '/' + name
    with path.open('rb') as audio:
        _request('POST', host, files=[
            ('OSSAccessKeyId', (None, policy['oss_access_key_id'])),
            ('Signature', (None, policy['signature'])), ('policy', (None, policy['policy'])),
            ('x-oss-object-acl', (None, 'private')),
            ('x-oss-forbid-overwrite', (None, policy['x_oss_forbid_overwrite'])),
            ('key', (None, object_key)), ('success_action_status', (None, '200')),
            ('file', (name, audio, 'application/octet-stream'))])
    return 'oss://' + object_key


def transcribe(row, file_url, *, checkpoint=None):
    """Submit once, poll that same task, and return its timestamped JSON."""
    base = router._url(row['base_url'])
    parsed = urlsplit(file_url)
    if parsed.scheme not in ('https', 'oss') or not parsed.netloc or parsed.username or parsed.password:
        raise router.RouteError('INVALID_AUDIO_URL')
    auth = _auth(row)
    deadline = time.monotonic() + row['timeout_seconds']
    submitted = _request('POST', base + '/services/audio/asr/transcription',
        timeout=row['timeout_seconds'], headers={**auth, 'X-DashScope-Async': 'enable',
        'X-DashScope-OssResourceResolve': 'enable'}, json={
            'model': row['model'], 'input': {'file_url': file_url},
            'parameters': {'channel_id': [0], 'enable_itn': False, 'enable_words': True}})
    task_id = submitted.get('output', {}).get('task_id', '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,100}', task_id):
        raise router.provider_error(None, submitted)
    # Record task identity before polling, so interruption never looks like no submission.
    if checkpoint:
        checkpoint({'task_id': task_id, 'status': 'SUBMITTED'})
    result = submitted
    while result.get('output', {}).get('task_status') in ('PENDING', 'RUNNING'):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise router.RouteStopped('ASR_TASK_PENDING')
        time.sleep(min(2, remaining))
        try:
            result = _request('GET', base + '/tasks/' + task_id,
                              headers=auth, timeout=max(1, deadline - time.monotonic()))
        except router.RateLimitError as exc:
            # A polling 429 must never resubmit an already accepted paid task.
            delay = max(0, 61 - (exc.elapsed_seconds or 0))
            if time.monotonic() + delay >= deadline:
                raise router.RouteStopped('ASR_TASK_PENDING') from None
            time.sleep(delay)
    output = result.get('output', {})
    if output.get('task_status') != 'SUCCEEDED':
        code = output.get('code', 'ASR_TASK_FAILED')
        raise router.RouteError(code if re.fullmatch(r'[A-Z_0-9]+', str(code)) else 'ASR_TASK_FAILED')
    url = _oss_url(output.get('result', {}).get('transcription_url', ''))
    transcript = _request('GET', url, timeout=max(1, deadline - time.monotonic()))
    # Signed storage URLs and policies must not enter raw-response artifacts.
    transcript.pop('file_url', None)
    if not transcript.get('transcripts'):
        raise router.RouteError('EMPTY_TRANSCRIPT')
    if checkpoint:
        checkpoint({'task_id': task_id, 'status': 'SUCCEEDED'})
    return {'content': json.dumps(transcript, ensure_ascii=False),
            'usage': result.get('usage', {}), 'task_id': task_id}
