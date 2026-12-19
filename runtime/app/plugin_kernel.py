"""DSH-inspired Sidebar-Page Plugin Kernel for RoofTop Lab.

Inspired by ``@deepseek-ai/cordis`` plugin supervision, every left-sidebar view
in ``index.html`` is isolated as an independent plugin directory under
``plugins/<plugin_id>/`` with its own manifest (``plugin.json``), dedicated
plugin ``ThreadPoolExecutor``, intra-page ``sub_unit`` ``ThreadPoolExecutor``s,
supervised daemon lifecycle hooks, atomic telemetry, and optional multi-process
CPU pool offload via ``app.plugin_process_worker.process_pool``.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, wait as wait_futures
from dataclasses import dataclass
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Callable
from urllib.parse import ParseResult, parse_qs, unquote, urlparse

from .http_body import read_http_json_dict
from .plugin_process_worker import process_pool

def _resolve_bundle_root() -> Path:
    local_root = Path(__file__).resolve().parents[1]
    if (local_root / "plugins" / "plugin-registry.json").is_file():
        return local_root
    env_bundle = os.environ.get("ARGUS_BUNDLE_RESOURCES_DIR", "").strip()
    if env_bundle and (Path(env_bundle) / "plugins" / "plugin-registry.json").is_file():
        return Path(env_bundle).resolve()
    return local_root


def _overlay_plugins_dir() -> Path | None:
    overlay_env = os.environ.get("ARGUS_OTA_OVERLAY_DIR", "").strip()
    if not overlay_env:
        return None
    cand = Path(overlay_env) / "plugins"
    return cand.resolve() if cand.is_dir() else None


ROOT = _resolve_bundle_root()
PLUGINS_DIR = ROOT / "plugins"
REGISTRY_PATH = PLUGINS_DIR / "plugin-registry.json"

RAW_RESPONSE_SENT = object()


def _is_isolated_test() -> bool:
    return os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _send_json(handler: Any, payload: Any, status: int | HTTPStatus = HTTPStatus.OK) -> None:
    raw_bytes = getattr(payload, "raw_bytes", None)
    if not isinstance(raw_bytes, (bytes, bytearray)):
        cand_body = getattr(payload, "body", None)
        if isinstance(cand_body, (bytes, bytearray)):
            raw_bytes = cand_body
    if isinstance(raw_bytes, (bytes, bytearray)):
        if hasattr(handler, "send_response") and hasattr(handler, "wfile"):
            headers = getattr(handler, "headers", None)
            accept_enc = ((headers.get("Accept-Encoding") if headers else "") or "").lower()
            wants_gzip = "gzip" in accept_enc
            gzip_bytes = getattr(payload, "gzip_bytes", None)
            gz_body = bytes(gzip_bytes) if (wants_gzip and isinstance(gzip_bytes, (bytes, bytearray))) else None
            body = gz_body if gz_body is not None else bytes(raw_bytes)
            handler.send_response(status)
            handler.send_header("Content-Type", "application/json; charset=utf-8")
            if gz_body is not None:
                handler.send_header("Content-Encoding", "gzip")
                handler.send_header("Vary", "Accept-Encoding")
            handler.send_header("Content-Length", str(len(body)))
            handler.send_header("Cache-Control", "no-store")
            handler.end_headers()
            handler.wfile.write(body)
            return
        if hasattr(payload, "data"):
            payload = payload.data
    elif type(payload).__name__ == "PreEncodedJSON" and hasattr(payload, "data"):
        payload = payload.data

    if int(status) == int(HTTPStatus.OK):
        handler._json(payload)
    else:
        handler._json(payload, status)


@dataclass
class RequestContext:
    """Lightweight HTTP request context passed to plugin route handlers."""

    handler: Any
    parsed: ParseResult
    query: dict[str, list[str]]
    payload: dict[str, Any]
    match: re.Match[str] | None = None

    @property
    def path(self) -> str:
        return self.parsed.path

    def q_str(self, key: str, default: str = "") -> str:
        vals = self.query.get(key)
        if not vals:
            return default
        return vals[0]

    def q_bool(self, key: str, default: bool = False) -> bool:
        raw = self.q_str(key, "1" if default else "0").strip().lower()
        return raw in ("1", "true", "yes")


class TelemetryCounter:
    """Thread-safe atomic telemetry tracker per plugin and per sub-unit."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.calls = 0
        self.errors = 0
        self.active = 0
        self._total_ms = 0.0
        self.max_ms = 0.0
        self.last_at: str | None = None

    def begin(self) -> float:
        with self._lock:
            self.calls += 1
            self.active += 1
            self.last_at = _now_iso()
        return time.perf_counter()

    def end(self, started_at: float, *, error: bool = False) -> None:
        elapsed_ms = (time.perf_counter() - started_at) * 1000.0
        with self._lock:
            self.active = max(0, self.active - 1)
            if error:
                self.errors += 1
            self._total_ms += elapsed_ms
            if elapsed_ms > self.max_ms:
                self.max_ms = elapsed_ms

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            avg_ms = round(self._total_ms / self.calls, 2) if self.calls else 0.0
            return {
                "calls": self.calls,
                "errors": self.errors,
                "active": self.active,
                "avg_ms": avg_ms,
                "max_ms": round(self.max_ms, 2),
                "last_at": self.last_at,
            }


