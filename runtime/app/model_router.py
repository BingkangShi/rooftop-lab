"""Explicit task routes; credentials stay in the backend config directory."""
from contextlib import closing
from datetime import datetime, timezone
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlsplit, quote
import uuid

from . import models

CONFIG_PATH = Path(os.environ.get('ARGUS_MODEL_ROUTES', str(models.DEFAULT_CONFIG.with_name('rooftop_model_routes.json'))))
CATEGORIES = {'llm':'LLM', 'vlm':'VLM', 'video':'视频理解模型', 'speech':'语音模型'}
TASKS = {
    'chat': ('Agent Chat', 'llm'), 'research_plan': ('研究任务规划', 'llm'),
    'event_role': ('事件图 · 角色推演', 'llm'), 'event_report': ('事件图 · ReportAgent', 'llm'),
    'chart_verify': ('视频图表与讲解核对', 'vlm'),
    'video_understand': ('视频内容理解', 'video'), 'audio_transcribe': ('音频理解与时间戳', 'speech'),
    'audio_understand': ('音频语义与图表片段定位', 'speech'),
}
STYLES = {'chat_completions', 'responses', 'gemini', 'audio_transcriptions', 'qwen_asr', 'dashscope_asr_async'}
_lock = threading.RLock()
MAX_RESPONSE = 2_000_000
RATE_WINDOW_SECONDS = 61.0
MAX_RATE_RETRIES = 3
TASK_DEADLINE_SECONDS = 600
VIDEO_TASKS = ('audio_transcribe', 'audio_understand', 'video_understand', 'chart_verify')


class RouteError(ValueError):
    def __init__(self, message, attempts=None):
        super().__init__(message)
        self.attempts = attempts or []


class RateLimitError(RouteError):
    def __init__(self, code='RATE_LIMIT', *, elapsed_seconds=None):
        super().__init__(code)
        self.elapsed_seconds = elapsed_seconds


class RouteStopped(RouteError):
    """A cancellation/deadline must not advance to another paid model."""


def _read():
    if not CONFIG_PATH.exists():
        return {'models': [], 'routes': {key: [] for key in TASKS}}
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding='utf-8-sig'))
        if isinstance(raw, dict) and isinstance(raw.get('routes'), dict):
            raw = {**raw, 'routes': {k: v for k, v in raw['routes'].items() if k in TASKS or not str(k).startswith('creator_')}}
        return validate(raw)
    except (OSError, ValueError, TypeError, KeyError):
        raise RouteError('模型路由配置无法读取，请检查数据后端 config 配置文件') from None


def _revision(config):
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def _url(value):
    try:
        p = urlsplit(value)
        local = p.hostname in ('localhost', '127.0.0.1', '::1')
        if (not p.hostname or p.username or p.password or p.query or p.fragment
                or p.scheme not in ('http', 'https') or (p.scheme == 'http' and not local)):
            raise ValueError()
        _ = p.port
    except (ValueError, TypeError):
        raise RouteError('API 地址须为 HTTPS；本机服务可使用 loopback HTTP，不得把密钥写进地址') from None
    return value.rstrip('/')


