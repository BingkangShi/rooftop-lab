"""Opt-in SMTP + Official Low-Latency Feishu & WeChat/WeCom notification worker with
two-way '收到' reply confirmation & position-update gating.

Secrets are DPAPI / local-key encrypted outside the repository.
Default fresh install has ZERO bound notification channels.
"""
from __future__ import annotations
import base64
import ctypes
import email
import email.policy
import email.utils
import hashlib
import hmac
import imaplib
import json
import os
import re
import smtplib
import ssl
import threading
import time
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from .db import connect, ROOT

LOCK = threading.Lock()
DEFAULTS = dict(host='smtp.163.com', port=465, security='SSL', user='', recipient='', enabled=False)
CHANNEL_DEFAULTS = dict(
    feishu_enabled=False,
    feishu_mode='webhook',
    feishu_webhook='',
    feishu_app_id='',
    feishu_chat_id='',
    wechat_enabled=False,
    wechat_mode='wxpusher',
    wechat_webhook='',
    wechat_corpid='',
    wechat_agentid='',
    wechat_touser='@all',
    imap_enabled=True,
    imap_host='',
    imap_port=993,
    confirm_poll_interval_sec=15,
)
_POLLER_STATE = {'last_poll_at': None, 'last_poll_error': None}

_ACTION_LABELS = {
    'BUY': '【买入】',
    'SELL': '【卖出】',
    'REBALANCE': '【调仓】',
}

CN_TZ = timezone(timedelta(hours=8))

_NEGATION_PATTERNS = (
    '未收到',
    '没收到',
    '没有收到',
    '尚未收到',
    '不收到',
    '不接受',
    '不调仓',
    '不执行',
    '不操作',
    '不买',
    '不卖',
    '取消',
    '放弃',
    '忽略',
    '拒绝',
    '暂不',
    '先不',
)

_REJECT_PATTERNS = (
    '不接受调仓内容',
    '不接受本次调仓',
    '不接受调仓',
    '不接受',
    '拒绝调仓',
    '放弃调仓',
    '今日不调仓',
)

_REJECT_NEGATIONS = (
    '并不是不接受',
    '并非不接受',
    '不是不接受',
    '没有不接受',
    '并不是拒绝',
    '并非拒绝',
    '不是拒绝',
    '并不是放弃',
    '并非放弃',
    '不是放弃',
)

_QUOTE_STOP_RE = re.compile(
    r'^\s*(?:'
    r'-{2,}\s*(?:Original Message|原始邮件|Forwarded message|转发邮件)\s*-{2,}\s*$'
    r'|_{5,}\s*$'
    r'|On\s+.+wrote:\s*$'
    r'|在\s*.+写道[:：]\s*$'
    r'|(?:From|发件人|寄件人|Sent|发送时间|Date|日期)\s*[:：]'
    r'|Begin forwarded message:'
    r')',
    re.IGNORECASE,
)

_ALERT_SELF_MARKER_RE = re.compile(
    r'(?:\[RoofTop Lab\s*·\s*交易提醒\]|\[(?:3|30)分钟未确认重发\s*#\d+\])'
)

_OUTBOUND_TEMPLATE_LINE_RE = re.compile(
    r'(?:'
    r'请在完成操作后直接回复「收到」'
    r'|请直接回复「收到」'
    r'|请直接回复「不接受调仓内容」'
    r'|请直接回复「不接受」'
    r'|回复「不接受」'
    r'|回复「收到」或「yes'
    r'|回复「不接受」或「no'
    r'|如不接受本次调仓'
    r'|今日持仓将保持不变'
    r'|在下一交易日继续按策略运行判断'
    r'|客户端读取到?您的?「收到」后才会同步更新盯盘仓位'
    r'|客户端读取后才会同步更新盯盘仓位'
    r'|回复「收到」后自动同步'
    r'|^\s*操作方向：【(?:买入|卖出|调仓)】'
    r'|^\s*关联盯盘策略：'
    r'|^\s*调仓明细：\s*$'
    r'|^\s*-\s*【(?:买入|卖出|调仓)】'
    r'|^\s*标的：.+（.+）\s*$'
    r'|^\s*参考价\s*×\s*数量：'
    r'|^\s*触发原因：'
    r'|^\s*确认编号：TR-[A-Z0-9]{6}'
    r')'
)

_CONFIRM_ID_RE = re.compile(r'\b(TR-[A-Z0-9]{6})\b', re.IGNORECASE)


def now():
    return datetime.now(timezone.utc)


def _parse_iso_utc(value) -> datetime | None:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not value:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def config_path():
    if os.environ.get('ARGUS_SMTP_CONFIG'):
        path = Path(os.environ['ARGUS_SMTP_CONFIG']).resolve()
    else:
        from . import platform_adapter
        try:
            base = platform_adapter.user_data_dir('RoofTopInvestment')
        except NotImplementedError:
            base = Path.home() / '.rooftop_runtime'
        path = (base / 'private' / 'smtp.json').resolve()
    if path.is_relative_to(ROOT.resolve()):
        raise ValueError('邮件凭据必须保存在项目目录之外')
    return path


def crypt(value, decrypt=False):
    from . import platform_adapter
    return platform_adapter.local_secret_crypt(value, config_path().with_name('.smtp_secret.key'), decrypt=decrypt)


def _get_secret(c: dict, dpapi_key: str, env_key: str) -> str:
    env_val = os.environ.get(env_key)
    if env_val:
        return env_val
    enc = c.get(dpapi_key)
    if not enc:
        return ''
    return crypt(base64.b64decode(enc), True).decode()


def config():
    p = config_path()
    c = {**DEFAULTS, **CHANNEL_DEFAULTS, **(json.loads(p.read_text(encoding='utf-8')) if p.exists() else {})}
    for key, env in [('host', 'ARGUS_SMTP_HOST'), ('user', 'ARGUS_SMTP_USER'), ('recipient', 'ARGUS_ALERT_TO')]:
        if os.environ.get(env):
            c[key] = os.environ[env]
    if os.environ.get('ARGUS_SMTP_PORT'):
        c['port'] = int(os.environ['ARGUS_SMTP_PORT'])
    if 'ARGUS_EMAIL_SEND_ENABLED' in os.environ:
        c['enabled'] = os.environ['ARGUS_EMAIL_SEND_ENABLED'] == '1'
    if os.environ.get('ARGUS_FEISHU_WEBHOOK'):
        c['feishu_webhook'] = os.environ['ARGUS_FEISHU_WEBHOOK']
    if os.environ.get('ARGUS_FEISHU_APP_ID'):
        c['feishu_app_id'] = os.environ['ARGUS_FEISHU_APP_ID']
    if os.environ.get('ARGUS_FEISHU_CHAT_ID'):
        c['feishu_chat_id'] = os.environ['ARGUS_FEISHU_CHAT_ID']
    if os.environ.get('ARGUS_WECHAT_WEBHOOK'):
        c['wechat_webhook'] = os.environ['ARGUS_WECHAT_WEBHOOK']
    if os.environ.get('ARGUS_IMAP_HOST'):
        c['imap_host'] = os.environ['ARGUS_IMAP_HOST']
    if os.environ.get('ARGUS_IMAP_PORT'):
        c['imap_port'] = int(os.environ['ARGUS_IMAP_PORT'])
    return c


def _empty_official_bindings(error: str = '') -> dict:
    return {
        'available': False,
        'backend_connected': False,
        'error': str(error or ''),
        'official_wechat': {
            'available': False,
            'bound': False,
            'enabled': False,
            'account_name': '',
            'qr_url': '',
            'openid_masked': '',
            'bound_at': '',
            'pending_code': '',
            'pending_command': '',
            'pending_expires_at': '',
        },
        'official_email': {
            'available': False,
            'bound': False,
            'enabled': False,
            'email': '',
            'sender_email': '',
            'imap_enabled': False,
            'updated_at': '',
        },
    }


def _normalize_official_bindings(raw: dict | None) -> dict:
    if not isinstance(raw, dict):
        return _empty_official_bindings('数据后端返回格式无效')
    wx_raw = raw.get('official_wechat')
    if not isinstance(wx_raw, dict):
        wx_raw = raw.get('wechat') if isinstance(raw.get('wechat'), dict) else {}
    em_raw = raw.get('official_email')
    if not isinstance(em_raw, dict):
        em_raw = raw.get('email') if isinstance(raw.get('email'), dict) else {}

    pending_code = str(wx_raw.get('pending_code') or wx_raw.get('code') or '').strip()
    pending_cmd = str(wx_raw.get('pending_command') or wx_raw.get('command') or (f'绑定 {pending_code}' if pending_code else '')).strip()
    wx_norm = {
        'available': bool(wx_raw.get('available', wx_raw.get('configured', False))),
        'bound': bool(wx_raw.get('bound', False)),
        'enabled': bool(wx_raw.get('enabled', False)),
        'account_name': str(wx_raw.get('account_name') or wx_raw.get('official_account_name') or wx_raw.get('mp_name') or '').strip(),
        'qr_url': str(wx_raw.get('qr_url') or wx_raw.get('qr_code_url') or wx_raw.get('qrcode_url') or '').strip(),
        'openid_masked': str(wx_raw.get('openid_masked') or wx_raw.get('masked_openid') or wx_raw.get('openid') or '').strip(),
        'bound_at': str(wx_raw.get('bound_at') or '').strip(),
        'pending_code': pending_code,
        'pending_command': pending_cmd,
        'pending_expires_at': str(wx_raw.get('pending_expires_at') or wx_raw.get('expires_at') or '').strip(),
    }

    em_addr = str(em_raw.get('email') or em_raw.get('recipient') or '').strip()
    em_norm = {
        'available': bool(em_raw.get('available', em_raw.get('configured', False))),
        'bound': bool(em_raw.get('bound', bool(em_addr))),
        'enabled': bool(em_raw.get('enabled', False)),
        'email': em_addr,
        'sender_email': str(em_raw.get('sender_email') or em_raw.get('from_email') or em_raw.get('sender') or '').strip(),
        'imap_enabled': bool(em_raw.get('imap_enabled', True)),
        'updated_at': str(em_raw.get('updated_at') or '').strip(),
    }
    extra = {k: v for k, v in raw.items() if k not in ('available', 'backend_connected', 'error', 'official_wechat', 'official_email', 'wechat', 'email')}
    return {
        **extra,
        'available': bool(raw.get('available', True)),
        'backend_connected': True,
        'error': '',
        'official_wechat': wx_norm,
        'official_email': em_norm,
    }


def official_bindings(timeout: float = 6.0) -> dict:
    """Query Data Backend for Scheme 1 (Official WeChat) & Scheme 2 (Official Email) bindings.
    Gracefully returns {available: False, ...} when Data Backend is offline, unconfigured, or in isolated test mode.
    """
    try:
        from . import data_backend_client
        req_fn = getattr(data_backend_client, 'request', None)
        is_mocked = req_fn is not None and type(req_fn).__module__.startswith('unittest.mock')
        if (
            not is_mocked
            and (
                os.environ.get('ROOFTOP_HTTP_TEST_ISOLATED') == '1'
                or os.environ.get('ROOFTOP_DISABLE_REAL_NOTIFY') == '1'
                or bool(os.environ.get('PYTEST_CURRENT_TEST'))
            )
        ):
            return _empty_official_bindings('TEST_ISOLATED')
        raw = data_backend_client.request('/v1/notifications/bindings', timeout=timeout)
        return _normalize_official_bindings(raw)
    except Exception as exc:
        return _empty_official_bindings(str(exc))


def official_wechat_bind_code() -> dict:
    from . import data_backend_client
    try:
        res = data_backend_client.request('/v1/notifications/wechat/bind-code', body={}, timeout=10)
    except data_backend_client.BackendError as exc:
        raise ValueError(str(exc)) from None
    if not isinstance(res, dict):
        raise ValueError('数据后端绑定码响应格式无效')
    code = str(res.get('code') or res.get('bind_code') or '').strip()
    command = str(res.get('command') or (f'绑定 {code}' if code else '')).strip()
    return {
        **res,
        'code': code,
        'command': command,
        'expires_in_sec': int(res.get('expires_in_sec') or 600),
    }


def official_wechat_toggle(enabled: bool) -> dict:
    from . import data_backend_client
    try:
        res = data_backend_client.request('/v1/notifications/wechat/toggle', body={'enabled': bool(enabled)}, timeout=10)
    except data_backend_client.BackendError as exc:
        raise ValueError(str(exc)) from None
    return res if isinstance(res, dict) else {'ok': True, 'enabled': bool(enabled)}


def official_wechat_unbind() -> dict:
    from . import data_backend_client
    try:
        res = data_backend_client.request('/v1/notifications/wechat/unbind', body={}, timeout=10)
    except data_backend_client.BackendError as exc:
        raise ValueError(str(exc)) from None
    return res if isinstance(res, dict) else {'ok': True, 'bound': False}


def official_email_bind(enabled: bool, email_addr: str) -> dict:
    addr = str(email_addr or '').strip()
    if '\n' in addr or '\r' in addr:
        raise ValueError('请输入单个有效邮箱')
    if bool(enabled) and not addr:
        raise ValueError('启用官方邮箱通知前请先填写您的接收邮箱')
    if addr and not re.fullmatch(r'[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+', addr):
        raise ValueError('请输入单个有效邮箱')
    from . import data_backend_client
    try:
        res = data_backend_client.request(
            '/v1/notifications/email/bind',
            body={'enabled': bool(enabled), 'email': addr},
            timeout=10,
        )
    except data_backend_client.BackendError as exc:
        raise ValueError(str(exc)) from None
    return res if isinstance(res, dict) else {'ok': True, 'enabled': bool(enabled), 'email': addr}