class SubUnitRuntime:
    """Dedicated intra-page sub-unit thread pool and telemetry."""

    def __init__(self, plugin_id: str, spec: dict[str, Any]) -> None:
        self.plugin_id = plugin_id
        self.id = str(spec["id"])
        self.name = str(spec.get("name") or self.id)
        self.mode = str(spec.get("mode") or "thread")
        self.workers = max(1, int(spec.get("workers") or 2))
        self.telemetry = TelemetryCounter()
        self._lock = threading.Lock()
        self._executor: ThreadPoolExecutor | None = None

    def ensure_executor(self) -> ThreadPoolExecutor:
        with self._lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=self.workers,
                    thread_name_prefix=f"dsh-{self.plugin_id}-{self.id}",
                )
            return self._executor

    def run_tracked(self, fn: Callable[[], Any]) -> Any:
        t0 = self.telemetry.begin()
        err = False
        try:
            return fn()
        except Exception:
            err = True
            raise
        finally:
            self.telemetry.end(t0, error=err)

    def shutdown(self) -> None:
        with self._lock:
            ex = self._executor
            self._executor = None
        if ex is not None:
            ex.shutdown(wait=False, cancel_futures=True)

    def status(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "mode": self.mode,
            "workers": self.workers,
            "pool_started": self._executor is not None,
            "telemetry": self.telemetry.snapshot(),
        }


@dataclass
class RouteBinding:
    method: str
    kind: str  # "exact" | "prefix" | "regex"
    pattern: str
    compiled: re.Pattern[str] | None
    handler_fn: Callable[[RequestContext], Any]
    plugin_id: str
    sub_unit: str | None
    raw_body: bool = False
    status_on_none: int | HTTPStatus = HTTPStatus.NOT_FOUND