def validate(payload):
    entries = payload.get('models'); routes = payload.get('routes')
    if not isinstance(entries, list) or len(entries) > 64 or not isinstance(routes, dict):
        raise RouteError('模型列表或任务路由格式无效')
    output = []; ids = set()
    for row in entries:
        if not isinstance(row, dict) or any(k in row for k in ('api_key', 'key', 'token')):
            raise RouteError('密钥请放在数据后端 config 凭据文件中，路由只保存凭据引用')
        ident = row.get('id', '')
        if not isinstance(ident, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', ident) or ident in ids:
            raise RouteError('模型编号需要唯一的英文字母、数字或短横线')
        ids.add(ident)
        if row.get('category') not in CATEGORIES or row.get('api_style') not in STYLES:
            raise RouteError('请选择模型类型和 API 协议')
        if row['api_style'] in ('audio_transcriptions', 'qwen_asr', 'dashscope_asr_async') and row['category'] != 'speech':
            raise RouteError('转写接口只能用于语音模型')
        if (row['api_style'] == 'responses' and row['category'] not in ('llm', 'vlm')
                and not str(row.get('model', '')).startswith('qwen3.8-omni-flash')):
            raise RouteError('Responses 音视频输入当前适配 Qwen3.8 Omni；其他模型请选择对应协议')
        item = {k: row.get(k, '') for k in ('id', 'label', 'category', 'api_style', 'model', 'credential_model', 'key_env')}
        if any(not isinstance(v, str) or len(v) > 200 or '\n' in v or '\r' in v for v in item.values()):
            raise RouteError('模型字段须为 200 字以内的单行文本')
        if not item['label'].strip() or not item['model'].strip():
            raise RouteError('模型名称和 API Model ID 不能为空')
        if item['key_env'] and not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,99}', item['key_env']):
            raise RouteError('密钥环境变量名称无效')
        item['base_url'] = _url(row.get('base_url', ''))
        if row.get('stream', False) is not False:
            raise RouteError('固定工作流使用非流式输出，stream 必须为 false')
        item['stream'] = False
        for key, default, low, high in [('timeout_seconds', 120, 5, 300), ('max_output_tokens', 131072, 256, 393216)]:
            value = row.get(key, default)
            if type(value) is not int or not low <= value <= high:
                raise RouteError(f'{key} 超出范围 {low}–{high}')
            item[key] = value
        for key, high in [('rpm', 1000000), ('tpm', 2000000000)]:
            value = row.get(key)
            # Keep legacy 0/blank readable; persist one representation for no local cap.
            if value is None or value == '' or (type(value) is int and value == 0):
                value = None
            elif type(value) is not int or not 1 <= value <= high:
                raise RouteError(f'{key.upper()} 须为 1–{high} 的整数或 null；null 表示不设本地上限')
            item[key] = value
        output.append(item)
    by_id = {r['id']: r for r in output}
    clean_routes = {}
    if set(routes) - set(TASKS):
        raise RouteError('存在未知任务')
    for task, (_, category) in TASKS.items():
        chain = routes.get(task, [])
        if not isinstance(chain, list) or any(not isinstance(k, str) for k in chain) or len(chain) > 8 or len(set(chain)) != len(chain):
            raise RouteError('每项任务最多 8 个模型，且不能重复')
        if any(k not in by_id or by_id[k]['category'] != category for k in chain):
            raise RouteError('任务列表中存在未定义或类型不匹配的模型')
        if task == 'audio_understand' and any(by_id[k]['api_style'] in ('audio_transcriptions', 'qwen_asr', 'dashscope_asr_async') for k in chain):
            raise RouteError('音频语义任务需要音频理解模型，不能使用纯转写接口')
        clean_routes[task] = chain
    return {'models': output, 'routes': clean_routes}


def _key(row):
    if row.get('key_env'):
        return models._key({'api_key': os.environ.get(row['key_env'])})
    if row.get('credential_model'):
        try:
            return models._key(models.credential_for(row['credential_model']))
        except KeyError:
            return None
    return None


def status():
    from .data_backend_client import BackendError, remote_models, model_catalog
    remote_err = None
    if remote_models():
        try:
            catalog = model_catalog()
            return {**catalog, 'remote': True, 'read_only': True, 'categories': CATEGORIES,
                    'tasks': {k: {'label': v[0], 'category': v[1]} for k, v in TASKS.items()}}
        except (BackendError, OSError) as exc:
            remote_err = str(exc)
    config = _read()
    credentials = [{'model': str(r.get('model', '')), 'configured': bool(models._key(r))}
                   for r in models._items() if r.get('model')]
    res = {**config, 'revision': _revision(config), 'config_path': str(CONFIG_PATH),
           'credential_path': str(models.DEFAULT_CONFIG), 'credentials': credentials,
           'video_tasks': list(VIDEO_TASKS),
           'retry_policy': {'rate_window_seconds': RATE_WINDOW_SECONDS, 'max_rate_retries': MAX_RATE_RETRIES,
                            'task_deadline_seconds': TASK_DEADLINE_SECONDS},
           'categories': CATEGORIES, 'tasks': {k: {'label': v[0], 'category': v[1]} for k, v in TASKS.items()},
           'credential_status': {r['id']: bool(_key(r)) or urlsplit(r['base_url']).hostname in ('localhost', '127.0.0.1', '::1') for r in config['models']}}
    if remote_err is not None:
        res.update({'remote': True, 'remote_offline': True, 'read_only': True, 'remote_error': remote_err})
    return res