def _build_active_channels_label(
    c: dict,
    email_cfg: bool,
    feishu_cfg: bool,
    wechat_cfg: bool,
    official: dict | None = None,
) -> tuple[list[str], bool, bool]:
    owx = (official or {}).get('official_wechat') or {}
    oem = (official or {}).get('official_email') or {}
    owx_active = bool(owx.get('available') and owx.get('bound') and owx.get('enabled'))
    oem_active = bool(oem.get('available') and oem.get('bound') and oem.get('enabled'))

    active_names = []
    if owx_active:
        active_names.append('官方微信')
    if oem_active:
        active_names.append('官方邮箱')
    if c.get('wechat_enabled') and wechat_cfg:
        active_names.append('微信')
    if c['enabled'] and email_cfg:
        active_names.append('自定义邮箱' if official is not None else '邮件')
    if c.get('feishu_enabled') and feishu_cfg:
        active_names.append('自定义飞书' if official is not None else '飞书')
    return active_names, owx_active, oem_active


def smtp_status(*, include_official: bool = False, official: dict | None = None):
    c = config()
    secret = bool(c.get('password_dpapi') or os.environ.get('ARGUS_SMTP_PASSWORD'))
    feishu_sec = bool(c.get('feishu_secret_dpapi') or os.environ.get('ARGUS_FEISHU_SECRET'))
    wechat_sec = bool(c.get('wechat_secret_dpapi') or os.environ.get('ARGUS_WECHAT_SECRET'))
    email_cfg = bool(secret and all(c[k] for k in ('host', 'user', 'recipient')))
    feishu_mode = c.get('feishu_mode', 'webhook')
    feishu_cfg = (
        bool(c.get('feishu_webhook'))
        if feishu_mode == 'webhook'
        else bool(c.get('feishu_app_id') and c.get('feishu_chat_id') and feishu_sec)
    )
    wechat_cfg = bool(c.get('wechat_webhook') or (c.get('wechat_corpid') and c.get('wechat_agentid') and wechat_sec))

    off = official if official is not None else (official_bindings(timeout=2.5) if include_official else None)
    active_names, owx_active, oem_active = _build_active_channels_label(c, email_cfg, feishu_cfg, wechat_cfg, off)
    any_enabled = bool(active_names)
    label = ' + '.join(active_names) if active_names else '未绑定通知通道'

    return {
        **{k: c[k] for k in DEFAULTS},
        **{k: c.get(k, CHANNEL_DEFAULTS[k]) for k in CHANNEL_DEFAULTS},
        'configured': email_cfg,
        'password_saved': secret,
        'feishu_secret_saved': feishu_sec,
        'wechat_secret_saved': wechat_sec,
        'feishu_configured': feishu_cfg,
        'wechat_configured': wechat_cfg,
        'official_wechat_enabled': owx_active,
        'official_email_enabled': oem_active,
        'any_channel_enabled': any_enabled,
        'active_channels_label': label,
        'send_enabled': c['enabled'],
        'config_path': str(config_path()),
        'service_running': service.is_alive(),
        'service_error': service.last_error,
    }


def active_channels_label(official: dict | None = None) -> str:
    try:
        off = official if official is not None else official_bindings(timeout=2.5)
        return str(smtp_status(official=off).get('active_channels_label') or '未绑定通知通道')
    except Exception:
        return '未绑定通知通道'


def _validate_imap_fields(c: dict, payload: dict) -> None:
    if 'imap_enabled' in payload:
        c['imap_enabled'] = bool(payload['imap_enabled'])
    if 'imap_host' in payload:
        ih = str(payload['imap_host'] or '').strip()
        if ih and not re.fullmatch(r'[a-zA-Z0-9.-]{1,253}', ih):
            raise ValueError('IMAP服务器无效')
        c['imap_host'] = ih
    if 'imap_port' in payload:
        raw_port = payload['imap_port']
        if raw_port in ('', None):
            c['imap_port'] = 993
        elif isinstance(raw_port, bool):
            raise ValueError('IMAP端口无效')
        else:
            try:
                p_int = int(raw_port)
            except (TypeError, ValueError):
                raise ValueError('IMAP端口无效')
            if not (1 <= p_int <= 65535):
                raise ValueError('IMAP端口无效')
            c['imap_port'] = p_int


def save_settings(payload):
    imap_fields = {'imap_enabled', 'imap_host', 'imap_port'}
    if set(payload) - set(DEFAULTS) - {'password'} - imap_fields:
        raise ValueError('未知邮件设置字段')
    c = {**config(), **{k: v for k, v in payload.items() if k not in ({'password'} | imap_fields)}}
    _validate_imap_fields(c, payload)
    if type(c['enabled']) is not bool or c['security'] not in ('SSL', 'STARTTLS'):
        raise ValueError('加密连接设置无效')
    if type(c['port']) is not int or c['port'] not in (465, 587):
        raise ValueError('仅允许加密SMTP端口465/587')
    if not isinstance(c['host'], str) or not re.fullmatch(r'[a-zA-Z0-9.-]{1,253}', c['host']):
        raise ValueError('SMTP服务器无效')
    for k in ('user', 'recipient'):
        val = c[k]
        if not isinstance(val, str):
            raise ValueError('请输入单个有效邮箱')
        if '\n' in val or '\r' in val:
            raise ValueError('请输入单个有效邮箱')
        if val == '' and not c['enabled']:
            continue
        if not re.fullmatch(r'[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+', val):
            raise ValueError('请输入单个有效邮箱')
    password = payload.get('password', '')
    if not isinstance(password, str) or len(password) > 2048:
        raise ValueError('授权码格式无效')
    if password:
        c['password_dpapi'] = base64.b64encode(crypt(password.encode())).decode()
    if c['enabled'] and not (c.get('password_dpapi') or os.environ.get('ARGUS_SMTP_PASSWORD')):
        raise ValueError('请先填写SMTP授权码')
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with LOCK:
        temp = p.with_suffix('.tmp')
        temp.write_text(json.dumps(c, ensure_ascii=False), encoding='utf-8')
        temp.replace(p)
    service.wake.set()
    return smtp_status()


def save_channel_settings(payload):
    allowed = set(CHANNEL_DEFAULTS) | {'feishu_secret', 'wechat_secret'}
    if set(payload) - allowed:
        raise ValueError('未知实时通知设置字段')
    c = config()
    for k in CHANNEL_DEFAULTS:
        if k not in payload:
            continue
        if k in ('imap_enabled', 'imap_host', 'imap_port'):
            continue
        if k == 'confirm_poll_interval_sec':
            raw_iv = payload[k]
            if raw_iv in ('', None):
                c[k] = 15
            elif isinstance(raw_iv, bool):
                raise ValueError('回复轮询间隔须为 5-300 之间的整数秒')
            else:
                try:
                    iv = int(raw_iv)
                except (TypeError, ValueError):
                    raise ValueError('回复轮询间隔须为 5-300 之间的整数秒')
                if not (5 <= iv <= 300):
                    raise ValueError('回复轮询间隔须为 5-300 之间的整数秒')
                c[k] = iv
        elif isinstance(CHANNEL_DEFAULTS[k], bool):
            c[k] = bool(payload[k])
        else:
            c[k] = str(payload[k] or '').strip()
    _validate_imap_fields(c, payload)
    if c.get('feishu_mode', 'webhook') not in ('webhook', 'app_bot'):
        raise ValueError('飞书通知接入模式无效，仅支持 webhook 或 app_bot')
    if c['feishu_webhook'] and not any(
        c['feishu_webhook'].startswith(p)
        for p in ('https://open.feishu.cn/', 'https://open.larksuite.com/', 'https://www.feishu.cn/flow/api/trigger-webhook/')
    ):
        raise ValueError('飞书官方 Webhook 地址须以 https://open.feishu.cn/ 或 https://www.feishu.cn/flow/api/trigger-webhook/ 开头')
    feishu_sec = str(payload.get('feishu_secret') or '').strip()
    if feishu_sec:
        c['feishu_secret_dpapi'] = base64.b64encode(crypt(feishu_sec.encode())).decode()
    wechat_sec = str(payload.get('wechat_secret') or '').strip()
    if wechat_sec:
        c['wechat_secret_dpapi'] = base64.b64encode(crypt(wechat_sec.encode())).decode()
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with LOCK:
        temp = p.with_suffix('.tmp')
        temp.write_text(json.dumps(c, ensure_ascii=False), encoding='utf-8')
        temp.replace(p)
    service.wake.set()
    return smtp_status()