class PluginSupervisor:
    """Supervises one left-sidebar page plugin's thread pools, routes, and lifecycle."""

    def __init__(self, plugin_dir: Path, manifest: dict[str, Any]) -> None:
        self.dir = plugin_dir
        self.manifest = manifest
        self.id = str(manifest["id"])
        self.name = str(manifest["name"])
        self.sidebar_view = str(manifest["sidebar_view"])
        self.sidebar_section = str(manifest.get("sidebar_section") or "main")
        self.sidebar_order = int(manifest.get("sidebar_order") or manifest.get("order") or 100)
        self.title = str(manifest.get("title") or self.name)
        self.thread_workers = max(1, int(manifest.get("thread_workers") or 4))
        self.process_offload = bool(manifest.get("process_offload", False))
        self.owned_routes: list[str] = list(manifest.get("owned_routes") or [])
        self.telemetry = TelemetryCounter()

        self._lock = threading.Lock()
        self._executor: ThreadPoolExecutor | None = None
        self.sub_units: dict[str, SubUnitRuntime] = {}
        for item in manifest.get("sub_units") or []:
            su = SubUnitRuntime(self.id, item)
            self.sub_units[su.id] = su

        self.setup_hooks: list[Callable[[], None]] = []
        self.start_hooks: list[Callable[[], None]] = []
        self.stop_hooks: list[Callable[[], None]] = []
        self.daemon_specs: list[tuple[str, Callable[[], None]]] = []
        self.daemon_threads: list[threading.Thread] = []
        self.routes: list[RouteBinding] = []
        self.started = False

    @property
    def plugin_id(self) -> str:
        return self.id

    def ensure_executor(self) -> ThreadPoolExecutor:
        with self._lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=self.thread_workers,
                    thread_name_prefix=f"dsh-plugin-{self.id}",
                )
            return self._executor

    def execute_route(self, route: RouteBinding, req: RequestContext, *, inline: bool = False) -> Any:
        sub = self.sub_units.get(route.sub_unit) if route.sub_unit else None

        def _invoke() -> Any:
            t0 = self.telemetry.begin()
            err = False
            try:
                if sub is not None:
                    return sub.run_tracked(lambda: route.handler_fn(req))
                return route.handler_fn(req)
            except Exception:
                err = True
                raise
            finally:
                self.telemetry.end(t0, error=err)

        if inline or _is_isolated_test():
            return _invoke()

        executor = sub.ensure_executor() if sub is not None else self.ensure_executor()
        future = executor.submit(_invoke)
        return future.result()

    def gather_subunits(self, tasks: dict[str, tuple[str, Callable[[], Any]]]) -> dict[str, Any]:
        """Run multiple intra-page functions concurrently across sub_unit thread pools."""
        if not tasks:
            return {}
        if _is_isolated_test():
            out: dict[str, Any] = {}
            for key, (sub_id, fn) in tasks.items():
                sub = self.sub_units.get(sub_id)
                out[key] = sub.run_tracked(fn) if sub is not None else fn()
            return out

        futures = {}
        for key, (sub_id, fn) in tasks.items():
            sub = self.sub_units.get(sub_id)
            if sub is not None:
                ex = sub.ensure_executor()
                futures[key] = ex.submit(sub.run_tracked, fn)
            else:
                ex = self.ensure_executor()
                futures[key] = ex.submit(fn)
        wait_futures(list(futures.values()))
        return {key: fut.result() for key, fut in futures.items()}

    def start_lifecycle(self) -> None:
        if _is_isolated_test() or self.started:
            return
        self.ensure_executor()
        for su in self.sub_units.values():
            su.ensure_executor()
        for fn in self.setup_hooks:
            try:
                fn()
            except Exception:
                pass
        for fn in self.start_hooks:
            try:
                fn()
            except Exception:
                pass
        for name, target in self.daemon_specs:
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self.daemon_threads.append(t)
        self.started = True

    def stop_lifecycle(self) -> None:
        for fn in reversed(self.stop_hooks):
            try:
                fn()
            except Exception:
                pass
        for su in self.sub_units.values():
            su.shutdown()
        with self._lock:
            ex = self._executor
            self._executor = None
        if ex is not None:
            ex.shutdown(wait=False, cancel_futures=True)
        self.started = False

    def status(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "sidebar_view": self.sidebar_view,
            "sidebar_section": self.sidebar_section,
            "sidebar_order": self.sidebar_order,
            "title": self.title,
            "directory": f"plugins/{self.id}",
            "thread_workers": self.thread_workers,
            "subunit_workers": sum(su.workers for su in self.sub_units.values()),
            "process_offload": self.process_offload,
            "pool_started": self._executor is not None,
            "lifecycle_started": self.started,
            "daemons": [
                {"name": name, "alive": any(t.name == name and t.is_alive() for t in self.daemon_threads)}
                for name, _ in self.daemon_specs
            ],
            "sub_units": [su.status() for su in self.sub_units.values()],
            "owned_routes": self.owned_routes,
            "registered_routes": [
                {"method": r.method, "kind": r.kind, "pattern": r.pattern, "sub_unit": r.sub_unit}
                for r in self.routes
            ],
            "telemetry": self.telemetry.snapshot(),
        }