def save(payload):
    from .data_backend_client import remote_models
    if remote_models():
        raise RouteError('模型供应商配置由独立数据后端管理')
    clean = validate(payload)
    with _lock:
        if payload.get('revision') != _revision(_read()):
            raise RouteError('配置已更新，请重新载入后保存')
        # This file contains endpoint metadata only. Existing credential JSON is never rewritten.
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_PATH.with_name(CONFIG_PATH.name + '.' + uuid.uuid4().hex + '.tmp')
        try:
            tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding='utf-8')
            os.replace(tmp, CONFIG_PATH)
        finally:
            tmp.unlink(missing_ok=True)
    return status()


def chain(task):
    if task not in TASKS:
        raise RouteError('未知模型任务')
    from .data_backend_client import BackendError, remote_models, model_catalog
    if remote_models():
        try:
            config = model_catalog()
            by_id = {r['id']: r for r in config.get('models', [])}
            return [dict(by_id[k], _remote=True, _task=task) for k in config.get('routes', {}).get(task, []) if k in by_id]
        except BackendError:
            return []
    config = _read(); by_id = {r['id']: r for r in config['models']}
    return [by_id[k] for k in config['routes'][task]]


def _audit(task, attempts, success):
    with closing(_rate_connect()) as db, db:
        db.execute('''CREATE TABLE IF NOT EXISTS model_route_calls(
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, task TEXT NOT NULL,
            success INTEGER NOT NULL, attempts_json TEXT NOT NULL)''')
        db.execute('INSERT INTO model_route_calls VALUES(?,?,?,?,?)',
                   (uuid.uuid4().hex, datetime.now(timezone.utc).isoformat(), task, int(success), json.dumps(attempts)))


def _rate_connect():
    from .db import DB_PATH, connect
    # Library/CLI entry points may run before the web service initializes the lake.
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return connect()


def _rate_identity(row):
    # Same endpoint/model/key shares one window across task names and route aliases.
    endpoint = row['base_url'].rstrip('/')
    if endpoint in ('https://api.deepseek.com', 'https://api.deepseek.com/v1'):
        endpoint = 'https://api.deepseek.com'
    model = 'deepseek-flash' if row['model'] in models.CHAT_ALIASES else row['model']
    material = '\n'.join((endpoint, model, _key(row) or row.get('credential_model', '') or row.get('key_env', '')))
    return hashlib.sha256(material.encode()).hexdigest()


def _reserve_rate_slot(row, estimated_tokens, *, now=None):
    rpm, tpm = row.get('rpm', 0), row.get('tpm', 0)
    if tpm and estimated_tokens > tpm:
        raise RouteStopped('REQUEST_EXCEEDS_CONFIGURED_TPM')
    now = time.time() if now is None else now
    identity = _rate_identity(row)
    with closing(_rate_connect()) as db:
        db.execute('''CREATE TABLE IF NOT EXISTS model_rate_reservations(
            request_id TEXT PRIMARY KEY, model_key TEXT NOT NULL, started_at REAL NOT NULL,
            tokens INTEGER NOT NULL)''')
        db.execute('CREATE INDEX IF NOT EXISTS model_rate_window ON model_rate_reservations(model_key,started_at)')
        db.execute('CREATE TABLE IF NOT EXISTS model_rate_cooldowns(model_key TEXT PRIMARY KEY,until_at REAL NOT NULL)')
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM model_rate_reservations WHERE started_at<=?', (now - RATE_WINDOW_SECONDS,))
        db.execute('DELETE FROM model_rate_cooldowns WHERE until_at<=?', (now,))
        cooldown = db.execute('SELECT until_at FROM model_rate_cooldowns WHERE model_key=?', (identity,)).fetchone()
        if cooldown and cooldown[0] > now:
            db.commit()
            return None, cooldown[0] - now
        active = db.execute('SELECT started_at,tokens FROM model_rate_reservations WHERE model_key=? ORDER BY started_at', (identity,)).fetchall()
        remaining_count, remaining_tokens = len(active), sum(r[1] for r in active)
        wait = 0.0
        for started_at, tokens in active:
            if (not rpm or remaining_count < rpm) and (not tpm or remaining_tokens + estimated_tokens <= tpm):
                break
            wait = max(wait, started_at + RATE_WINDOW_SECONDS - now)
            remaining_count -= 1
            remaining_tokens -= tokens
        if wait > 0:
            db.commit()
            return None, wait
        request_id = uuid.uuid4().hex
        db.execute('INSERT INTO model_rate_reservations VALUES(?,?,?,?)', (request_id, identity, now, estimated_tokens))
        db.commit()
    return request_id, 0.0


