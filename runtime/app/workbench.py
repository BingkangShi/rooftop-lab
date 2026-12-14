"""Run the imported Rooftop research modules against the existing data lake.

The separate interpreter avoids collisions between two versions of ``app``.
All browser traffic stays on the main server under /workbench/; both processes
use the same SQLite database, source records, holdings and local documents.
"""
from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

from .db import DATA_LAKE, ROOT


class WorkbenchService:
    def __init__(self):
        self.process = None
        self.port = None
        self.stop_event = threading.Event()
        self.thread = None
        self.last_error = None
        self.ready = False
        self.restarts = 0
        self.attached = None

    def _descriptor(self):
        path = DATA_LAKE / 'cache' / 'service.json'
        try:
            if path.stat().st_size > 65536:
                return None
            item = json.loads(path.read_text(encoding='utf-8'))
            if (Path(item['runtime_root']).resolve() != (ROOT / 'extensions/rooftop/runtime').resolve()
                    or Path(item['data_lake']).resolve() != DATA_LAKE.resolve()
                    or item.get('bind_address') != '127.0.0.1'
                    or type(item.get('port')) is not int or not 1 <= item['port'] <= 65535
                    or type(item.get('process_id')) is not int or item['process_id'] <= 0
                    or not isinstance(item.get('started_at'), str) or not item['started_at']):
                return None
            return item
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _attach_existing(self):
        """Reuse the same verified runtime after the host has been restarted."""
        item = self._descriptor()
        if not item:
            return False
        connection = http.client.HTTPConnection('127.0.0.1', item['port'], timeout=3)
        try:
            connection.request('GET', '/api/health')
            response = connection.getresponse()
            raw = response.read(1024 * 1024 + 1)
            if response.status != 200 or len(raw) > 1024 * 1024:
                return False
            health = json.loads(raw)
            runtime = health.get('runtime', {})
            if (health.get('status') != 'ok' or runtime.get('process_id') != item['process_id']
                    or Path(runtime.get('runtime_root', '')).resolve() != Path(item['runtime_root']).resolve()
                    or Path(runtime.get('data_lake', '')).resolve() != DATA_LAKE.resolve()
                    or health.get('network', {}).get('bind_address') != '127.0.0.1'):
                return False
            self.attached = item
            self.process = None
            self.port = item['port']
            self.ready = True
            self.last_error = None
            return True
        except (OSError, ValueError, TypeError, http.client.HTTPException):
            return False
        finally:
            connection.close()

    def _attached_alive(self):
        current = self._descriptor()
        if not current or not self.attached or any(current[key] != self.attached[key] for key in ('process_id', 'port', 'started_at')):
            return False
        try:
            # /api/health counts large tables; do not repeat that query every second.
            with socket.create_connection(('127.0.0.1', current['port']), timeout=2):
                return True
        except OSError:
            return False

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._supervise, name="rooftop-workbench", daemon=True)
        self.thread.start()

    def _spawn(self):
        bundle = ROOT / "extensions" / "rooftop"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        # The research process needs no broker credentials.
        env = {key: value for key, value in os.environ.items()
               if not key.startswith("ARGUS_EMQUANT_")}
        env.update(ARGUS_DATA_LAKE=str(DATA_LAKE.resolve()), ARGUS_PRESERVE_EXISTING_DATA="1",
                   PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1",
                   ARGUS_LIVE_REFRESH_ENABLED="0", ARGUS_UI_BASE_PATH="/workbench")
        env.setdefault("ARGUS_API_RATE_LIMIT_PER_MINUTE", "1200")
        # The host already has verified multi-source bars (including EMQuant).
        # Upstream's TDX-only default would silently ignore those records.
        env.setdefault("ARGUS_MARKET_PROVIDER", "mixed")
        # Keep the host's existing five-minute report poller as the owner.
        # Imported bulk/incremental jobs remain available on demand.
        env["ARGUS_REPORT_REFRESH_ENABLED"] = env.get("ARGUS_WORKBENCH_REPORT_REFRESH_ENABLED", "0")
        # Background numerical research remains available. Source-code evolution
        # is exposed in the UI, and must be deliberately selected by the user.
        env.setdefault("ARGUS_AUTO_SOURCE_EVOLUTION", "0")
        # Explicitly defer automatic research/report work. Market networking is
        # owned by the host's user-controlled queue, not by imported daemons.
        env.update(ARGUS_HARNESS_AUTONOMY_ENABLED='0', ARGUS_CONTINUOUS_LEARNING_ENABLED='0',
                   ARGUS_SECTOR_CACHE_ENABLED='0', ARGUS_REPORT_REFRESH_ENABLED='0')
        log_dir = DATA_LAKE / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        with (log_dir / "workbench.log").open("a", encoding="utf-8") as log:
            self.process = subprocess.Popen(
                [sys.executable, "-u", str(bundle / "scripts" / "serve.py"),
                 "--root", str(bundle / "runtime"), "--host", "127.0.0.1", "--port", str(self.port)],
                cwd=str(bundle / "runtime"), env=env, stdout=log, stderr=subprocess.STDOUT,
                **__import__("app.platform_adapter", fromlist=["popen_background_kwargs"]).popen_background_kwargs(),
            )

    def _supervise(self):
        first_boot = True
        while not self.stop_event.is_set():
            try:
                if self._attach_existing():
                    first_boot = False
                    while not self.stop_event.wait(2) and self._attached_alive():
                        pass
                    self.ready = False
                    self.attached = None
                    if self.stop_event.is_set():
                        break
                    self.last_error = '研究工作台连接中断，正在重新连接'
                    continue
                if first_boot:
                    first_boot = False
                    if self.stop_event.wait(2.5):
                        break
                    if self._attach_existing():
                        continue
                self._spawn()
                while self.process.poll() is None and not self.stop_event.wait(1):
                    if not self.ready:
                        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
                        try:
                            conn.request("GET", "/api/health")
                            response = conn.getresponse()
                            response.read()
                            self.ready = response.status == 200
                            if self.ready:
                                self.last_error = None
                        except (OSError, http.client.HTTPException):
                            pass
                        finally:
                            conn.close()
                self.ready = False
                if not self.stop_event.is_set():
                    self.last_error = f"研究工作台退出（代码 {self.process.returncode}），正在重启"
                    self.restarts += 1
            except Exception as exc:
                self.last_error = f"研究工作台启动失败：{type(exc).__name__}"
            if self.stop_event.wait(5):
                break

    def stop(self):
        self.stop_event.set()
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.ready = False
        self.attached = None

    def status(self):
        return {"ready": self.ready, "running": bool(self.attached or (self.process and self.process.poll() is None)),
                "restarts": self.restarts, "error": self.last_error,
                "connection_mode": 'reused' if self.attached else 'managed',
                "url": "/workbench/", "shared_database": True,
                "upstream_base_commit": "f737aeb73f681ef2e7e7c9fb01b079932177c4a3",
                "upstream_commit": "25b543bfddb7f2c77f996f7df68239ac42b510ba",
                "integration_mode": "reviewed_incremental_port"}