class PluginContext:
    """Registration API exposed to ``plugins/<plugin_id>/plugin.py:register(ctx)``."""

    def __init__(self, supervisor: PluginSupervisor, kernel: "PluginKernel") -> None:
        self._supervisor = supervisor
        self._kernel = kernel

    @property
    def plugin_id(self) -> str:
        return self._supervisor.id

    @property
    def manifest(self) -> dict[str, Any]:
        return self._supervisor.manifest

    @property
    def process_pool(self):
        return process_pool

    def gather_subunits(self, tasks: dict[str, tuple[str, Callable[[], Any]]]) -> dict[str, Any]:
        return self._supervisor.gather_subunits(tasks)

    def on_setup(self, fn: Callable[[], None]) -> None:
        self._supervisor.setup_hooks.append(fn)

    def on_start(self, fn: Callable[[], None]) -> None:
        self._supervisor.start_hooks.append(fn)

    def on_stop(self, fn: Callable[[], None]) -> None:
        self._supervisor.stop_hooks.append(fn)

    def register_daemon(self, name: str, target_fn: Callable[[], None]) -> None:
        self._supervisor.daemon_specs.append((name, target_fn))

    def get(
        self,
        exact_path: str,
        fn: Callable[[RequestContext], Any],
        *,
        sub_unit: str | None = None,
        status_on_none: int | HTTPStatus = HTTPStatus.NOT_FOUND,
    ) -> None:
        self._kernel._add_route(
            self._supervisor,
            RouteBinding("GET", "exact", exact_path, None, fn, self.plugin_id, sub_unit, False, status_on_none),
        )

    def get_regex(
        self,
        pattern: str,
        fn: Callable[[RequestContext], Any],
        *,
        sub_unit: str | None = None,
        status_on_none: int | HTTPStatus = HTTPStatus.NOT_FOUND,
    ) -> None:
        self._kernel._add_route(
            self._supervisor,
            RouteBinding("GET", "regex", pattern, re.compile(pattern), fn, self.plugin_id, sub_unit, False, status_on_none),
        )

    def get_prefix(
        self,
        prefix: str,
        fn: Callable[[RequestContext], Any],
        *,
        sub_unit: str | None = None,
        status_on_none: int | HTTPStatus = HTTPStatus.NOT_FOUND,
    ) -> None:
        self._kernel._add_route(
            self._supervisor,
            RouteBinding("GET", "prefix", prefix, None, fn, self.plugin_id, sub_unit, False, status_on_none),
        )

    def post(
        self,
        exact_path: str,
        fn: Callable[[RequestContext], Any],
        *,
        sub_unit: str | None = None,
        raw_body: bool = False,
        status_on_none: int | HTTPStatus = HTTPStatus.NOT_FOUND,
    ) -> None:
        self._kernel._add_route(
            self._supervisor,
            RouteBinding("POST", "exact", exact_path, None, fn, self.plugin_id, sub_unit, raw_body, status_on_none),
        )

    def post_regex(
        self,
        pattern: str,
        fn: Callable[[RequestContext], Any],
        *,
        sub_unit: str | None = None,
        raw_body: bool = False,
        status_on_none: int | HTTPStatus = HTTPStatus.NOT_FOUND,
    ) -> None:
        self._kernel._add_route(
            self._supervisor,
            RouteBinding("POST", "regex", pattern, re.compile(pattern), fn, self.plugin_id, sub_unit, raw_body, status_on_none),
        )

    def post_prefix(
        self,
        prefix: str,
        fn: Callable[[RequestContext], Any],
        *,
        sub_unit: str | None = None,
        raw_body: bool = False,
        status_on_none: int | HTTPStatus = HTTPStatus.NOT_FOUND,
    ) -> None:
        self._kernel._add_route(
            self._supervisor,
            RouteBinding("POST", "prefix", prefix, None, fn, self.plugin_id, sub_unit, raw_body, status_on_none),
        )