def _share_cooldown(row, seconds, *, now=None):
    until = (time.time() if now is None else now) + max(0, seconds)
    with closing(_rate_connect()) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS model_rate_cooldowns(model_key TEXT PRIMARY KEY,until_at REAL NOT NULL)')
        db.execute('''INSERT INTO model_rate_cooldowns VALUES(?,?) ON CONFLICT(model_key)
                      DO UPDATE SET until_at=MAX(until_at,excluded.until_at)''', (_rate_identity(row), until))


def _settle_rate_slot(request_id, result):
    if not request_id:
        return
    usage = result.get('usage') or result.get('accounting', {}).get('provider_usage') or {}
    if not isinstance(usage, dict):
        return
    count = usage.get('total_tokens', usage.get('totalTokenCount'))
    if not isinstance(count, (int, float)) or isinstance(count, bool) or not math.isfinite(count) or count < 0:
        return
    with closing(_rate_connect()) as db, db:
        # Keep the initial reservation when the provider bills by max output rather than actual output.
        db.execute('UPDATE model_rate_reservations SET tokens=MAX(tokens,?) WHERE request_id=?', (math.ceil(count), request_id))


def _wait(seconds, deadline, cancel_event=None):
    seconds = max(0.0, seconds)
    if time.monotonic() + seconds >= deadline:
        raise RouteStopped('RATE_LIMIT_DEADLINE')
    target = time.monotonic() + seconds
    while time.monotonic() < target:
        if cancel_event and cancel_event.is_set():
            raise RouteStopped('CANCELLED')
        delay = min(1.0, target - time.monotonic())
        if cancel_event:
            cancel_event.wait(delay)
        else:
            time.sleep(delay)


def provider_error(status_code, body, *, elapsed_seconds=None):
    """Classify privately; no provider text or key reaches the UI or audit log."""
    data = body if isinstance(body, dict) else {}
    text = json.dumps(data, ensure_ascii=False).lower()[:16000]
    hard_quota = ('insufficient_quota', 'billing', 'insufficient balance', 'credit balance',
                  'quota exhausted', 'daily quota', 'monthly quota', 'payment required', '余额不足', '欠费')
    if any(term in text for term in hard_quota):
        return RouteError('QUOTA_EXHAUSTED')
    rate_terms = ('rate_limit', 'ratelimit', 'rate limit', 'too many requests', 'per minute',
                  'tokens per min', 'requests per min', 'tpm', 'rpm', '每分钟', '限流')
    if status_code == 429 or any(term in text for term in rate_terms):
        code = 'TPM_LIMIT' if any(term in text for term in ('token', 'tpm')) else 'RPM_LIMIT' if any(term in text for term in ('request', 'rpm')) else 'RATE_LIMIT'
        return RateLimitError(code, elapsed_seconds=elapsed_seconds)
    return RouteError('HTTP_' + str(status_code) if status_code else 'PROVIDER_ERROR')