def _get_feishu_tenant_token(app_id: str, app_secret: str) -> str:
    url = 'https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal'
    body = json.dumps({'app_id': app_id, 'app_secret': app_secret}, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json; charset=utf-8'}, method='POST')
    with urllib.request.urlopen(req, timeout=8, context=ssl.create_default_context()) as resp:
        res_json = json.loads(resp.read().decode('utf-8') or '{}')
    token = res_json.get('tenant_access_token')
    if res_json.get('code', 0) != 0 or not token:
        raise RuntimeError(f"飞书 tenant_access_token 获取失败：{res_json.get('msg') or res_json.get('code')}")
    return str(token)


def discover_feishu_chats(req: dict | None = None) -> dict:
    """Fetch Feishu bot's joined group chats via GET /open-apis/im/v1/chats so users can pick
    chat_id (oc_...) in one click instead of looking it up manually.
    """
    req = req or {}
    c = config()
    app_id = str(req.get('feishu_app_id') or c.get('feishu_app_id') or '').strip()
    app_secret = str(req.get('feishu_secret') or '').strip() or _get_secret(c, 'feishu_secret_dpapi', 'ARGUS_FEISHU_SECRET')
    if not app_id or not app_secret:
        raise ValueError('请先填写飞书自建应用 App ID 与 App Secret（若已加密保存 Secret 可留空）')
    try:
        token = _get_feishu_tenant_token(app_id, app_secret)
    except Exception as exc:
        raise ValueError(str(exc)) from None

    chats: list[dict] = []
    seen_ids: set[str] = set()
    page_token = ''
    for _ in range(3):
        qs = 'page_size=50' + (f'&page_token={urllib.parse.quote(page_token)}' if page_token else '')
        url = f'https://open.feishu.cn/open-apis/im/v1/chats?{qs}'
        http_req = urllib.request.Request(
            url,
            headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json; charset=utf-8'},
            method='GET',
        )
        try:
            with urllib.request.urlopen(http_req, timeout=8, context=ssl.create_default_context()) as resp:
                res_json = json.loads(resp.read().decode('utf-8') or '{}')
        except Exception as exc:
            raise ValueError(f'查询飞书群列表失败：{exc}') from None
        if res_json.get('code', 0) != 0:
            raise ValueError(f"查询飞书群列表失败：{res_json.get('msg') or res_json.get('code')}")
        data = res_json.get('data') or {}
        for item in data.get('items') or []:
            if not isinstance(item, dict):
                continue
            cid = str(item.get('chat_id') or '').strip()
            if not cid or cid in seen_ids:
                continue
            seen_ids.add(cid)
            chats.append({
                'chat_id': cid,
                'name': str(item.get('name') or '未命名群聊').strip(),
                'description': str(item.get('description') or '').strip(),
                'chat_status': str(item.get('chat_status') or '').strip(),
            })
        if not data.get('has_more') or not data.get('page_token'):
            break
        page_token = str(data.get('page_token') or '').strip()

    return {'chats': chats, 'count': len(chats)}


def _push_feishu_app_bot(c, subject, body):
    app_id = str(c.get('feishu_app_id') or '').strip()
    chat_id = str(c.get('feishu_chat_id') or '').strip()
    app_secret = _get_secret(c, 'feishu_secret_dpapi', 'ARGUS_FEISHU_SECRET')
    if not app_id or not chat_id or not app_secret:
        raise ValueError('请先填写飞书自建应用 App ID、App Secret 与接收会话 ID（oc_... 或 ou_...）')
    token = _get_feishu_tenant_token(app_id, app_secret)
    receive_id_type = 'open_id' if chat_id.startswith('ou_') else 'chat_id'
    card = {
        'header': {'title': {'tag': 'plain_text', 'content': subject}, 'template': 'turquoise'},
        'elements': [{'tag': 'div', 'text': {'tag': 'lark_md', 'content': body}}],
    }
    msg_payload = {
        'receive_id': chat_id,
        'msg_type': 'interactive',
        'content': json.dumps(card, ensure_ascii=False),
    }
    url = f"https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type={urllib.parse.quote(receive_id_type)}"
    req = urllib.request.Request(
        url,
        data=json.dumps(msg_payload, ensure_ascii=False).encode('utf-8'),
        headers={'Content-Type': 'application/json; charset=utf-8', 'Authorization': f'Bearer {token}'},
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=8, context=ssl.create_default_context()) as resp:
        res_json = json.loads(resp.read().decode('utf-8') or '{}')
    if res_json.get('code', 0) != 0:
        raise RuntimeError(f"飞书自建应用发送失败：{res_json.get('msg') or res_json.get('code')}")
    return str((res_json.get('data') or {}).get('message_id') or '')


def _push_feishu_webhook(c, subject, body):
    url = str(c.get('feishu_webhook') or '').strip()
    if not url:
        raise ValueError('请先填写飞书官方机器人 Webhook 地址')
    msg_payload = {
        'msg_type': 'interactive',
        'card': {
            'header': {'title': {'tag': 'plain_text', 'content': subject}, 'template': 'turquoise'},
            'elements': [{'tag': 'div', 'text': {'tag': 'lark_md', 'content': body}}],
        },
    }
    secret = _get_secret(c, 'feishu_secret_dpapi', 'ARGUS_FEISHU_SECRET')
    if secret:
        ts = str(int(time.time()))
        string_to_sign = f'{ts}\n{secret}'
        sign = base64.b64encode(hmac.new(string_to_sign.encode('utf-8'), digestmod=hashlib.sha256).digest()).decode('utf-8')
        msg_payload['timestamp'] = ts
        msg_payload['sign'] = sign
    req = urllib.request.Request(
        url,
        data=json.dumps(msg_payload, ensure_ascii=False).encode('utf-8'),
        headers={'Content-Type': 'application/json; charset=utf-8'},
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=5, context=ssl.create_default_context()) as resp:
        res_json = json.loads(resp.read().decode('utf-8') or '{}')
        if res_json.get('code', 0) != 0 and res_json.get('StatusCode', 0) != 0:
            raise RuntimeError(f"飞书返回码 {res_json.get('code')}")
    return ''


def _push_feishu(c, subject, body):
    use_app_bot = c.get('feishu_mode') == 'app_bot' or (
        bool(c.get('feishu_app_id')) and bool(c.get('feishu_chat_id')) and not bool(c.get('feishu_webhook'))
    )
    if use_app_bot:
        return _push_feishu_app_bot(c, subject, body)
    return _push_feishu_webhook(c, subject, body)


def _push_wechat_official(c, subject, body):
    mode = c.get('wechat_mode', 'wxpusher')
    raw = str(c.get('wechat_webhook') or '').strip()
    # 1. 微信公众平台接口通道
    if mode == 'mp_sandbox' or (c.get('wechat_corpid', '').startswith('wx') and len(c.get('wechat_corpid', '')) == 18):
        appid = str(c.get('wechat_corpid') or '').strip()
        secret = _get_secret(c, 'wechat_secret_dpapi', 'ARGUS_WECHAT_SECRET')
        if not appid or not secret:
            raise ValueError('请填写微信公众平台 AppID 与 AppSecret')
        openid = raw
        tpl_id = str(c.get('wechat_agentid') or '').strip()
        if '|' in raw:
            parts = [p.strip() for p in raw.split('|', 1)]
            openid, tpl_id = parts[0], (parts[1] or tpl_id)
        if not openid:
            raise ValueError('请填写接收方微信 OpenID')
        tk_url = f"https://api.weixin.qq.com/cgi-bin/token?grant_type=client_credential&appid={urllib.parse.quote(appid)}&secret={urllib.parse.quote(secret)}"
        with urllib.request.urlopen(tk_url, timeout=6, context=ssl.create_default_context()) as r:
            tk_data = json.loads(r.read().decode('utf-8') or '{}')
            tk = tk_data.get('access_token')
        if not tk:
            raise RuntimeError(f"微信测试号 access_token 获取失败：{tk_data.get('errmsg') or tk_data}")
        # 优先使用客服文本消息（48小时互动窗口内可完整展示多行买卖调仓明细与确认编号）
        cs_url = f"https://api.weixin.qq.com/cgi-bin/message/custom/send?access_token={urllib.parse.quote(tk)}"
        cs_text = f"{subject}\n\n{body}"[:1950]
        cs_payload = {'touser': openid, 'msgtype': 'text', 'text': {'content': cs_text}}
        cs_err = None
        try:
            req = urllib.request.Request(
                cs_url,
                data=json.dumps(cs_payload, ensure_ascii=False).encode('utf-8'),
                headers={'Content-Type': 'application/json; charset=utf-8'},
                method='POST',
            )
            with urllib.request.urlopen(req, timeout=6, context=ssl.create_default_context()) as resp:
                res_json = json.loads(resp.read().decode('utf-8') or '{}')
                if res_json.get('errcode', 0) == 0:
                    return 'custom_text'
                cs_err = f"{res_json.get('errmsg') or res_json.get('errcode')}"
        except Exception as exc:
            cs_err = str(exc)
        # 超过48小时未互动等情况自动降级为模板消息（单行精简文本，防止微信吞掉含换行/超长字段）
        if tpl_id:
            compact_lines = [ln.strip() for ln in f"{subject} | {body}".replace('⚠️', '').splitlines() if ln.strip()]
            compact_summary = ' ; '.join(compact_lines)[:180]
            tpl_url = f"https://api.weixin.qq.com/cgi-bin/message/template/send?access_token={urllib.parse.quote(tk)}"
            tpl_payload = {
                'touser': openid,
                'template_id': tpl_id,
                'data': {
                    'first': {'value': subject[:120]},
                    'content': {'value': compact_summary},
                    'keyword1': {'value': subject[:120]},
                    'keyword2': {'value': compact_summary[:120]},
                    'remark': {'value': '请回复「收到」确认已按建议调仓'},
                },
            }
            req = urllib.request.Request(
                tpl_url,
                data=json.dumps(tpl_payload, ensure_ascii=False).encode('utf-8'),
                headers={'Content-Type': 'application/json; charset=utf-8'},
                method='POST',
            )
            with urllib.request.urlopen(req, timeout=6, context=ssl.create_default_context()) as resp:
                res_json = json.loads(resp.read().decode('utf-8') or '{}')
                if res_json.get('errcode', 0) == 0:
                    return str(res_json.get('msgid') or '')
                raise RuntimeError(f"微信模板消息返回：{res_json.get('errmsg') or res_json.get('errcode')}")
        raise RuntimeError(f"微信官方测试号返回：{cs_err or '发送失败'}")
    if mode == 'wecom_app' and c.get('wechat_corpid') and c.get('wechat_agentid'):
        secret = _get_secret(c, 'wechat_secret_dpapi', 'ARGUS_WECHAT_SECRET')
        if not secret:
            raise ValueError('请先配置企业微信自建应用 Secret')
        token_url = f"https://qyapi.weixin.qq.com/cgi-bin/gettoken?corpid={urllib.parse.quote(c['wechat_corpid'])}&corpsecret={urllib.parse.quote(secret)}"
        with urllib.request.urlopen(token_url, timeout=5, context=ssl.create_default_context()) as r:
            tk = json.loads(r.read().decode('utf-8') or '{}').get('access_token')
        if not tk:
            raise RuntimeError('企业微信 access_token 获取失败')
        send_url = f"https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={urllib.parse.quote(tk)}"
        app_payload = {
            'touser': c.get('wechat_touser') or '@all',
            'msgtype': 'markdown',
            'agentid': int(c['wechat_agentid']),
            'markdown': {'content': f"**{subject}**\n{body}"},
        }
        req = urllib.request.Request(
            send_url,
            data=json.dumps(app_payload, ensure_ascii=False).encode('utf-8'),
            headers={'Content-Type': 'application/json; charset=utf-8'},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=5, context=ssl.create_default_context()) as resp:
            res_json = json.loads(resp.read().decode('utf-8') or '{}')
            if res_json.get('errcode', 0) != 0:
                raise RuntimeError(f"企微应用返回码 {res_json.get('errcode')}")
        return str(res_json.get('msgid') or '')
    if not raw:
        raise ValueError('请先配置微信推送凭证（WxPusher SPT 令牌、接收方 OpenID 或 Webhook 地址）')
    # 2. WxPusher 消息推送服务 (SPT_... 令牌)
    if mode == 'wxpusher' or raw.upper().startswith('SPT_') or 'wxpusher.zjiecode.com' in raw:
        spt = raw
        if raw.startswith('http'):
            spt = raw.rstrip('/').split('/')[-1]
        wp_payload = {'spt': spt, 'content': f"### {subject}\n\n{body}", 'summary': subject[:90], 'contentType': 3}
        req = urllib.request.Request(
            'https://wxpusher.zjiecode.com/api/send/message/simple-push',
            data=json.dumps(wp_payload, ensure_ascii=False).encode('utf-8'),
            headers={'Content-Type': 'application/json; charset=utf-8'},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=6, context=ssl.create_default_context()) as resp:
            res_json = json.loads(resp.read().decode('utf-8') or '{}')
            if res_json.get('code', 1000) != 1000:
                raise RuntimeError(f"WxPusher返回：{res_json.get('msg') or res_json.get('code')}")
        return ''
    if mode == 'serverchan' or raw.upper().startswith('SCT') or 'sctapi.ftqq.com' in raw:
        send_url = raw if raw.startswith('http') else f"https://sctapi.ftqq.com/{urllib.parse.quote(raw)}.send"
        sc_payload = {'title': subject, 'desp': body}
        req = urllib.request.Request(
            send_url,
            data=json.dumps(sc_payload, ensure_ascii=False).encode('utf-8'),
            headers={'Content-Type': 'application/json; charset=utf-8'},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=6, context=ssl.create_default_context()) as resp:
            res_json = json.loads(resp.read().decode('utf-8') or '{}')
            if res_json.get('code', 0) != 0:
                raise RuntimeError(f"Server酱返回：{res_json.get('message') or res_json.get('code')}")
        return ''
    if mode == 'pushplus' or 'pushplus.plus' in raw or not raw.startswith('http'):
        token = raw
        if raw.startswith('http'):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(raw).query)
            token = (qs.get('token') or [''])[0] or raw.rstrip('/').split('/')[-1]
        pp_payload = {'token': token, 'title': subject, 'content': body, 'template': 'markdown'}
        req = urllib.request.Request(
            'https://www.pushplus.plus/send',
            data=json.dumps(pp_payload, ensure_ascii=False).encode('utf-8'),
            headers={'Content-Type': 'application/json; charset=utf-8'},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=6, context=ssl.create_default_context()) as resp:
            res_json = json.loads(resp.read().decode('utf-8') or '{}')
            if res_json.get('code', 200) != 200:
                raise RuntimeError(f"PushPlus返回：{res_json.get('msg') or res_json.get('code')}")
        return ''
    bot_payload = {
        'msgtype': 'markdown',
        'title': subject,
        'content': f"**{subject}**\n{body}",
        'markdown': {'content': f"**{subject}**\n{body}"},
    }
    req = urllib.request.Request(
        raw,
        data=json.dumps(bot_payload, ensure_ascii=False).encode('utf-8'),
        headers={'Content-Type': 'application/json; charset=utf-8'},
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=5, context=ssl.create_default_context()) as resp:
        res_json = json.loads(resp.read().decode('utf-8') or '{}')
        if res_json.get('errcode', 0) != 0:
            raise RuntimeError(f"Webhook返回码 {res_json.get('errcode')}")
    return ''


def _send_email_smtp(c, recipient, subject, body, *, message_id=None, dedupe_key='', extra_headers=None):
    password = _get_secret(c, 'password_dpapi', 'ARGUS_SMTP_PASSWORD')
    if not password:
        raise ValueError('请先填写SMTP授权码')
    ctx = ssl.create_default_context()
    client = (
        smtplib.SMTP_SSL(c['host'], c['port'], timeout=15, context=ctx)
        if c['security'] == 'SSL'
        else smtplib.SMTP(c['host'], c['port'], timeout=15)
    )
    try:
        if c['security'] == 'STARTTLS':
            client.ehlo()
            client.starttls(context=ctx)
            client.ehlo()
        client.login(c['user'], password)
        m = EmailMessage()
        m['From'] = c['user']
        m['To'] = recipient
        m['Subject'] = subject
        domain = c['user'].split('@')[1] if '@' in str(c['user']) else 'rooftop.local'
        msg_id = message_id or f"<rooftop-{uuid.uuid5(uuid.NAMESPACE_URL, dedupe_key or uuid.uuid4().hex)}@{domain}>"
        m['Message-ID'] = msg_id
        m['X-Alert-Role'] = 'outbound-trade-alert'
        if extra_headers:
            for hk, hv in extra_headers.items():
                m[hk] = hv
        m.set_content(body)
        refused = client.send_message(m)
        if refused:
            raise smtplib.SMTPRecipientsRefused(refused)
        return msg_id
    finally:
        try:
            client.close()
        except Exception:
            pass


def test_official_channel(channel: str) -> dict:
    """Trigger a test notification through Data Backend Scheme 1 (official_wechat) or Scheme 2 (official_email)."""
    setup()
    raw_ch = str(channel or '').strip().lower()
    if raw_ch in ('wechat', 'official_wechat'):
        ch = 'official_wechat'
        ch_code = 'OFFICIAL_WECHAT'
        rec_label = '官方微信公众号代发'
    elif raw_ch in ('email', 'official_email'):
        ch = 'official_email'
        ch_code = 'OFFICIAL_EMAIL'
        rec_label = '官方通知邮箱代发'
    else:
        raise ValueError('官方测试通道仅支持 official_wechat 或 official_email')

    subj = '[RoofTop Lab · 官方通知测试] 零门槛代发通道连通性验证'
    body = (
        f'这是您在RoofTop Lab客户端触发的「{rec_label}」测试通知。\n'
        '- 推送模式：经数据后端统一代发（无需在客户端填写任何密钥或授权码）\n'
        '- 收到买卖/调仓提醒后，直接回复「收到」即可自动同步客户端盯盘仓位。'
    )
    dedupe = 'test:' + uuid.uuid4().hex
    t0 = time.perf_counter()
    from . import data_backend_client
    try:
        res = data_backend_client.request(
            '/v1/notifications/dispatch',
            body={
                'confirm_id': f'TEST-{uuid.uuid4().hex[:6].upper()}',
                'channels': [ch],
                'is_test': True,
                'subject': subj,
                'body': body,
            },
            timeout=15,
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)
        res_deliveries = res.get('deliveries') if isinstance(res, dict) else None
        if isinstance(res_deliveries, list) and res_deliveries:
            matched = [d for d in res_deliveries if isinstance(d, dict) and str(d.get('channel') or '').strip().lower() in (ch, ch_code.lower())]
            first = matched[0] if matched else res_deliveries[0]
            if isinstance(first, dict) and str(first.get('status') or '').upper() not in ('SENT', 'OK', 'QUEUED', ''):
                raise RuntimeError(str(first.get('error') or '官方通道投递失败'))
            if isinstance(first, dict) and first.get('recipient'):
                rec_label = str(first.get('recipient'))
        elif isinstance(res, dict) and res.get('ok') is False:
            raise RuntimeError(str(res.get('error') or res.get('message') or '官方通道投递失败'))
        with closing(connect()) as db, db:
            db.execute(
                '''INSERT INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,sent_at,recipient,attempts)
                VALUES(?,?,?,?,?,?,?,?,1)''',
                (dedupe, ch_code, subj, body, 'SENT', now().isoformat(), now().isoformat(), rec_label),
            )
        return {'status': 'SENT', 'channel': ch_code, 'latency_ms': latency_ms, 'backend': res}
    except Exception as exc:
        err_str = str(exc)
        with closing(connect()) as db, db:
            db.execute(
                '''INSERT INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,error,recipient,attempts)
                VALUES(?,?,?,?,?,?,?,?,1)''',
                (dedupe, ch_code, subj, body, 'FAILED', now().isoformat(), err_str, rec_label),
            )
        raise ValueError(f'{rec_label}测试发送失败：{err_str}') from None