class PluginKernel:
    """Host kernel managing all 8 left-sidebar plugins, routing, and worker pools."""

    def __init__(self, registry_path: Path = REGISTRY_PATH) -> None:
        self.registry_path = registry_path
        self.plugins: dict[str, PluginSupervisor] = {}
        self.ordered_plugins: list[PluginSupervisor] = []
        self._exact_get: dict[str, tuple[PluginSupervisor, RouteBinding]] = {}
        self._dynamic_get: list[tuple[PluginSupervisor, RouteBinding]] = []
        self._exact_post: dict[str, tuple[PluginSupervisor, RouteBinding]] = {}
        self._dynamic_post: list[tuple[PluginSupervisor, RouteBinding]] = []
        self._loaded = False
        self._load_lock = threading.Lock()

    def _add_route(self, sup: PluginSupervisor, route: RouteBinding) -> None:
        sup.routes.append(route)
        if route.method == "GET":
            if route.kind == "exact":
                self._exact_get[route.pattern] = (sup, route)
            else:
                self._dynamic_get.append((sup, route))
        elif route.method == "POST":
            if route.kind == "exact":
                self._exact_post[route.pattern] = (sup, route)
            else:
                self._dynamic_post.append((sup, route))

    def _resolve_plugin_dir(self, plugin_id: str) -> Path:
        ov = _overlay_plugins_dir()
        if ov is not None:
            ov_dir = ov / plugin_id
            if (ov_dir / "plugin.json").is_file() and (ov_dir / "plugin.py").is_file():
                return ov_dir
        return self.registry_path.parent / plugin_id

    def _active_registry_path(self) -> Path:
        if self.registry_path == REGISTRY_PATH:
            ov = _overlay_plugins_dir()
            if ov is not None and (ov / "plugin-registry.json").is_file():
                return ov / "plugin-registry.json"
        return self.registry_path

    def ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._load_lock:
            if self._loaded:
                return
            reg_path = self._active_registry_path()
            registry = json.loads(reg_path.read_text(encoding="utf-8"))
            entries = registry.get("plugins") or []
            for entry in entries:
                plugin_id = str(entry["id"]) if isinstance(entry, dict) else str(entry)
                plugin_dir = self._resolve_plugin_dir(plugin_id)
                manifest_path = plugin_dir / "plugin.json"
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                if isinstance(entry, dict):
                    if entry.get("sidebar_section"):
                        manifest["sidebar_section"] = entry["sidebar_section"]
                    if entry.get("order") is not None:
                        manifest["sidebar_order"] = int(entry["order"])
                    if entry.get("name"):
                        manifest["name"] = entry["name"]
                    if entry.get("sidebar_view"):
                        manifest["sidebar_view"] = entry["sidebar_view"]
                sup = PluginSupervisor(plugin_dir, manifest)
                ctx = PluginContext(sup, self)
                mod_name = f"rooftop_sidebar_plugins.{plugin_id.replace('-', '_')}"
                spec = importlib.util.spec_from_file_location(mod_name, plugin_dir / "plugin.py")
                if spec is None or spec.loader is None:
                    raise RuntimeError(f"Failed to load plugin spec for {plugin_id}")
                module = importlib.util.module_from_spec(spec)
                sys.modules[mod_name] = module
                spec.loader.exec_module(module)
                sup.module = module
                register_fn = getattr(module, "register", None)
                if not callable(register_fn):
                    raise RuntimeError(f"Plugin {plugin_id} missing register(ctx)")
                register_fn(ctx)
                self.plugins[plugin_id] = sup
                self.ordered_plugins.append(sup)
            self.ordered_plugins.sort(key=lambda p: p.sidebar_order)
            self._loaded = True

    def reload_from_overlay(self) -> None:
        """Hot-reload plugin route handlers from ARGUS_OTA_OVERLAY_DIR without tearing down worker pools."""
        ov = _overlay_plugins_dir()
        if ov is None or not self._loaded:
            return
        with self._load_lock:
            new_exact_get: dict[str, tuple[PluginSupervisor, RouteBinding]] = {}
            new_dyn_get: list[tuple[PluginSupervisor, RouteBinding]] = []
            new_exact_post: dict[str, tuple[PluginSupervisor, RouteBinding]] = {}
            new_dyn_post: list[tuple[PluginSupervisor, RouteBinding]] = []
            orig_get = (self._exact_get, self._dynamic_get, self._exact_post, self._dynamic_post)
            try:
                self._exact_get = new_exact_get
                self._dynamic_get = new_dyn_get
                self._exact_post = new_exact_post
                self._dynamic_post = new_dyn_post
                for sup in self.ordered_plugins:
                    plugin_dir = self._resolve_plugin_dir(sup.plugin_id)
                    sup.plugin_dir = plugin_dir
                    sup.routes.clear()
                    ctx = PluginContext(sup, self)
                    mod_name = f"rooftop_sidebar_plugins.{sup.plugin_id.replace('-', '_')}"
                    spec = importlib.util.spec_from_file_location(mod_name, plugin_dir / "plugin.py")
                    if spec is None or spec.loader is None:
                        raise RuntimeError(f"Failed to reload plugin spec for {sup.plugin_id}")
                    module = importlib.util.module_from_spec(spec)
                    sys.modules[mod_name] = module
                    spec.loader.exec_module(module)
                    sup.module = module
                    register_fn = getattr(module, "register", None)
                    if callable(register_fn):
                        register_fn(ctx)
            except Exception:
                self._exact_get, self._dynamic_get, self._exact_post, self._dynamic_post = orig_get

    def plugin(self, plugin_id: str) -> PluginSupervisor | None:
        self.ensure_loaded()
        return self.plugins.get(plugin_id)

    def start_all(self) -> None:
        self.ensure_loaded()
        if not _is_isolated_test():
            process_pool.start()
        for sup in self.ordered_plugins:
            sup.start_lifecycle()

    def stop_all(self) -> None:
        for sup in reversed(self.ordered_plugins):
            sup.stop_lifecycle()
        process_pool.shutdown()

    def status_payload(self) -> dict[str, Any]:
        self.ensure_loaded()
        return {
            "architecture": "dsh-sidebar-plugin-kernel",
            "version": "2.0",
            "product": "rooftop-lab",
            "process_pool": process_pool.status(),
            "total_plugins": len(self.ordered_plugins),
            "main_plugins": [p.id for p in self.ordered_plugins if p.sidebar_section == "main"],
            "plugin_settings_plugins": [p.id for p in self.ordered_plugins if p.sidebar_section == "plugin_settings"],
            "total_thread_workers": sum(p.thread_workers for p in self.ordered_plugins),
            "total_subunit_workers": sum(sum(su.workers for su in p.sub_units.values()) for p in self.ordered_plugins),
            "plugins": [p.status() for p in self.ordered_plugins],
        }

    def _match_route(
        self,
        method: str,
        path: str,
    ) -> tuple[PluginSupervisor, RouteBinding, re.Match[str] | None] | None:
        exact_map = self._exact_get if method == "GET" else self._exact_post
        dynamic_list = self._dynamic_get if method == "GET" else self._dynamic_post
        hit = exact_map.get(path)
        if hit is not None:
            return hit[0], hit[1], None
        for sup, route in dynamic_list:
            if route.kind == "regex" and route.compiled is not None:
                m = route.compiled.fullmatch(path)
                if m is not None:
                    return sup, route, m
            elif route.kind == "prefix" and path.startswith(route.pattern):
                return sup, route, None
        return None

    def _deliver_result(self, handler: Any, result: Any, route: RouteBinding) -> None:
        if result is RAW_RESPONSE_SENT:
            return
        if isinstance(result, tuple) and len(result) == 2:
            data, status = result
            if data is None:
                _send_json(handler, {"error": "not found"}, route.status_on_none)
            else:
                _send_json(handler, data, status)
            return
        if result is None:
            _send_json(handler, {"error": "not found"}, route.status_on_none)
            return
        _send_json(handler, result, HTTPStatus.OK)

    def dispatch_get(self, handler: Any) -> bool:
        """Dispatch GET requests owned by kernel or sidebar plugins. Returns True if handled."""
        self.ensure_loaded()
        parsed = urlparse(handler.path)
        path = parsed.path

        if path == "/api/plugins":
            _send_json(handler, self.status_payload(), HTTPStatus.OK)
            return True
        if path.startswith("/api/plugins/"):
            pid = unquote(path.split("/api/plugins/", 1)[1]).strip("/")
            sup = self.plugins.get(pid)
            if sup is None:
                _send_json(handler, {"error": f"plugin not found: {pid}"}, HTTPStatus.NOT_FOUND)
            else:
                _send_json(handler, sup.status(), HTTPStatus.OK)
            return True

        matched = self._match_route("GET", path)
        if matched is None:
            return False

        sup, route, regex_match = matched
        query = parse_qs(parsed.query)
        req = RequestContext(handler=handler, parsed=parsed, query=query, payload={}, match=regex_match)
        inline = _is_isolated_test() or not isinstance(handler, BaseHTTPRequestHandler)
        try:
            result = sup.execute_route(route, req, inline=inline)
            self._deliver_result(handler, result, route)
        except (ValueError, KeyError, TypeError) as exc:
            err_body: dict[str, Any] = {"error": str(exc)}
            if hasattr(exc, "error_code") and getattr(exc, "error_code"):
                err_body["code"] = str(getattr(exc, "error_code"))
            if hasattr(exc, "execution_audit") and isinstance(getattr(exc, "execution_audit"), dict) and getattr(exc, "execution_audit"):
                err_body["execution_audit"] = getattr(exc, "execution_audit")
            _send_json(handler, err_body, HTTPStatus.BAD_REQUEST)
        except (RuntimeError, ImportError, ModuleNotFoundError) as exc:
            _send_json(handler, {"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE)
        return True

    def dispatch_post(self, handler: Any) -> bool:
        """Dispatch POST requests owned by sidebar plugins (after same-origin checks)."""
        self.ensure_loaded()
        parsed = urlparse(handler.path)
        path = parsed.path
        matched = self._match_route("POST", path)

        if matched is not None and matched[1].raw_body:
            sup, route, regex_match = matched
            req = RequestContext(
                handler=handler,
                parsed=parsed,
                query=parse_qs(parsed.query),
                payload={},
                match=regex_match,
            )
            inline = _is_isolated_test() or not isinstance(handler, BaseHTTPRequestHandler)
            result = sup.execute_route(route, req, inline=inline)
            self._deliver_result(handler, result, route)
            return True

        try:
            max_len = (
                25_000_000
                if (
                    path in ("/api/skill-backtest/distill-community", "/api/my-skills/import", "/api/tools/quant-lab")
                    or path.startswith("/api/remote-skills/")
                )
                else 5_000_000
            )
            payload = read_http_json_dict(handler.headers, handler.rfile, max_len=max_len)

            if matched is None:
                _send_json(handler, {"error": "not found"}, HTTPStatus.NOT_FOUND)
                return True

            sup, route, regex_match = matched
            req = RequestContext(
                handler=handler,
                parsed=parsed,
                query=parse_qs(parsed.query),
                payload=payload,
                match=regex_match,
            )
            inline = _is_isolated_test() or not isinstance(handler, BaseHTTPRequestHandler)
            result = sup.execute_route(route, req, inline=inline)
            self._deliver_result(handler, result, route)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            err_body: dict[str, Any] = {"error": str(exc)}
            if hasattr(exc, "error_code") and getattr(exc, "error_code"):
                err_body["code"] = str(getattr(exc, "error_code"))
            if hasattr(exc, "execution_audit") and isinstance(getattr(exc, "execution_audit"), dict) and getattr(exc, "execution_audit"):
                err_body["execution_audit"] = getattr(exc, "execution_audit")
            _send_json(handler, err_body, HTTPStatus.BAD_REQUEST)
        except (RuntimeError, ImportError, ModuleNotFoundError) as exc:
            _send_json(handler, {"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE)
        return True


_KERNEL_SINGLETON: PluginKernel | None = None
_KERNEL_LOCK = threading.Lock()


def get_kernel() -> PluginKernel:
    global _KERNEL_SINGLETON
    if _KERNEL_SINGLETON is None:
        with _KERNEL_LOCK:
            if _KERNEL_SINGLETON is None:
                _KERNEL_SINGLETON = PluginKernel()
                _KERNEL_SINGLETON.ensure_loaded()
    return _KERNEL_SINGLETON