def execute(task, invoke, *, validator=None, estimated_input_tokens=4096, cancel_event=None,
            deadline_seconds=TASK_DEADLINE_SECONDS, pinned_model=None):
    if task not in TASKS:
        raise RouteError('未知模型任务')
    routes = validate({'models': [pinned_model], 'routes': {}})['models'] if pinned_model else chain(task)
    if not routes:
        raise RouteError('请先在“设置 → 模型路由”配置' + TASKS[task][0])
    if routes[0].get('_remote'):
        if cancel_event and cancel_event.is_set():
            raise RouteStopped('CANCELLED')
        # The gateway alone owns provider failover and shared RPM/TPM reservations.
        result = invoke(routes[0])
        if cancel_event and cancel_event.is_set():
            raise RouteStopped('CANCELLED')
        if validator:
            result['validated'] = validator(result)
        return {**result, 'route_id': result.get('model_id', routes[0]['id'])}
    attempts = []; deadline = time.monotonic() + max(1, min(TASK_DEADLINE_SECONDS, deadline_seconds))
    for row in routes:
        retries = 0
        while True:
            started = time.monotonic(); result = None
            try:
                if cancel_event and cancel_event.is_set():
                    raise RouteStopped('CANCELLED')
                if started >= deadline:
                    raise RouteStopped('TASK_DEADLINE')
                estimate = estimated_input_tokens(row) if callable(estimated_input_tokens) else estimated_input_tokens
                estimate = max(0, int(estimate)) + row['max_output_tokens']
                while True:
                    reservation, wait = _reserve_rate_slot(row, estimate)
                    if not wait:
                        break
                    _wait(wait, deadline, cancel_event)
                request_started = time.monotonic()
                limited_row = dict(row, timeout_seconds=min(row['timeout_seconds'], max(1, deadline - request_started)))
                result = invoke(limited_row)
                if cancel_event and cancel_event.is_set():
                    raise RouteStopped('CANCELLED')
                if time.monotonic() >= deadline:
                    raise RouteStopped('TASK_DEADLINE')
                _settle_rate_slot(reservation, result)
                if validator:
                    result['validated'] = validator(result)
                attempts.append({'route_id': row['id'], 'model': row['model'], 'status': 'SUCCESS',
                                 'elapsed_ms': round((time.monotonic() - started) * 1000)})
                _audit(task, attempts, True)
                return {**result, 'route_id': row['id'], 'model': row['model'], 'attempts': attempts}
            except RouteStopped as exc:
                attempts.append({'route_id': row['id'], 'model': row['model'], 'status': str(exc)})
                _audit(task, attempts, False)
                raise RouteError('模型任务已停止：' + str(exc), attempts) from None
            except Exception as exc:
                from .llm_budget import BudgetError
                if isinstance(exc, BudgetError):
                    attempts.append({'route_id': row['id'], 'model': row['model'], 'status': 'BUDGET_STOPPED'})
                    _audit(task, attempts, False)
                    raise
                code = str(exc) if isinstance(exc, RouteError) and re.fullmatch(r'[A-Z_0-9]+', str(exc)) else 'REQUEST_FAILED'
                attempt = {'route_id': row['id'], 'model': row['model'], 'status': code,
                           'elapsed_ms': round((time.monotonic() - started) * 1000)}
                attempts.append(attempt)
                if isinstance(exc, RateLimitError) or code == 'HTTP_429':
                    elapsed = exc.elapsed_seconds if isinstance(exc, RateLimitError) else None
                    elapsed = time.monotonic() - request_started if elapsed is None else elapsed
                    wait = max(0, RATE_WINDOW_SECONDS - elapsed)
                    _share_cooldown(row, wait)
                    attempt['retry_after_seconds'] = round(wait, 3)
                    if retries >= MAX_RATE_RETRIES:
                        _audit(task, attempts, False)
                        raise RouteError('模型仍受 RPM/TPM 限流，已停止本任务；未切换模型', attempts) from None
                    try:
                        _wait(wait, deadline, cancel_event)
                    except RouteStopped as stopped:
                        _audit(task, attempts, False)
                        raise RouteError('模型任务已停止：' + str(stopped), attempts) from None
                    retries += 1
                    continue
                break
    _audit(task, attempts, False)
    raise RouteError('所有候选模型均调用失败：' + '；'.join(a['route_id'] + ' ' + a['status'] for a in attempts), attempts)


def _post(row, suffix, body, *, files=None, headers=None):
    import requests
    key = _key(row); host = urlsplit(row['base_url']).hostname
    local = host in ('localhost', '127.0.0.1', '::1')
    if not key and not local:
        raise RouteError('MISSING_CREDENTIAL')
    auth = ({'x-goog-api-key': key} if row['api_style'] == 'gemini' else {'Authorization': 'Bearer ' + key}) if key else {}
    started = time.monotonic()
    with requests.Session() as session:
        if local:
            session.trust_env = False
        try:
            with session.post(row['base_url'] + suffix, headers={**auth, **(headers or {})},
                              **({'data': body, 'files': files} if files else {'json': body}),
                              # Transport chunking bounds response size; the API payload requests stream=False.
                              timeout=(10, row['timeout_seconds']), stream=True, allow_redirects=False) as response:
                if not 200 <= response.status_code < 300:
                    error_raw = bytearray()
                    for chunk in response.iter_content(4096):
                        error_raw.extend(chunk)
                        if len(error_raw) >= 16000 or time.monotonic() - started > row['timeout_seconds']:
                            break
                    try:
                        error_body = json.loads(error_raw)
                    except (ValueError, TypeError):
                        error_body = {}
                    raise provider_error(response.status_code, error_body, elapsed_seconds=time.monotonic() - started)
                raw = bytearray()
                for chunk in response.iter_content(65536):
                    if time.monotonic() - started > row['timeout_seconds']:
                        raise RouteError('TIMEOUT')
                    raw.extend(chunk)
                    if len(raw) > MAX_RESPONSE:
                        raise RouteError('RESPONSE_TOO_LARGE')
        except requests.Timeout:
            raise RouteError('TIMEOUT') from None
        except requests.RequestException:
            raise RouteError('NETWORK_ERROR') from None
    if key and key.encode() in raw:
        raise RouteError('CREDENTIAL_IN_RESPONSE')
    try:
        return json.loads(raw)
    except ValueError:
        raise RouteError('INVALID_JSON') from None