def test_channel(req):
    ch = str((req or {}).get('channel') or 'feishu').lower()
    if ch in ('official_wechat', 'official_email'):
        return test_official_channel(ch)
    c = config()
    subj = '[RoofTop Lab · 实时盯盘] 官方低延迟通道测试'
    body = '这是您在本机触发的 **官方毫秒级实时盯盘通知测试**。\n- 策略监控状态：运行中\n- 推送模式：官方直连 HTTPS Webhook / 应用消息（无第三方中转）'
    t0 = time.perf_counter()
    try:
        if ch == 'feishu':
            msg_id = _push_feishu(c, subj, body)
            rec = '飞书自建应用机器人' if c.get('feishu_mode') == 'app_bot' else '飞书官方Webhook'
            chan_code = 'FEISHU'
        elif ch == 'wechat':
            msg_id = _push_wechat_official(c, subj, body)
            rec = '微信/企微官方通道'
            chan_code = 'WECHAT'
        else:
            return test_email(immediate=bool((req or {}).get('immediate', False)))
        latency_ms = int((time.perf_counter() - t0) * 1000)
        with closing(connect()) as db, db:
            db.execute(
                '''INSERT INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,sent_at,recipient,attempts)
                VALUES(?,?,?,?,?,?,?,?,1)''',
                ('test:' + uuid.uuid4().hex, chan_code, subj, body, 'SENT', now().isoformat(), now().isoformat(), rec),
            )
        return {'status': 'SENT', 'channel': chan_code, 'latency_ms': latency_ms, 'message_id': msg_id or ''}
    except Exception as exc:
        with closing(connect()) as db, db:
            db.execute(
                '''INSERT INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,error,recipient,attempts)
                VALUES(?,?,?,?,?,?,?,?,1)''',
                (
                    'test:' + uuid.uuid4().hex,
                    ch.upper(),
                    subj,
                    body,
                    'FAILED',
                    now().isoformat(),
                    f'{type(exc).__name__}: {exc}',
                    ch.upper(),
                ),
            )
        raise ValueError(f'{ch.upper()} 官方通道推送失败：{exc}')


def setup():
    with closing(connect()) as db, db:
        db.execute(
            '''CREATE TABLE IF NOT EXISTS alert_outbox(
                id INTEGER PRIMARY KEY,
                dedupe_key TEXT UNIQUE,
                channel TEXT,
                subject TEXT,
                body TEXT,
                status TEXT,
                created_at TEXT,
                sent_at TEXT,
                error TEXT
            )'''
        )
        cols = {r[1] for r in db.execute('PRAGMA table_info(alert_outbox)')}
        for k, d in [
            ('recipient', 'TEXT'),
            ('attempts', 'INTEGER NOT NULL DEFAULT 0'),
            ('next_attempt_at', 'TEXT'),
            ('expires_at', 'TEXT'),
        ]:
            if k not in cols:
                db.execute(f'ALTER TABLE alert_outbox ADD COLUMN {k} {d}')
        db.execute("UPDATE alert_outbox SET status='UNKNOWN',error='服务中断，送达结果不确定；不自动重发' WHERE status='SENDING'")
        db.execute(
            '''CREATE TABLE IF NOT EXISTS trade_confirm_queue(
                confirm_id TEXT PRIMARY KEY,
                strategy_id TEXT,
                strategy_title TEXT,
                action TEXT NOT NULL,
                symbol TEXT NOT NULL,
                name TEXT NOT NULL,
                price REAL NOT NULL DEFAULT 0,
                quantity INTEGER NOT NULL DEFAULT 0,
                rebalance_legs_json TEXT,
                reason TEXT,
                status TEXT NOT NULL DEFAULT 'AWAITING_CONFIRM',
                position_applied INTEGER NOT NULL DEFAULT 0,
                channels_dispatched_json TEXT,
                message_subject TEXT,
                message_body TEXT,
                created_at TEXT NOT NULL,
                expires_at TEXT,
                last_sent_at TEXT,
                send_count INTEGER NOT NULL DEFAULT 1,
                trade_date TEXT,
                confirmed_at TEXT,
                confirmed_channel TEXT,
                confirmed_sender TEXT,
                confirmed_reply_text TEXT,
                apply_result_json TEXT
            )'''
        )
        tc_cols = {r[1] for r in db.execute('PRAGMA table_info(trade_confirm_queue)')}
        for col_name, col_def in [
            ('last_sent_at', 'TEXT'),
            ('send_count', 'INTEGER NOT NULL DEFAULT 1'),
            ('trade_date', 'TEXT'),
        ]:
            if col_name not in tc_cols:
                db.execute(f'ALTER TABLE trade_confirm_queue ADD COLUMN {col_name} {col_def}')


def queue_alert(dedupe_key, subject, body, *, lifetime=900, channel='EMAIL', recipient=None):
    ch = str(channel or 'EMAIL').strip().upper()
    rec = recipient if recipient is not None else (config()['recipient'] if ch == 'EMAIL' else ch)
    with closing(connect()) as db, db:
        return (
            db.execute(
                '''INSERT OR IGNORE INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,recipient,expires_at)
              VALUES(?,?,?,?,'PENDING',?,?,?)''',
                (dedupe_key, ch, subject[:200], body, now().isoformat(), rec, (now() + timedelta(seconds=lifetime)).isoformat()),
            ).rowcount
            == 1
        )


def send_pending():
    c = config()
    st = smtp_status()
    email_ready = bool(st['configured'] and c['enabled'])
    feishu_ready = bool(c.get('feishu_enabled') and st['feishu_configured'])
    wechat_ready = bool(c.get('wechat_enabled') and st['wechat_configured'])

    allowed_channels = []
    if email_ready:
        allowed_channels.append('EMAIL')
    if feishu_ready:
        allowed_channels.append('FEISHU')
    if wechat_ready:
        allowed_channels.append('WECHAT')

    if not email_ready:
        # Preserve strict zero-network behavior when SMTP disabled and no pending non-email rows
        if not allowed_channels:
            return dict(status='DISABLED', sent=0)
        with closing(connect()) as db:
            placeholders = ','.join('?' for _ in allowed_channels)
            has_non_email = db.execute(
                f"SELECT 1 FROM alert_outbox WHERE status IN ('PENDING','RETRY') AND channel IN ({placeholders}) LIMIT 1",
                tuple(allowed_channels),
            ).fetchone()
        if not has_non_email:
            return dict(status='DISABLED', sent=0)

    if not LOCK.acquire(blocking=False):
        return dict(status='BUSY', sent=0)
    sent = 0
    try:
        with closing(connect()) as db, db:
            if email_ready:
                db.execute(
                    "UPDATE alert_outbox SET status='EXPIRED' WHERE channel='EMAIL' AND status IN ('PENDING','RETRY') AND (expires_at IS NULL OR expires_at<? OR recipient IS NULL OR recipient!=?)",
                    (now().isoformat(), c['recipient']),
                )
            db.execute(
                "UPDATE alert_outbox SET status='EXPIRED' WHERE channel IN ('FEISHU','WECHAT') AND status IN ('PENDING','RETRY') AND (expires_at IS NOT NULL AND expires_at<?)",
                (now().isoformat(),),
            )
            placeholders = ','.join('?' for _ in allowed_channels)
            rows = db.execute(
                f"SELECT * FROM alert_outbox WHERE channel IN ({placeholders}) AND status IN ('PENDING','RETRY') AND (next_attempt_at IS NULL OR next_attempt_at<=?) ORDER BY id LIMIT 10",
                (*allowed_channels, now().isoformat()),
            ).fetchall()
        for row in rows:
            phase = 'CONNECT'
            ch = str(row['channel'] or 'EMAIL').upper()
            with closing(connect()) as db, db:
                claimed = db.execute(
                    "UPDATE alert_outbox SET status='SENDING',attempts=attempts+1 WHERE id=? AND status IN ('PENDING','RETRY')",
                    (row['id'],),
                ).rowcount
            if not claimed:
                continue
            try:
                if ch == 'FEISHU':
                    phase = 'SEND'
                    _push_feishu(c, row['subject'], row['body'])
                elif ch == 'WECHAT':
                    phase = 'SEND'
                    _push_wechat_official(c, row['subject'], row['body'])
                else:
                    password = _get_secret(c, 'password_dpapi', 'ARGUS_SMTP_PASSWORD')
                    ctx = ssl.create_default_context()
                    client = (
                        smtplib.SMTP_SSL(c['host'], c['port'], timeout=15, context=ctx)
                        if c['security'] == 'SSL'
                        else smtplib.SMTP(c['host'], c['port'], timeout=15)
                    )
                    try:
                        if c['security'] == 'STARTTLS':
                            client.ehlo()
                            client.starttls(context=ctx)
                            client.ehlo()
                        client.login(c['user'], password)
                        m = EmailMessage()
                        m['From'] = c['user']
                        m['To'] = row['recipient']
                        m['Subject'] = row['subject']
                        m['Message-ID'] = f"<rooftop-{uuid.uuid5(uuid.NAMESPACE_URL, row['dedupe_key'])}@{c['user'].split('@')[1]}>"
                        m['X-Alert-Role'] = 'outbound-trade-alert'
                        m.set_content(row['body'])
                        phase = 'SEND'
                        refused = client.send_message(m)
                        if refused:
                            raise smtplib.SMTPRecipientsRefused(refused)
                    finally:
                        try:
                            client.close()
                        except Exception:
                            pass
                with closing(connect()) as db, db:
                    db.execute("UPDATE alert_outbox SET status='SENT',sent_at=?,error=NULL WHERE id=?", (now().isoformat(), row['id']))
                sent += 1
            except Exception as exc:
                uncertain = (ch == 'EMAIL') and phase == 'SEND' and not isinstance(exc, smtplib.SMTPResponseException)
                status = 'UNKNOWN' if uncertain else 'FAILED' if row['attempts'] >= 2 else 'RETRY'
                err_msg = (
                    type(exc).__name__ + '（检查邮箱授权及连接；服务端原文不保存）'
                    if ch == 'EMAIL'
                    else f'{type(exc).__name__}: {exc}'
                )
                with closing(connect()) as db, db:
                    db.execute(
                        'UPDATE alert_outbox SET status=?,error=?,next_attempt_at=? WHERE id=?',
                        (status, err_msg, (now() + timedelta(minutes=2)).isoformat(), row['id']),
                    )
        return dict(status='PROCESSED', sent=sent)
    finally:
        LOCK.release()


def test_email(immediate=False):
    c = config()
    if not smtp_status()['configured'] or not c['enabled']:
        raise ValueError('请先保存并开启邮件提醒')
    subj = '[RoofTop Lab] 邮件提醒测试'
    body = '这是您在本机请求的测试邮件。平台仅用于研究和模拟，不执行真实交易。'
    if not immediate:
        queue_alert('test:' + uuid.uuid4().hex, subj, body)
        service.wake.set()
        return dict(status='QUEUED')
    t0 = time.perf_counter()
    dedupe = 'test:' + uuid.uuid4().hex
    try:
        msg_id = _send_email_smtp(c, c['recipient'], subj, body, dedupe_key=dedupe)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        with closing(connect()) as db, db:
            db.execute(
                '''INSERT INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,sent_at,recipient,attempts)
                VALUES(?,?,?,?,?,?,?,?,1)''',
                (dedupe, 'EMAIL', subj, body, 'SENT', now().isoformat(), now().isoformat(), c['recipient']),
            )
        return dict(status='SENT', channel='EMAIL', latency_ms=latency_ms, message_id=msg_id)
    except Exception as exc:
        with closing(connect()) as db, db:
            db.execute(
                '''INSERT INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,error,recipient,attempts)
                VALUES(?,?,?,?,?,?,?,?,1)''',
                (dedupe, 'EMAIL', subj, body, 'FAILED', now().isoformat(), type(exc).__name__ + '（检查邮箱授权及连接；服务端原文不保存）', c['recipient']),
            )
        raise ValueError(f'邮件发送失败：{type(exc).__name__}')


# ---------------------------------------------------------------------------
# Trade / Rebalance Notification + Strict '收到' Reply Confirmation & Gate
# ---------------------------------------------------------------------------