service = WorkbenchService()


def proxy(handler):
    """Forward only to our managed loopback process, with bounded request bodies."""
    if not service.ready or not service.port:
        handler._json({"error": service.last_error or "研究工作台正在启动，请稍后重试",
                       "workbench": service.status()}, 503)
        return
    parsed = urlsplit(handler.path)
    path = parsed.path.removeprefix("/workbench") or "/"
    if parsed.query:
        path += "?" + parsed.query
    if path.startswith("//"):
        handler._json({"error": "invalid path"}, 400)
        return
    if handler.command == 'POST' and parsed.path.removeprefix('/workbench') in (
            '/api/reports/import/start', '/api/reports/import/resume', '/api/reports/bulk/start'):
        from .source_watchlist import selected_keys
        if 'em_research' not in selected_keys():
            handler._json({'error':'请先在管理 → 信源管理中将东方财富券商研报加入自选信源'}, 400)
            return
    from .http_body import read_http_body
    try:
        raw_body = read_http_body(handler.headers, handler.rfile, max_len=5_000_000)
    except ValueError as exc:
        if str(exc) == "invalid body size":
            handler._json({"error": "request body too large"}, 413)
        else:
            handler._json({"error": "invalid content length"}, 400)
        return
    body = raw_body if raw_body else None
    headers = {key: value for key, value in handler.headers.items()
               if key.lower() in {"host", "origin", "content-type", "x-argus-token", "accept"}}
    conn = http.client.HTTPConnection("127.0.0.1", service.port, timeout=180)
    try:
        conn.request(handler.command, path, body=body, headers=headers)
        response = conn.getresponse()
        data = response.read()
        content_type = response.getheader("Content-Type", "application/octet-stream")
        # Prefix only local UI navigation. External source URLs remain untouched.
        if any(kind in content_type for kind in ("text/html", "javascript")):
            data = data.replace(b'/?view=', b'/workbench/?view=')
        if "text/html" in content_type:
            data = data.replace(b'href="/', b'href="/workbench/').replace(b'src="/', b'src="/workbench/')
            data = data.replace(b'/workbench/workbench/', b'/workbench/')
        handler.send_response(response.status)
        handler.send_header("Content-Type", content_type)
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("X-Frame-Options", "SAMEORIGIN")
        handler.send_header("X-Content-Type-Options", "nosniff")
        policy = response.getheader("Content-Security-Policy")
        if policy:
            handler.send_header("Content-Security-Policy", policy.replace("frame-ancestors 'none'", "frame-ancestors 'self'"))
        handler.send_header("Referrer-Policy", "no-referrer")
        handler.end_headers()
        handler.wfile.write(data)
    except (OSError, http.client.HTTPException):
        handler._json({"error": "研究工作台暂时不可用，请查看运行状态后重试"}, 502)
    finally:
        conn.close()