def completion(row, messages, *, media=None):
    """Send bounded local media, or a caller-supplied video URL, without streaming output."""
    if row.get('_remote'):
        from .data_backend_client import invoke, BackendError
        packed = dict(media) if media else None
        if packed and packed.get('path'):
            path = Path(packed.pop('path'))
            if path.stat().st_size > 14_000_000:
                raise RouteError('MEDIA_TOO_LARGE')
            packed['data'] = base64.b64encode(path.read_bytes()).decode()
        kind = {'llm': 'llm', 'vlm': 'vlm', 'video': 'omni', 'speech': 'asr'}[row['category']]
        if row['_task'] == 'audio_understand':
            kind = 'omni'
        try:
            return invoke(row['_task'], messages, task_kind=kind, model=row.get('model'), media=packed,
                          max_output_tokens=row.get('max_output_tokens'))
        except BackendError as exc:
            raise RouteError(str(exc)) from None
    style = row['api_style']; content = None
    if style == 'dashscope_asr_async':
        if not media or media.get('kind') != 'audio' or not media.get('url'):
            raise RouteError('ASR_REQUIRES_UPLOADED_AUDIO_URL')
        from .dashscope_filetrans import transcribe
        return transcribe(row, media['url'])
    if media and not media.get('url'):
        if Path(media['path']).stat().st_size > 14_000_000:
            raise RouteError('MEDIA_TOO_LARGE')
        raw = Path(media['path']).read_bytes()
        if len(raw) > 18_000_000:
            raise RouteError('MEDIA_TOO_LARGE')
        content = base64.b64encode(raw).decode()
    if style == 'gemini':
        parts = [{'text': '\n'.join(m['role'] + ': ' + m['content'] for m in messages)}]
        if media:
            parts.append({'inline_data': {'mime_type': media['mime'], 'data': content}})
        result = _post(row, '/models/' + quote(row['model'], safe='') + ':generateContent',
                       {'contents': [{'role': 'user', 'parts': parts}], 'generationConfig': {'maxOutputTokens': row['max_output_tokens']}})
        try:
            answer = ''.join(p.get('text', '') for p in result['candidates'][0]['content']['parts'] if not p.get('thought'))
        except (KeyError, IndexError, TypeError):
            raise RouteError('INVALID_RESPONSE') from None
        usage = result.get('usageMetadata', {})
    elif style == 'responses':
        inputs = [dict(m) for m in messages]
        if media:
            if not inputs or inputs[-1]['role'] != 'user':
                raise RouteError('MEDIA_REQUIRES_USER_MESSAGE')
            kind = media['kind']
            if kind == 'image' and content is not None:
                block = {'type': 'input_image', 'image_url': 'data:' + media['mime'] + ';base64,' + content}
            elif kind == 'audio' and content is not None and row['model'].startswith('qwen3.8-omni-flash'):
                audio_format = {'audio/wav': 'wav', 'audio/mpeg': 'mp3', 'audio/flac': 'flac'}.get(media['mime'])
                if not audio_format:
                    raise RouteError('UNSUPPORTED_AUDIO_FORMAT')
                block = {'type': 'input_audio', 'data': 'data:' + media['mime'] + ';base64,' + content,
                         'format': audio_format}
            elif kind == 'video' and row['model'].startswith('qwen3.8-omni-flash'):
                # Responses documents video URLs, not Base64 video. The caller must supply an uploaded clip.
                value = media.get('url', '')
                try:
                    parsed = urlsplit(value)
                    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
                        raise ValueError()
                except (ValueError, TypeError):
                    raise RouteError('VIDEO_PUBLIC_URL_REQUIRED') from None
                block = {'type': 'input_video', 'video_url': value}
            else:
                raise RouteError('UNSUPPORTED_RESPONSES_MEDIA')
            inputs[-1]['content'] = [{'type': 'input_text', 'text': messages[-1]['content']}, block]
        result = _post(row, '/responses', {'model': row['model'], 'input': inputs,
                                        'max_output_tokens': row['max_output_tokens'], 'store': False, 'stream': False})
        if result.get('status') in ('incomplete', 'failed', 'cancelled', 'queued', 'in_progress'):
            raise RouteError('INCOMPLETE_RESPONSE')
        answer = ''.join(p.get('text', '') for item in result.get('output', []) if item.get('type') == 'message'
                         for p in item.get('content', []) if p.get('type') == 'output_text')
        usage = result.get('usage', {})
    elif style == 'qwen_asr':
        if not media or media['kind'] != 'audio':
            raise RouteError('AUDIO_REQUIRED')
        result = _post(row, '/services/aigc/multimodal-generation/generation',
                       {'model': row['model'], 'input': {'messages': [{'role': 'user', 'content': [
                           {'type': 'input_audio', 'input_audio': {'data': 'data:' + media['mime'] + ';base64,' + content}}]}]},
                        'parameters': {'format': 'wav', 'speaker_diarization_enabled': True}},
                       headers={'X-DashScope-SSE': 'disable'})
        if result.get('code'):
            raise provider_error(None, result)
        try:
            sentences = result['output']['sentences']
            if not sentences or any(s.get('sentence_end') is not True for s in sentences):
                raise RouteError('UNFINISHED_TRANSCRIPT')
            if any(w.get('fixed') is not True for s in sentences for w in s.get('words', [])):
                raise RouteError('UNFINISHED_TIMESTAMPS')
            transcript = {'segments': [{'start': s['begin_time']/1000, 'end': s['end_time']/1000,
                                        'text': s['text']} for s in sentences]}
        except (KeyError, TypeError):
            raise RouteError('INVALID_RESPONSE_SCHEMA') from None
        answer = json.dumps(transcript, ensure_ascii=False); usage = result.get('usage', {})
    elif style == 'audio_transcriptions':
        if not media or media['kind'] != 'audio':
            raise RouteError('AUDIO_REQUIRED')
        with Path(media['path']).open('rb') as file:
            result = _post(row, '/audio/transcriptions', {'model': row['model'], 'response_format': 'verbose_json'},
                           files={'file': (Path(media['path']).name, file, media['mime'])})
        answer = json.dumps(result, ensure_ascii=False); usage = result.get('usage', {})
    else:
        body = {'model': row['model'], 'messages': [dict(m) for m in messages], 'stream': False,
                'max_tokens': row['max_output_tokens']}
        if media:
            kind = media['kind']
            block = ({'type': 'image_url', 'image_url': {'url': 'data:' + media['mime'] + ';base64,' + content}} if kind == 'image' else
                     {'type': 'input_audio', 'input_audio': {'data': content, 'format': 'wav'}} if kind == 'audio' else
                     {'type': 'video_url', 'video_url': {'url': 'data:' + media['mime'] + ';base64,' + content}})
            if kind == 'audio' and row['model'].startswith('qwen'):
                block['input_audio']['data'] = 'data:' + media['mime'] + ';base64,' + content
            body['messages'][-1]['content'] = [{'type': 'text', 'text': messages[-1]['content']}, block]
            if kind == 'audio':
                body['modalities'] = ['text']
        result = _post(row, '/chat/completions', body)
        try:
            answer = result['choices'][0]['message']['content']
        except (KeyError, IndexError, TypeError):
            raise RouteError('INVALID_RESPONSE') from None
        usage = result.get('usage', {})
    if not isinstance(answer, str) or not answer.strip():
        raise RouteError('EMPTY_RESPONSE')
    return {'content': answer.strip(), 'usage': usage}


def json_content(result):
    text = result['content'].strip()
    if text.startswith('```') and text.endswith('```'):
        text = text.split('\n', 1)[1].rsplit('```', 1)[0]
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        raise RouteError('INVALID_RESPONSE_SCHEMA') from None