def extract_fresh_reply_text(raw_text: str) -> str:
    """Strip quoted email blocks, outbound template prompts, and Feishu @mention tags so
    original alert text (containing '回复「收到」' and '回复「不接受调仓内容」') can NEVER
    trigger a false positive confirmation or rejection."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        return ''
    text = raw_text.replace('\r\n', '\n').replace('\r', '\n')
    # Strip Feishu mentions like @_user_1, @_all, <at user_id="...">name</at>
    text = re.sub(r'<at\b[^>]*>.*?</at>', ' ', text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r'@_user_\d+|@_all', ' ', text)

    lines = text.split('\n')
    fresh_lines = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        # Handle two-line Gmail quote headers: "On Thu, Dec 3, 2026 ...\nwrote:"
        if re.match(r'^On\s+.+$', stripped, re.IGNORECASE) and i + 1 < len(lines) and re.match(r'^wrote:\s*$', lines[i + 1].strip(), re.IGNORECASE):
            break
        if _QUOTE_STOP_RE.match(line):
            break
        if _ALERT_SELF_MARKER_RE.search(line):
            break
        if stripped.startswith('>') or stripped.startswith('＞'):
            i += 1
            continue
        if _OUTBOUND_TEMPLATE_LINE_RE.search(line):
            i += 1
            continue
        fresh_lines.append(line)
        i += 1
    return '\n'.join(fresh_lines).strip()


_strip_quoted_reply = extract_fresh_reply_text


def extract_confirm_id(text: str) -> str | None:
    fresh = extract_fresh_reply_text(text)
    m = _CONFIRM_ID_RE.search(fresh)
    return m.group(1).upper() if m else None


_YES_WORD_RE = re.compile(r'(?<![A-Za-z])yes(?![A-Za-z])', re.IGNORECASE)
_NO_WORD_RE = re.compile(r'(?<![A-Za-z])no(?![A-Za-z])', re.IGNORECASE)
_EN_YES_NEGATION_RE = re.compile(r'(?<![A-Za-z])(?:not|never|don\'?t|do\s+not)\s+yes(?![A-Za-z])', re.IGNORECASE)
_EN_NO_DOUBLE_NEG_RE = re.compile(r'(?<![A-Za-z])(?:not|never)\s+no(?![A-Za-z])', re.IGNORECASE)
_MOBILE_SIG_LINE_RE = re.compile(r'^\s*(?:Get\s+Outlook\s+for\s+\S+|Sent\s+from\s+my\s+|发自我的\s*(?:iPhone|iPad|手机|网易邮箱|QQ邮箱))', re.IGNORECASE)


def _strip_mobile_signature(fresh: str) -> str:
    kept = [ln for ln in fresh.split('\n') if not _MOBILE_SIG_LINE_RE.match(ln)]
    return '\n'.join(kept).strip()


def _is_strict_reject_reply(reply_text: str) -> bool:
    """Return True ONLY when the user's fresh unquoted reply explicitly declines the rebalance
    (e.g. 'No', 'NO', 'no', '不接受', '不接受调仓内容', '不接受调仓', '拒绝调仓', '放弃调仓', '今日不调仓')
    and is NOT negated (e.g. '并不是不接受')."""
    fresh = _strip_mobile_signature(extract_fresh_reply_text(reply_text))
    if not fresh:
        return False
    compact = re.sub(r'[\s，。！？、,.!?:：;；"\'“”‘’「」『』【】\[\]()（）~～\-]+', '', fresh)
    for neg in _REJECT_NEGATIONS:
        if neg in compact:
            return False
    if _EN_NO_DOUBLE_NEG_RE.search(fresh):
        return False
    for pat in _REJECT_PATTERNS:
        if pat in compact:
            return True
    if _NO_WORD_RE.search(fresh):
        return True
    return False


is_reject_reply = _is_strict_reject_reply


def is_received_ack(text: str) -> bool:
    """Return True ONLY when the user's fresh reply text confirms acceptance with
    '收到' or whole-word 'yes' / 'Yes' / 'YES', and is NOT negated or a rejection reply."""
    if _is_strict_reject_reply(text):
        return False
    fresh = _strip_mobile_signature(extract_fresh_reply_text(text))
    if not fresh:
        return False
    compact = re.sub(r'[\s，。！？、,.!?:：;；"\'“”‘’「」『』【】\[\]()（）~～\-]+', '', fresh)
    has_zh_ack = '收到' in compact
    has_en_ack = bool(_YES_WORD_RE.search(fresh)) and not bool(_EN_YES_NEGATION_RE.search(fresh))
    if not has_zh_ack and not has_en_ack:
        return False
    for neg in _NEGATION_PATTERNS:
        if neg in compact:
            return False
    return True


def _build_trade_confirm_message(
    *,
    confirm_id: str,
    action: str,
    symbol: str,
    name: str,
    price: float,
    quantity: int,
    normalized_legs: list[dict] | None = None,
    strategy_id: str = '',
    strategy_title: str = '',
    reason: str = '',
    resend_no: int = 0,
) -> tuple[str, str]:
    tag = _ACTION_LABELS[action]
    base_subject = f"[RoofTop Lab · 交易提醒] {tag}{name}({symbol}) 确认号 {confirm_id}"
    subject = f"[3分钟未确认重发 #{resend_no}] {base_subject}" if resend_no > 0 else base_subject

    lines = [f"操作方向：{tag}"]
    if strategy_title or strategy_id:
        lines.append(f"关联盯盘策略：{strategy_title or strategy_id}（{strategy_id or '未指定'}）")
    if normalized_legs:
        lines.append('调仓明细：')
        for leg in normalized_legs:
            lt = _ACTION_LABELS.get(leg['action'], leg['action'])
            lines.append(f"- {lt} {leg['name']}({leg['symbol']})：{leg['price']:.4f} × {leg['quantity']} 股（约 ¥{leg['price'] * leg['quantity']:,.2f}）")
    else:
        lines.append(f"标的：{name}（{symbol}）")
        lines.append(f"参考价 × 数量：{price:.4f} × {quantity} 股（约 ¥{price * quantity:,.2f}）")
    if reason:
        lines.append(f"触发原因：{reason}")
    lines.append(f"确认编号：{confirm_id}")
    lines.append('')
    lines.append(
        f"⚠️ 请在完成操作后直接回复「收到」或「yes / YES」（亦可回复「收到 {confirm_id}」），客户端读取后才会同步更新盯盘仓位；"
        f"如不接受本次调仓，请直接回复「不接受」或「no / NO」（亦支持「不接受调仓内容」），今日持仓将保持不变，并在下一交易日继续按策略运行判断。"
    )
    return subject, '\n'.join(lines)


def _deliver_trade_notification(
    *,
    confirm_id: str,
    strategy_id: str,
    strategy_title: str,
    action: str,
    symbol: str,
    name: str,
    price: float,
    quantity: int,
    normalized_legs: list[dict] | None,
    reason: str,
    subject: str,
    body: str,
    expires_iso: str,
    requested=None,
    allow_dry_record: bool = False,
    resend_no: int = 0,
    send_count: int = 1,
    event_now_iso: str | None = None,
) -> list[dict]:
    c = config()
    st = smtp_status()
    skip_official_probe = isinstance(requested, list) and (
        len(requested) == 0
        or all(str(ch).strip().lower() not in ('official_wechat', 'official_email') for ch in requested)
    )
    off = _empty_official_bindings() if skip_official_probe else official_bindings(timeout=6.0)
    owx = off.get('official_wechat') or {}
    oem = off.get('official_email') or {}
    available = {
        'official_wechat': bool(owx.get('available') and owx.get('bound') and owx.get('enabled')),
        'official_email': bool(oem.get('available') and oem.get('bound') and oem.get('enabled')),
        'email': bool(c['enabled'] and st['configured']),
        'feishu': bool(c.get('feishu_enabled') and st['feishu_configured']),
        'wechat': bool(c.get('wechat_enabled') and st['wechat_configured']),
    }
    if isinstance(requested, list):
        if requested:
            targets = [
                str(ch).strip().lower()
                for ch in requested
                if str(ch).strip().lower() in available and available[str(ch).strip().lower()]
            ]
        else:
            targets = []
    else:
        targets = [ch for ch in ('official_wechat', 'official_email', 'wechat', 'email', 'feishu') if available[ch]]

    if not targets and not allow_dry_record:
        raise ValueError('当前未绑定或未启用任何通知通道（官方微信/官方邮箱/自定义邮箱/自定义飞书），请先在「盯盘通知设置」完成绑定')

    ts_iso = event_now_iso or now().isoformat()
    dedupe_tag = f'{confirm_id}:r{resend_no}' if resend_no > 0 else confirm_id
    deliveries: list[dict] = []
    sent_ok = 0

    # Scheme 1 & Scheme 2: Data Backend unified official delivery
    official_targets = [ch for ch in targets if ch in ('official_wechat', 'official_email')]
    if official_targets:
        t0_off = time.perf_counter()
        from . import data_backend_client
        backend_req = {
            'confirm_id': confirm_id,
            'channels': official_targets,
            'strategy_id': strategy_id,
            'strategy_title': strategy_title,
            'action': action,
            'symbol': symbol,
            'name': name,
            'price': price,
            'quantity': quantity,
            'rebalance_legs': normalized_legs,
            'reason': reason,
            'subject': subject,
            'body': body,
            'expires_at': expires_iso,
            'is_resend': bool(resend_no > 0),
            'send_count': int(send_count),
        }
        try:
            b_res = data_backend_client.request('/v1/notifications/dispatch', body=backend_req, timeout=15)
            latency_ms = int((time.perf_counter() - t0_off) * 1000)
            b_deliveries = b_res.get('deliveries') if isinstance(b_res, dict) else None
            by_ch: dict[str, dict] = {}
            if isinstance(b_deliveries, list):
                for item in b_deliveries:
                    if isinstance(item, dict):
                        k = str(item.get('channel') or '').strip().lower()
                        if k:
                            by_ch[k] = item
            for ch in official_targets:
                ch_code = ch.upper()
                dedupe = f'trade-confirm:{dedupe_tag}:{ch}'
                default_rec = '官方微信公众号代发' if ch == 'official_wechat' else (oem.get('email') or '官方通知邮箱代发')
                item = by_ch.get(ch) or by_ch.get(ch_code.lower())
                if item is not None:
                    item_status = str(item.get('status') or 'SENT').upper()
                    rec_label = str(item.get('recipient') or default_rec)
                    if item_status in ('SENT', 'OK', 'QUEUED'):
                        with closing(connect()) as db, db:
                            db.execute(
                                '''INSERT INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,sent_at,recipient,attempts)
                                VALUES(?,?,?,?,?,?,?,?,1)''',
                                (dedupe, ch_code, subject, body, 'SENT', ts_iso, ts_iso, rec_label),
                            )
                        deliveries.append({
                            'channel': ch_code,
                            'status': 'SENT',
                            'latency_ms': int(item.get('latency_ms') or latency_ms),
                            'message_id': str(item.get('message_id') or ''),
                        })
                        sent_ok += 1
                    else:
                        err_str = str(item.get('error') or '官方代发投递失败')
                        with closing(connect()) as db, db:
                            db.execute(
                                '''INSERT INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,error,recipient,attempts)
                                VALUES(?,?,?,?,?,?,?,?,1)''',
                                (dedupe, ch_code, subject, body, 'FAILED', ts_iso, err_str, rec_label),
                            )
                        deliveries.append({'channel': ch_code, 'status': 'FAILED', 'error': err_str})
                else:
                    if isinstance(b_res, dict) and b_res.get('ok') is False:
                        err_str = str(b_res.get('error') or b_res.get('message') or '官方代发投递失败')
                        with closing(connect()) as db, db:
                            db.execute(
                                '''INSERT INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,error,recipient,attempts)
                                VALUES(?,?,?,?,?,?,?,?,1)''',
                                (dedupe, ch_code, subject, body, 'FAILED', ts_iso, err_str, default_rec),
                            )
                        deliveries.append({'channel': ch_code, 'status': 'FAILED', 'error': err_str})
                    else:
                        with closing(connect()) as db, db:
                            db.execute(
                                '''INSERT INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,sent_at,recipient,attempts)
                                VALUES(?,?,?,?,?,?,?,?,1)''',
                                (dedupe, ch_code, subject, body, 'SENT', ts_iso, ts_iso, default_rec),
                            )
                        deliveries.append({'channel': ch_code, 'status': 'SENT', 'latency_ms': latency_ms, 'message_id': ''})
                        sent_ok += 1
        except Exception as exc:
            err_str = f'{type(exc).__name__}: {exc}'
            for ch in official_targets:
                ch_code = ch.upper()
                dedupe = f'trade-confirm:{dedupe_tag}:{ch}'
                rec_label = '官方微信公众号代发' if ch == 'official_wechat' else (oem.get('email') or '官方通知邮箱代发')
                with closing(connect()) as db, db:
                    db.execute(
                        '''INSERT INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,error,recipient,attempts)
                        VALUES(?,?,?,?,?,?,?,?,1)''',
                        (dedupe, ch_code, subject, body, 'FAILED', ts_iso, err_str, rec_label),
                    )
                deliveries.append({'channel': ch_code, 'status': 'FAILED', 'error': err_str})

    # Scheme 3 & Scheme 4 (plus legacy local wechat): direct local delivery, NEVER touches Data Backend
    local_targets = [ch for ch in targets if ch not in ('official_wechat', 'official_email')]
    for ch in local_targets:
        t0 = time.perf_counter()
        dedupe = f'trade-confirm:{dedupe_tag}:{ch}'
        try:
            if ch == 'email':
                domain = c['user'].split('@')[1] if '@' in str(c['user']) else 'rooftop.local'
                orig_mid = f'<rooftop-confirm-{confirm_id}@{domain}>'
                cur_mid = f'<rooftop-confirm-{confirm_id}-r{resend_no}@{domain}>' if resend_no > 0 else orig_mid
                extra_hdrs = {'In-Reply-To': orig_mid, 'References': orig_mid} if resend_no > 0 else None
                msg_id = _send_email_smtp(
                    c,
                    c['recipient'],
                    subject,
                    body,
                    message_id=cur_mid,
                    dedupe_key=dedupe,
                    extra_headers=extra_hdrs,
                )
                rec_label = c['recipient']
                ch_code = 'EMAIL'
            elif ch == 'feishu':
                msg_id = _push_feishu(c, subject, body)
                rec_label = '飞书自建应用机器人' if c.get('feishu_mode') == 'app_bot' else '飞书官方Webhook'
                ch_code = 'FEISHU'
            else:
                msg_id = _push_wechat_official(c, subject, body)
                rec_label = '微信/企微官方通道'
                ch_code = 'WECHAT'
            latency_ms = int((time.perf_counter() - t0) * 1000)
            with closing(connect()) as db, db:
                db.execute(
                    '''INSERT INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,sent_at,recipient,attempts)
                    VALUES(?,?,?,?,?,?,?,?,1)''',
                    (dedupe, ch_code, subject, body, 'SENT', ts_iso, ts_iso, rec_label),
                )
            deliveries.append({'channel': ch_code, 'status': 'SENT', 'latency_ms': latency_ms, 'message_id': msg_id or ''})
            sent_ok += 1
        except Exception as exc:
            ch_code = ch.upper()
            err_str = f'{type(exc).__name__}: {exc}'
            with closing(connect()) as db, db:
                db.execute(
                    '''INSERT INTO alert_outbox(dedupe_key,channel,subject,body,status,created_at,error,recipient,attempts)
                    VALUES(?,?,?,?,?,?,?,?,1)''',
                    (dedupe, ch_code, subject, body, 'FAILED', ts_iso, err_str, ch_code),
                )
            deliveries.append({'channel': ch_code, 'status': 'FAILED', 'error': err_str})

    if targets and sent_ok == 0 and not allow_dry_record:
        err_summary = '；'.join(f"{d['channel']}: {d.get('error')}" for d in deliveries)
        raise ValueError(f'所有通知通道推送均失败：{err_summary}')
    return deliveries


def dispatch_trade_alert(req: dict, *, now_dt: datetime | None = None) -> dict:
    """Send a BUY/SELL/REBALANCE alert to all enabled & configured channels and record it
    in `trade_confirm_queue` as AWAITING_CONFIRM with position_applied=0.

    CRITICAL: Never mutates `user_watch_strategies` or any portfolio position until the user
    explicitly replies '收到' and `confirm_trade_alert()` processes it.
    """
    setup()
    req = req or {}
    action = str(req.get('action') or 'BUY').strip().upper()
    if action not in ('BUY', 'SELL', 'REBALANCE'):
        raise ValueError('操作类型仅支持 BUY / SELL / REBALANCE')

    rebalance_legs = req.get('rebalance_legs')
    normalized_legs = None
    if isinstance(rebalance_legs, list) and rebalance_legs:
        normalized_legs = []
        for leg in rebalance_legs:
            if not isinstance(leg, dict):
                continue
            la = str(leg.get('action') or 'BUY').strip().upper()
            if la not in ('BUY', 'SELL'):
                raise ValueError('调仓明细操作仅支持 BUY / SELL')
            lsym = str(leg.get('symbol') or '').strip()
            lname = str(leg.get('name') or lsym).strip()
            lpx = float(leg.get('price') or 0.0)
            lqty = int(leg.get('quantity') or 0)
            if not lsym or lpx <= 0 or lqty <= 0:
                raise ValueError('调仓明细须包含有效标的、价格和数量')
            normalized_legs.append({'action': la, 'symbol': lsym, 'name': lname, 'price': lpx, 'quantity': lqty})

    symbol = str(req.get('symbol') or '').strip()
    name = str(req.get('name') or symbol).strip()
    price = float(req.get('price') or 0.0)
    quantity = int(req.get('quantity') or 0)

    if action != 'REBALANCE':
        if not symbol or price <= 0 or quantity <= 0:
            raise ValueError('请填写有效的标的代码、价格（>0）和数量（>0）')
    else:
        if normalized_legs:
            if not symbol:
                symbol = normalized_legs[0]['symbol']
                name = normalized_legs[0]['name']
            if price <= 0:
                price = normalized_legs[0]['price']
            if quantity <= 0:
                quantity = normalized_legs[0]['quantity']
        else:
            if not symbol or price <= 0 or quantity <= 0:
                raise ValueError('调仓提醒须提供 rebalance_legs 明细或有效标的/价格/数量')

    strategy_id = str(req.get('strategy_id') or '').strip().removeprefix('watch-')
    strategy_title = str(req.get('strategy_title') or '').strip()
    reason = str(req.get('reason') or '').strip()
    lifetime = int(req.get('lifetime') or 86400)
    allow_dry_record = bool(req.get('allow_dry_record', False))

    eval_now_utc = _parse_iso_utc(now_dt) or now()
    created_iso = eval_now_utc.isoformat()
    raw_expires = req.get('expires_at')
    parsed_exp = _parse_iso_utc(raw_expires) if raw_expires else None
    expires_iso = parsed_exp.isoformat() if parsed_exp is not None else (eval_now_utc + timedelta(seconds=lifetime)).isoformat()
    today_cn = str(req.get('trade_date') or '').strip()[:10] or eval_now_utc.astimezone(CN_TZ).strftime('%Y-%m-%d')

    confirm_id = f"TR-{uuid.uuid4().hex[:6].upper()}"
    subject, body = _build_trade_confirm_message(
        confirm_id=confirm_id,
        action=action,
        symbol=symbol,
        name=name,
        price=price,
        quantity=quantity,
        normalized_legs=normalized_legs,
        strategy_id=strategy_id,
        strategy_title=strategy_title,
        reason=reason,
        resend_no=0,
    )

    deliveries = _deliver_trade_notification(
        confirm_id=confirm_id,
        strategy_id=strategy_id,
        strategy_title=strategy_title,
        action=action,
        symbol=symbol,
        name=name,
        price=price,
        quantity=quantity,
        normalized_legs=normalized_legs,
        reason=reason,
        subject=subject,
        body=body,
        expires_iso=expires_iso,
        requested=req.get('channels'),
        allow_dry_record=allow_dry_record,
        resend_no=0,
        send_count=1,
        event_now_iso=created_iso,
    )

    with closing(connect()) as db, db:
        db.execute(
            '''INSERT INTO trade_confirm_queue(
                confirm_id, strategy_id, strategy_title, action, symbol, name,
                price, quantity, rebalance_legs_json, reason,
                status, position_applied, channels_dispatched_json,
                message_subject, message_body, created_at, expires_at,
                last_sent_at, send_count, trade_date
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (
                confirm_id,
                strategy_id,
                strategy_title,
                action,
                symbol,
                name,
                price,
                quantity,
                json.dumps(normalized_legs, ensure_ascii=False) if normalized_legs else None,
                reason,
                'AWAITING_CONFIRM',
                0,
                json.dumps(deliveries, ensure_ascii=False),
                subject,
                body,
                created_iso,
                expires_iso,
                created_iso,
                1,
                today_cn,
            ),
        )
    service.wake.set()
    return {
        'confirm_id': confirm_id,
        'strategy_id': strategy_id,
        'strategy_title': strategy_title,
        'action': action,
        'symbol': symbol,
        'name': name,
        'price': price,
        'quantity': quantity,
        'rebalance_legs': normalized_legs,
        'reason': reason,
        'status': 'AWAITING_CONFIRM',
        'position_applied': False,
        'channels_dispatched': deliveries,
        'deliveries': deliveries,
        'message_subject': subject,
        'message_body': body,
        'created_at': created_iso,
        'expires_at': expires_iso,
        'last_sent_at': created_iso,
        'send_count': 1,
        'trade_date': today_cn,
    }


def resend_trade_alert(confirm_id: str, *, now_dt: datetime | None = None) -> dict:
    """Re-send an active `AWAITING_CONFIRM` notification across configured channels with subject
    prefixed `[3分钟未确认重发 #N]`, keeping the exact same `confirm_id`, incrementing `send_count`,
    and updating `last_sent_at`.
    """
    setup()
    cid = str(confirm_id or '').strip().upper()
    if not cid:
        return {'resent': False, 'reason': 'MISSING_CONFIRM_ID'}

    eval_now_utc = _parse_iso_utc(now_dt) or now()
    now_utc_iso = eval_now_utc.isoformat()

    with closing(connect()) as db:
        row = db.execute(
            "SELECT * FROM trade_confirm_queue WHERE confirm_id=? AND status='AWAITING_CONFIRM'",
            (cid,),
        ).fetchone()
        if row is None:
            return {'resent': False, 'reason': 'NOT_AWAITING_CONFIRM', 'confirm_id': cid}
        target = dict(row)

    exp_dt = _parse_iso_utc(target.get('expires_at'))
    if exp_dt is not None and exp_dt <= eval_now_utc:
        with closing(connect()) as db, db:
            db.execute(
                "UPDATE trade_confirm_queue SET status='EXPIRED', position_applied=0 WHERE confirm_id=? AND status='AWAITING_CONFIRM'",
                (cid,),
            )
        return {'resent': False, 'reason': 'EXPIRED', 'confirm_id': cid}

    prev_count = max(1, int(target.get('send_count') or 1))
    new_count = prev_count + 1
    resend_no = new_count - 1
    normalized_legs = None
    if target.get('rebalance_legs_json'):
        try:
            normalized_legs = json.loads(target['rebalance_legs_json'])
        except Exception:
            normalized_legs = None

    subject, body = _build_trade_confirm_message(
        confirm_id=cid,
        action=str(target['action']),
        symbol=str(target['symbol']),
        name=str(target['name']),
        price=float(target.get('price') or 0.0),
        quantity=int(target.get('quantity') or 0),
        normalized_legs=normalized_legs,
        strategy_id=str(target.get('strategy_id') or ''),
        strategy_title=str(target.get('strategy_title') or ''),
        reason=str(target.get('reason') or ''),
        resend_no=resend_no,
    )

    deliveries = _deliver_trade_notification(
        confirm_id=cid,
        strategy_id=str(target.get('strategy_id') or ''),
        strategy_title=str(target.get('strategy_title') or ''),
        action=str(target['action']),
        symbol=str(target['symbol']),
        name=str(target['name']),
        price=float(target.get('price') or 0.0),
        quantity=int(target.get('quantity') or 0),
        normalized_legs=normalized_legs,
        reason=str(target.get('reason') or ''),
        subject=subject,
        body=body,
        expires_iso=str(target.get('expires_at') or ''),
        resend_no=resend_no,
        send_count=new_count,
        event_now_iso=now_utc_iso,
    )

    with closing(connect()) as db, db:
        db.execute(
            '''UPDATE trade_confirm_queue
               SET send_count=?,
                   last_sent_at=?,
                   channels_dispatched_json=?,
                   message_subject=?,
                   message_body=?
               WHERE confirm_id=? AND status='AWAITING_CONFIRM' ''',
            (new_count, now_utc_iso, json.dumps(deliveries, ensure_ascii=False), subject, body, cid),
        )
    service.wake.set()
    return {
        'resent': True,
        'confirm_id': cid,
        'send_count': new_count,
        'last_sent_at': now_utc_iso,
        'channels_dispatched': deliveries,
        'deliveries': deliveries,
        'message_subject': subject,
        'message_body': body,
        'expires_at': target.get('expires_at'),
    }


def _find_matching_pending_alert(
    db,
    explicit_id: str | None,
    replied_dt: datetime | None,
    ref_now_utc: datetime,
) -> dict | None:
    if explicit_id:
        row = db.execute(
            "SELECT * FROM trade_confirm_queue WHERE confirm_id=? AND status='AWAITING_CONFIRM'",
            (explicit_id,),
        ).fetchone()
        candidates = [row] if row is not None else []
    else:
        candidates = db.execute(
            "SELECT * FROM trade_confirm_queue WHERE status='AWAITING_CONFIRM' ORDER BY created_at DESC"
        ).fetchall()

    for r in candidates:
        exp_dt = _parse_iso_utc(r['expires_at'])
        if exp_dt is not None and exp_dt <= ref_now_utc:
            continue
        created_dt = _parse_iso_utc(r['created_at'])
        skew_sec = 120 if explicit_id else 15
        if replied_dt is None or created_dt is None or created_dt <= replied_dt + timedelta(seconds=skew_sec):
            return dict(r)
    return None


def confirm_trade_alert(
    confirm_id: str | None,
    *,
    channel: str,
    sender: str = '',
    reply_text: str = '',
    replied_at: str | None = None,
    now_dt: datetime | None = None,
) -> dict:
    """Confirm an AWAITING_CONFIRM trade alert ONLY when reply_text passes `is_received_ack()`.
    Applies the trade to `user_watch_strategies` via `overview_strategies.apply_confirmed_trade()`.
    """
    setup()
    if not is_received_ack(reply_text):
        return {'confirmed': False, 'reason': 'REPLY_NOT_RECEIVED_ACK', 'position_applied': False}

    fresh_text = extract_fresh_reply_text(reply_text)
    explicit_id = (str(confirm_id or '').strip().upper()) or extract_confirm_id(fresh_text)
    replied_dt = _parse_iso_utc(replied_at)
    ref_now_utc = _parse_iso_utc(now_dt) or replied_dt or now()
    now_iso = ref_now_utc.isoformat()

    with closing(connect()) as db, db:
        target = _find_matching_pending_alert(db, explicit_id, replied_dt, ref_now_utc)
        if target is None:
            return {'confirmed': False, 'reason': 'NO_MATCHING_PENDING_ALERT', 'position_applied': False}

        cid = target['confirm_id']
        changed = db.execute(
            '''UPDATE trade_confirm_queue
               SET status='CONFIRMED',
                   confirmed_at=?,
                   confirmed_channel=?,
                   confirmed_sender=?,
                   confirmed_reply_text=?
               WHERE confirm_id=? AND status='AWAITING_CONFIRM' ''',
            (now_iso, str(channel or '').upper(), str(sender or ''), fresh_text[:500], cid),
        ).rowcount
        if changed != 1:
            return {'confirmed': False, 'reason': 'ALREADY_CONFIRMED', 'position_applied': False}

        from . import overview_strategies
        legs = None
        if target.get('rebalance_legs_json'):
            try:
                legs = json.loads(target['rebalance_legs_json'])
            except Exception:
                legs = None
        apply_result = overview_strategies.apply_confirmed_trade(
            strategy_id=target.get('strategy_id') or '',
            action=target['action'],
            symbol=target['symbol'],
            name=target['name'],
            price=float(target.get('price') or 0.0),
            quantity=int(target.get('quantity') or 0),
            legs=legs,
            confirm_id=cid,
            conn=db,
        )
        applied_flag = 1 if apply_result.get('applied') else 0
        db.execute(
            'UPDATE trade_confirm_queue SET position_applied=?, apply_result_json=? WHERE confirm_id=?',
            (applied_flag, json.dumps(apply_result, ensure_ascii=False), cid),
        )

    return {
        'confirmed': True,
        'confirm_id': cid,
        'channel': str(channel or '').upper(),
        'sender': str(sender or ''),
        'reply_text': fresh_text,
        'confirmed_at': now_iso,
        'position_applied': bool(applied_flag),
        'apply_result': apply_result,
    }


def reject_trade_alert(
    confirm_id: str | None,
    *,
    channel: str,
    sender: str = '',
    reply_text: str = '',
    replied_at: str | None = None,
    now_dt: datetime | None = None,
    force_status: bool = False,
) -> dict:
    """Reject an AWAITING_CONFIRM trade alert when the user replies '不接受调仓内容' (or equivalent).
    Marks the row `status = 'REJECTED'`, `position_applied = 0`, leaves holdings & cash 100% unchanged,
    and records `declined_trade_date` so same-day auto-watch stays silent until the next trading day.
    """
    setup()
    if not force_status and not _is_strict_reject_reply(reply_text):
        return {'rejected': False, 'confirmed': False, 'reason': 'REPLY_NOT_REJECT', 'position_applied': False}

    fresh_text = extract_fresh_reply_text(reply_text) or str(reply_text or '').strip()
    explicit_id = (str(confirm_id or '').strip().upper()) or extract_confirm_id(fresh_text)
    replied_dt = _parse_iso_utc(replied_at)
    ref_now_utc = _parse_iso_utc(now_dt) or replied_dt or now()
    now_iso = ref_now_utc.isoformat()

    with closing(connect()) as db, db:
        target = _find_matching_pending_alert(db, explicit_id, replied_dt, ref_now_utc)
        if target is None:
            return {'rejected': False, 'confirmed': False, 'reason': 'NO_MATCHING_PENDING_ALERT', 'position_applied': False}

        cid = target['confirm_id']
        changed = db.execute(
            '''UPDATE trade_confirm_queue
               SET status='REJECTED',
                   position_applied=0,
                   confirmed_at=?,
                   confirmed_channel=?,
                   confirmed_sender=?,
                   confirmed_reply_text=?
               WHERE confirm_id=? AND status='AWAITING_CONFIRM' ''',
            (now_iso, str(channel or '').upper(), str(sender or ''), fresh_text[:500], cid),
        ).rowcount
        if changed != 1:
            return {'rejected': False, 'confirmed': False, 'reason': 'ALREADY_PROCESSED', 'position_applied': False}

        from . import overview_strategies
        declined_td = (
            str(target.get('trade_date') or '').strip()[:10]
            or ref_now_utc.astimezone(CN_TZ).strftime('%Y-%m-%d')
        )
        decline_result = overview_strategies.record_declined_trade(
            target.get('strategy_id') or '',
            confirm_id=cid,
            trade_date=declined_td,
            conn=db,
        )
        db.execute(
            'UPDATE trade_confirm_queue SET position_applied=0, apply_result_json=? WHERE confirm_id=?',
            (json.dumps(decline_result, ensure_ascii=False), cid),
        )

    return {
        'rejected': True,
        'confirmed': False,
        'status': 'REJECTED',
        'confirm_id': cid,
        'channel': str(channel or '').upper(),
        'sender': str(sender or ''),
        'reply_text': fresh_text,
        'confirmed_at': now_iso,
        'position_applied': False,
        'apply_result': decline_result,
    }


def _derive_imap_host(smtp_host: str) -> str:
    host = str(smtp_host or '').strip().lower()
    if not host:
        return ''
    known = {
        'smtp.qq.com': 'imap.qq.com',
        'smtp.163.com': 'imap.163.com',
        'smtp.126.com': 'imap.126.com',
        'smtp.exmail.qq.com': 'imap.exmail.qq.com',
        'smtp.gmail.com': 'imap.gmail.com',
        'smtp.sina.com': 'imap.sina.com',
        'smtp.office365.com': 'outlook.office365.com',
        'smtp-mail.outlook.com': 'outlook.office365.com',
    }
    if host in known:
        return known[host]
    if host.startswith('smtp.'):
        return 'imap.' + host[5:]
    return host


def _extract_email_text(msg) -> str:
    if msg.is_multipart():
        plain_parts = []
        html_parts = []
        for part in msg.walk():
            if part.get_content_maintype() == 'multipart':
                continue
            disp = str(part.get_content_disposition() or '').lower()
            if disp == 'attachment':
                continue
            ctype = part.get_content_type()
            try:
                content = part.get_content()
            except Exception:
                raw = part.get_payload(decode=True) or b''
                charset = part.get_content_charset() or 'utf-8'
                content = raw.decode(charset, errors='replace')
            if not isinstance(content, str):
                continue
            if ctype == 'text/plain':
                plain_parts.append(content)
            elif ctype == 'text/html':
                html_parts.append(content)
        if plain_parts:
            return '\n'.join(plain_parts)
        if html_parts:
            html = '\n'.join(html_parts)
            html = re.sub(r'<br\s*/?>|</p>|</div>', '\n', html, flags=re.IGNORECASE)
            return re.sub(r'<[^>]+>', '', html)
        return ''
    try:
        content = msg.get_content()
        if isinstance(content, str):
            if msg.get_content_type() == 'text/html':
                content = re.sub(r'<br\s*/?>|</p>|</div>', '\n', content, flags=re.IGNORECASE)
                content = re.sub(r'<[^>]+>', '', content)
            return content
    except Exception:
        pass
    raw = msg.get_payload(decode=True) or b''
    return raw.decode(msg.get_content_charset() or 'utf-8', errors='replace')


def _discover_imap_boxes(imap_client) -> list[str]:
    """Return INBOX plus any RFC 6154 \\Sent mailbox so replies sent from the same
    account (or an alias like 163/QQ/Gmail Sent folders) are also read cleanly."""
    boxes = ['INBOX']
    try:
        typ, lines = imap_client.list()
        if typ == 'OK' and lines:
            for raw_line in lines:
                line = raw_line.decode('utf-8', errors='replace') if isinstance(raw_line, (bytes, bytearray)) else str(raw_line)
                if '\\Sent' in line or '\\sent' in line.lower():
                    m = re.search(r'"([^"]+)"\s*$', line)
                    folder = f'"{m.group(1)}"' if m else line.rsplit(' ', 1)[-1].strip()
                    if folder and folder not in boxes:
                        boxes.append(folder)
    except Exception:
        pass
    return boxes


def _poll_email_imap_replies(c: dict, pending_rows: list[dict], *, now_dt: datetime | None = None) -> list[dict]:
    if not pending_rows:
        return []
    if not c.get('imap_enabled', True) or not c.get('enabled') or not c.get('user'):
        return []
    password = _get_secret(c, 'password_dpapi', 'ARGUS_SMTP_PASSWORD')
    if not password:
        return []
    imap_host = str(c.get('imap_host') or '').strip() or _derive_imap_host(c.get('host', ''))
    imap_port = int(c.get('imap_port') or 993)
    if not imap_host:
        return []

    earliest_dt = min(
        (_parse_iso_utc(r['created_at']) or now() for r in pending_rows),
        default=now(),
    )
    allowed_senders = {s.strip().lower() for s in (c.get('recipient', ''), c.get('user', '')) if s and s.strip()}
    confirmed = []

    imap_client = imaplib.IMAP4_SSL(imap_host, imap_port, timeout=12)
    try:
        imap_client.login(c['user'], password)
        # RFC 2971 IMAP ID: required by NetEase (163/126/yeah.net) before SELECT/EXAMINE
        try:
            if 'ID' not in imaplib.Commands:
                imaplib.Commands['ID'] = ('AUTH', 'SELECTED')
            if hasattr(imap_client, '_simple_command'):
                safe_user = str(c['user']).replace('"', '')
                imap_client._simple_command(
                    'ID',
                    f'("name" "RoofTopInvestment" "version" "0.5" "vendor" "RoofTop" "contact" "{safe_user}")',
                )
        except Exception:
            pass
        since_str = (earliest_dt - timedelta(days=1)).strftime('%d-%b-%Y')
        seen_msg_ids: set[str] = set()
        for box in _discover_imap_boxes(imap_client):
            sel_res = imap_client.select(box, readonly=True)
            if isinstance(sel_res, tuple) and sel_res and isinstance(sel_res[0], str) and sel_res[0] != 'OK':
                if box == 'INBOX':
                    raise RuntimeError(f'IMAP INBOX 打开失败：{sel_res[0]} {sel_res[1] if len(sel_res) > 1 else ""}')
                continue
            typ, data = imap_client.search(None, 'SINCE', since_str)
            if typ != 'OK' or not data or not data[0]:
                typ, data = imap_client.search(None, 'ALL')
            nums = (data[0].split() if typ == 'OK' and data and data[0] else [])[-20:]
            for num in reversed(nums):
                ftyp, fdata = imap_client.fetch(num, '(RFC822)')
                if ftyp != 'OK' or not fdata:
                    continue
                raw_bytes = None
                for part in fdata:
                    if isinstance(part, tuple) and len(part) >= 2 and isinstance(part[1], (bytes, bytearray)):
                        raw_bytes = bytes(part[1])
                        break
                if not raw_bytes:
                    continue
                msg = email.message_from_bytes(raw_bytes, policy=email.policy.default)
                # NEVER treat our own outbound alerts as user replies
                if str(msg.get('X-Alert-Role') or '').strip().lower() == 'outbound-trade-alert':
                    continue
                msg_id_hdr = str(msg.get('Message-ID') or '').strip().lower()
                if msg_id_hdr.startswith('<rooftop-') or msg_id_hdr.startswith('<izhitou-'):
                    continue
                if msg_id_hdr and msg_id_hdr in seen_msg_ids:
                    continue
                if msg_id_hdr:
                    seen_msg_ids.add(msg_id_hdr)
                sender_addr = email.utils.parseaddr(str(msg.get('From') or ''))[1].strip().lower()
                if allowed_senders and sender_addr not in allowed_senders:
                    continue
                msg_dt = None
                date_hdr = msg.get('Date')
                if date_hdr:
                    try:
                        parsed_dt = email.utils.parsedate_to_datetime(str(date_hdr))
                        msg_dt = parsed_dt.astimezone(timezone.utc) if parsed_dt.tzinfo else parsed_dt.replace(tzinfo=timezone.utc)
                    except Exception:
                        msg_dt = None
                if msg_dt is not None and msg_dt < earliest_dt - timedelta(seconds=120):
                    continue
                body_text = _extract_email_text(msg)
                is_rej = _is_strict_reject_reply(body_text)
                is_ack = (not is_rej) and is_received_ack(body_text)
                if not is_rej and not is_ack:
                    continue
                hdr_cid = extract_confirm_id(body_text)
                if not hdr_cid:
                    for hdr_val in (
                        str(msg.get('Subject') or ''),
                        str(msg.get('In-Reply-To') or ''),
                        str(msg.get('References') or ''),
                        body_text,
                    ):
                        m_id = _CONFIRM_ID_RE.search(hdr_val)
                        if m_id:
                            hdr_cid = m_id.group(1).upper()
                            break
                if is_rej:
                    res = reject_trade_alert(
                        hdr_cid,
                        channel='EMAIL_IMAP',
                        sender=sender_addr,
                        reply_text=body_text,
                        replied_at=msg_dt.isoformat() if msg_dt else None,
                        now_dt=now_dt,
                    )
                    if res.get('rejected'):
                        confirmed.append(res)
                else:
                    res = confirm_trade_alert(
                        hdr_cid,
                        channel='EMAIL_IMAP',
                        sender=sender_addr,
                        reply_text=body_text,
                        replied_at=msg_dt.isoformat() if msg_dt else None,
                        now_dt=now_dt,
                    )
                    if res.get('confirmed'):
                        confirmed.append(res)
    finally:
        try:
            imap_client.logout()
        except Exception:
            pass
    return confirmed


_poll_imap_confirmations = _poll_email_imap_replies


def _extract_feishu_message_text(item: dict) -> str:
    body = item.get('body') or {}
    content = body.get('content')
    if not content:
        return ''
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
        except Exception:
            return content
    elif isinstance(content, dict):
        parsed = content
    else:
        return ''
    if isinstance(parsed, dict):
        if isinstance(parsed.get('text'), str):
            return parsed['text']
        # Rich post message fallback
        parts = []
        for lang_val in parsed.values():
            if isinstance(lang_val, dict):
                if lang_val.get('title'):
                    parts.append(str(lang_val['title']))
                for para in lang_val.get('content') or []:
                    if isinstance(para, list):
                        for elem in para:
                            if isinstance(elem, dict) and elem.get('text'):
                                parts.append(str(elem['text']))
        if parts:
            return '\n'.join(parts)
    return ''


def _poll_feishu_replies(c: dict, pending_rows: list[dict], *, now_dt: datetime | None = None) -> list[dict]:
    if not pending_rows:
        return []
    if not c.get('feishu_enabled') or c.get('feishu_mode') != 'app_bot':
        return []
    app_id = str(c.get('feishu_app_id') or '').strip()
    chat_id = str(c.get('feishu_chat_id') or '').strip()
    app_secret = _get_secret(c, 'feishu_secret_dpapi', 'ARGUS_FEISHU_SECRET')
    if not app_id or not app_secret or not chat_id.startswith('oc_'):
        return []

    earliest_dt = min(
        (_parse_iso_utc(r['created_at']) or now() for r in pending_rows),
        default=now(),
    )
    start_sec = max(0, int(earliest_dt.timestamp()) - 120)
    token = _get_feishu_tenant_token(app_id, app_secret)
    url = (
        f"https://open.feishu.cn/open-apis/im/v1/messages"
        f"?container_id_type=chat&container_id={urllib.parse.quote(chat_id)}"
        f"&start_time={start_sec}&sort_type=ByCreateTimeDesc&page_size=20"
    )
    req = urllib.request.Request(
        url,
        headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json; charset=utf-8'},
        method='GET',
    )
    with urllib.request.urlopen(req, timeout=8, context=ssl.create_default_context()) as resp:
        res_json = json.loads(resp.read().decode('utf-8') or '{}')
    if res_json.get('code', 0) != 0:
        raise RuntimeError(f"飞书读取群消息失败：{res_json.get('msg') or res_json.get('code')}")

    items = (res_json.get('data') or {}).get('items') or []
    confirmed = []
    # Process chronologically (oldest first) so earlier replies match earlier pending alerts
    for item in reversed(items):
        sender = item.get('sender') or {}
        if sender.get('sender_type') != 'user':
            continue
        ct_raw = str(item.get('create_time') or '').strip()
        msg_dt = None
        if ct_raw.isdigit():
            val = int(ct_raw)
            msg_dt = datetime.fromtimestamp(val / 1000.0 if val > 10**11 else val, tz=timezone.utc)
        if msg_dt is not None and msg_dt < earliest_dt - timedelta(seconds=120):
            continue
        text = _extract_feishu_message_text(item)
        is_rej = _is_strict_reject_reply(text)
        is_ack = (not is_rej) and is_received_ack(text)
        if not is_rej and not is_ack:
            continue
        if is_rej:
            res = reject_trade_alert(
                None,
                channel='FEISHU_BOT',
                sender=str(sender.get('id') or 'feishu_user'),
                reply_text=text,
                replied_at=msg_dt.isoformat() if msg_dt else None,
                now_dt=now_dt,
            )
            if res.get('rejected'):
                confirmed.append(res)
        else:
            res = confirm_trade_alert(
                None,
                channel='FEISHU_BOT',
                sender=str(sender.get('id') or 'feishu_user'),
                reply_text=text,
                replied_at=msg_dt.isoformat() if msg_dt else None,
                now_dt=now_dt,
            )
            if res.get('confirmed'):
                confirmed.append(res)
    return confirmed


_poll_feishu_app_confirmations = _poll_feishu_replies


def _pending_confirm_rows(*, now_dt: datetime | None = None) -> list[dict]:
    ref_now = _parse_iso_utc(now_dt) or now()
    out = []
    with closing(connect()) as db:
        for r in db.execute(
            "SELECT * FROM trade_confirm_queue WHERE status='AWAITING_CONFIRM' ORDER BY created_at ASC"
        ).fetchall():
            exp_dt = _parse_iso_utc(r['expires_at'])
            if exp_dt is not None and exp_dt <= ref_now:
                continue
            out.append(dict(r))
    return out


def _row_has_official_dispatch(row: dict) -> bool:
    try:
        items = json.loads(row.get('channels_dispatched_json') or '[]')
    except Exception:
        return False
    return any(
        isinstance(d, dict) and str(d.get('channel') or '').strip().upper() in ('OFFICIAL_WECHAT', 'OFFICIAL_EMAIL')
        for d in items
    )


def _poll_official_backend_confirmations(
    pending_rows: list[dict],
    *,
    now_dt: datetime | None = None,
) -> list[dict]:
    if not pending_rows:
        return []
    pending_ids = {str(r['confirm_id']).strip().upper() for r in pending_rows if r.get('confirm_id')}
    if not pending_ids:
        return []
    has_official_pending = any(_row_has_official_dispatch(r) for r in pending_rows)
    from . import data_backend_client
    try:
        raw = data_backend_client.request('/v1/notifications/confirmations?poll=1', timeout=10)
    except Exception:
        if has_official_pending:
            raise
        return []

    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        items = raw.get('confirmations') or raw.get('items') or raw.get('trade_confirmations') or []
    else:
        items = []

    events = []
    handled_ids: set[str] = set()
    for row in items:
        if not isinstance(row, dict):
            continue
        st_up = str(row.get('status') or '').strip().upper()
        cid = str(row.get('confirm_id') or '').strip().upper()
        if not cid or cid not in pending_ids or cid in handled_ids:
            continue
        ch = str(row.get('confirmed_channel') or row.get('channel') or 'OFFICIAL_BACKEND').strip().upper()
        sender = str(row.get('confirmed_sender') or row.get('sender') or '').strip()
        raw_reply = str(row.get('confirmed_reply_text') or row.get('reply_text') or '').strip()
        replied_at = row.get('confirmed_at') or row.get('replied_at')

        if st_up in ('REJECTED', 'DECLINED') or _is_strict_reject_reply(raw_reply):
            res = reject_trade_alert(
                cid,
                channel=ch,
                sender=sender,
                reply_text=raw_reply or '不接受调仓内容',
                replied_at=replied_at,
                now_dt=now_dt,
                force_status=True,
            )
            if res.get('rejected'):
                handled_ids.add(cid)
                events.append(res)
        elif st_up == 'CONFIRMED':
            res = confirm_trade_alert(
                cid,
                channel=ch,
                sender=sender,
                reply_text=raw_reply or '收到',
                replied_at=replied_at,
                now_dt=now_dt,
            )
            if res.get('confirmed'):
                handled_ids.add(cid)
                events.append(res)

    if isinstance(raw, dict) and isinstance(raw.get('rejected_ids'), list):
        for rcid in raw.get('rejected_ids') or []:
            cid = str(rcid or '').strip().upper()
            if not cid or cid not in pending_ids or cid in handled_ids:
                continue
            res = reject_trade_alert(
                cid,
                channel='OFFICIAL_BACKEND',
                sender='',
                reply_text='不接受调仓内容',
                now_dt=now_dt,
                force_status=True,
            )
            if res.get('rejected'):
                handled_ids.add(cid)
                events.append(res)

    return events


_poll_official_confirmations = _poll_official_backend_confirmations


def poll_inbound_confirmations(*, now_dt: datetime | None = None) -> dict:
    setup()
    pending = _pending_confirm_rows(now_dt=now_dt)
    _POLLER_STATE['last_poll_at'] = (_parse_iso_utc(now_dt) or now()).isoformat()
    if not pending:
        _POLLER_STATE['last_poll_error'] = None
        return {
            'polled': True,
            'pending_before': 0,
            'confirmed': [],
            'confirmed_count': 0,
            'rejected': [],
            'rejected_count': 0,
            'errors': [],
        }

    c = config()
    events = []
    errors = []

    # 1. Scheme 1 & Scheme 2: Data Backend confirmations (Official WeChat + Official Email)
    try:
        events.extend(_poll_official_backend_confirmations(pending, now_dt=now_dt))
    except Exception as exc:
        errors.append(f'OFFICIAL_BACKEND: {type(exc).__name__}: {exc}')

    # 2. Scheme 3: Local direct Email IMAP
    remaining = _pending_confirm_rows(now_dt=now_dt)
    if remaining:
        try:
            events.extend(_poll_email_imap_replies(c, remaining, now_dt=now_dt))
        except Exception as exc:
            errors.append(f'EMAIL_IMAP: {type(exc).__name__}: {exc}')

    # 3. Scheme 4: Local direct Feishu App Bot
    remaining = _pending_confirm_rows(now_dt=now_dt)
    if remaining:
        try:
            events.extend(_poll_feishu_replies(c, remaining, now_dt=now_dt))
        except Exception as exc:
            errors.append(f'FEISHU_BOT: {type(exc).__name__}: {exc}')

    confirmed = [e for e in events if e.get('confirmed')]
    rejected = [e for e in events if e.get('rejected')]
    _POLLER_STATE['last_poll_error'] = '；'.join(errors) if errors else None
    return {
        'polled': True,
        'pending_before': len(pending),
        'pending_after': len(_pending_confirm_rows(now_dt=now_dt)),
        'confirmed': confirmed,
        'confirmed_count': len(confirmed),
        'rejected': rejected,
        'rejected_count': len(rejected),
        'errors': errors,
    }


def _cdata_safe(text: str) -> str:
    return str(text or '').replace(']]>', ']]]]><![CDATA[>')


def handle_wechat_inbound(raw_body: str, query_params: dict | None = None, *, now_dt: datetime | None = None) -> dict:
    """Handle WeChat Official Account / Test Account XML or JSON inbound reply callbacks."""
    setup()
    body_str = raw_body.decode('utf-8', errors='replace') if isinstance(raw_body, (bytes, bytearray)) else str(raw_body or '')
    trimmed = body_str.strip()

    if trimmed.startswith('<'):
        if '<!DOCTYPE' in trimmed.upper() or '<!ENTITY' in trimmed.upper():
            raise ValueError('非法 XML 实体声明')
        try:
            root = ET.fromstring(trimmed)
        except ET.ParseError as exc:
            raise ValueError(f'微信 XML 解析失败：{exc}')
        to_user = root.findtext('ToUserName') or ''
        from_user = root.findtext('FromUserName') or ''
        content = root.findtext('Content') or ''
        if _is_strict_reject_reply(content):
            res = reject_trade_alert(None, channel='WECHAT_INBOUND', sender=from_user, reply_text=content, now_dt=now_dt)
            if res.get('rejected'):
                reply_msg = f"🛑 已收到您的「不接受调仓内容」回复（确认号 {res['confirm_id']}），今日持仓保持不变，下一交易日将继续按策略运行判断。"
            else:
                reply_msg = '当前暂无待确认的调仓提醒，今日持仓保持不变。'
        else:
            res = confirm_trade_alert(None, channel='WECHAT_INBOUND', sender=from_user, reply_text=content, now_dt=now_dt)
            if res.get('confirmed'):
                if res.get('position_applied'):
                    reply_msg = f"✅ 已读取您的「收到」确认（{res['confirm_id']}），RoofTop Lab客户端已同步更新盯盘仓位。"
                else:
                    reply_msg = f"✅ 已读取您的「收到」确认（{res['confirm_id']}）。"
            else:
                reply_msg = '已收到您的消息。如需确认执行买卖/调仓并同步更新盯盘仓位，请直接回复「收到」或「yes / YES」；如不接受本次调仓，请直接回复「不接受」或「no / NO」。'
        xml_reply = (
            '<xml>'
            f'<ToUserName><![CDATA[{_cdata_safe(from_user)}]]></ToUserName>'
            f'<FromUserName><![CDATA[{_cdata_safe(to_user)}]]></FromUserName>'
            f'<CreateTime>{int(time.time())}</CreateTime>'
            '<MsgType><![CDATA[text]]></MsgType>'
            f'<Content><![CDATA[{_cdata_safe(reply_msg)}]]></Content>'
            '</xml>'
        )
        return {
            **res,
            'format': 'xml',
            'content_type': 'application/xml; charset=utf-8',
            'xml': xml_reply,
        }

    data = json.loads(trimmed) if trimmed else {}
    if not isinstance(data, dict):
        raise ValueError('请求体须为 JSON 对象或微信 XML')
    text = str(data.get('text') or data.get('reply_text') or data.get('content') or '')
    sender = str(data.get('sender') or data.get('from_user') or 'wechat')
    cid = data.get('confirm_id')
    if _is_strict_reject_reply(text):
        res = reject_trade_alert(cid, channel='WECHAT_INBOUND', sender=sender, reply_text=text, now_dt=now_dt)
    else:
        res = confirm_trade_alert(cid, channel='WECHAT_INBOUND', sender=sender, reply_text=text, now_dt=now_dt)
    return {
        **res,
        'format': 'json',
        'content_type': 'application/json; charset=utf-8',
    }


def handle_inbound_reply_api(payload: dict) -> dict:
    payload = payload or {}
    reply_text = str(payload.get('reply_text') or payload.get('text') or '')
    if _is_strict_reject_reply(reply_text):
        return reject_trade_alert(
            payload.get('confirm_id'),
            channel=str(payload.get('channel') or 'MANUAL_REPLY').strip().upper(),
            sender=str(payload.get('sender') or '').strip(),
            reply_text=reply_text,
            replied_at=payload.get('replied_at'),
        )
    return confirm_trade_alert(
        payload.get('confirm_id'),
        channel=str(payload.get('channel') or 'MANUAL_REPLY').strip().upper(),
        sender=str(payload.get('sender') or '').strip(),
        reply_text=reply_text,
        replied_at=payload.get('replied_at'),
    )


def payload():
    setup()
    with closing(connect()) as db:
        try:
            from . import overview_strategies
            overview_strategies.expire_stale_trade_confirmations(db)
        except Exception:
            pass
        rows = [
            dict(r)
            for r in db.execute(
                'SELECT id,channel,subject,status,created_at,sent_at,error,attempts,recipient FROM alert_outbox ORDER BY id DESC LIMIT 30'
            )
        ]
        confirm_rows = []
        awaiting_count = 0
        for r in db.execute('SELECT * FROM trade_confirm_queue ORDER BY created_at DESC LIMIT 30'):
            item = dict(r)
            item['position_applied'] = bool(item.get('position_applied'))
            try:
                item['channels_dispatched'] = json.loads(item.get('channels_dispatched_json') or '[]')
            except Exception:
                item['channels_dispatched'] = []
            try:
                item['apply_result'] = json.loads(item['apply_result_json']) if item.get('apply_result_json') else None
            except Exception:
                item['apply_result'] = None
            try:
                item['rebalance_legs'] = json.loads(item['rebalance_legs_json']) if item.get('rebalance_legs_json') else None
            except Exception:
                item['rebalance_legs'] = None
            if item.get('status') == 'AWAITING_CONFIRM':
                awaiting_count += 1
            confirm_rows.append(item)
    off = official_bindings(timeout=6.0)
    st = smtp_status(official=off)
    off_email = str(((off or {}).get('official_email') or {}).get('email') or '')
    return dict(
        settings=st,
        any_channel_enabled=bool(st.get('any_channel_enabled')),
        active_channels_label=str(st.get('active_channels_label') or '未绑定通知通道'),
        official_email=off_email,
        official=off,
        outbox=rows,
        trade_confirmations=confirm_rows,
        awaiting_confirm_count=awaiting_count,
        poller=dict(
            last_poll_at=_POLLER_STATE['last_poll_at'],
            last_poll_error=_POLLER_STATE['last_poll_error'],
        ),
    )


class AlertService(threading.Thread):
    def __init__(self):
        super().__init__(name='rooftop-alerts', daemon=True)
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.last_error = None
        self._last_alert_cycle_ts = 0.0

    def stop(self):
        self.stopping.set()
        self.wake.set()

    def run(self):
        last_official_check_ts = 0.0
        cached_off = None
        while not self.stopping.is_set():
            poll_interval = 15
            try:
                c = config()
                poll_interval = max(5, min(300, int(c.get('confirm_poll_interval_sec') or 15)))
                now_mono = time.monotonic()
                has_watch_rows = False
                try:
                    with closing(connect()) as db:
                        has_tbl = db.execute(
                            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_watch_strategies'"
                        ).fetchone()
                        if has_tbl:
                            has_watch_rows = bool(db.execute('SELECT 1 FROM user_watch_strategies LIMIT 1').fetchone())
                except Exception:
                    has_watch_rows = False
                if has_watch_rows and (cached_off is None or (now_mono - last_official_check_ts) >= 30.0):
                    cached_off = official_bindings(timeout=3.0)
                    last_official_check_ts = now_mono
                st = smtp_status(official=cached_off)
                if st['send_enabled'] and (now_mono - self._last_alert_cycle_ts >= 60.0):
                    from .alert_engine import run_alert_cycle
                    run_alert_cycle(send=True)
                    self._last_alert_cycle_ts = now_mono
                if has_watch_rows and st['any_channel_enabled']:
                    try:
                        from . import overview_strategies
                        overview_strategies.evaluate_watch_strategies_and_notify(respect_interval=True)
                    except Exception:
                        pass
                has_pending = False
                try:
                    has_pending = bool(_pending_confirm_rows())
                except Exception:
                    has_pending = False
                if st['any_channel_enabled'] or has_pending:
                    poll_inbound_confirmations()
                self.last_error = None
            except Exception as exc:
                self.last_error = type(exc).__name__
            self.wake.wait(poll_interval)
            self.wake.clear()


service = AlertService()
