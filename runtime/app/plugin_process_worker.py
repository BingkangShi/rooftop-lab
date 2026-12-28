"""Multi-process CPU task worker pool for the DSH-style Sidebar Plugin Kernel.

Provides top-level picklable worker entrypoints executed inside a ``spawn``
``ProcessPoolExecutor`` so multi-period K-line/chip distribution calculations
bypass the Python GIL (all backtest sandboxes run remotely on Data Backend).
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
import multiprocessing
import os
import pickle
import threading
import time
from typing import Any, Callable

CPU_TASK_NAMES = (
    "asset_chart",
    "backtest_skill_run",
    "factor_skill_run",
    "watch_signal_eval",
    "event_graph_render_payload",
)


def _default_max_workers() -> int:
    return min(8, max(4, (os.cpu_count() or 4) // 2))


def _apply_worker_runtime_context(ctx: dict[str, str] | None) -> None:
    """Sync parent process's resolved skills store & data lake into spawn child workers
    so newly collected User-Domain strategies/factors are always visible immediately."""
    if not isinstance(ctx, dict):
        return
    store_dir = str(ctx.get("skills_store_dir") or "").strip()
    data_lake = str(ctx.get("data_lake") or "").strip()
    desktop_rt = str(ctx.get("desktop_runtime") or "").strip()
    if data_lake and os.environ.get("ARGUS_DATA_LAKE") != data_lake:
        os.environ["ARGUS_DATA_LAKE"] = data_lake
    if desktop_rt and os.environ.get("ARGUS_DESKTOP_RUNTIME") != desktop_rt:
        os.environ["ARGUS_DESKTOP_RUNTIME"] = desktop_rt
    if store_dir:
        prev = os.environ.get("ROOFTOP_SKILLS_STORE_DIR", "")
        os.environ["ROOFTOP_SKILLS_STORE_DIR"] = store_dir
        if prev != store_dir:
            try:
                from . import local_skills
                local_skills._RESOLVED_STORE_CACHE = None
            except Exception:
                pass


def execute_cpu_task(
    task_name: str,
    args: tuple[Any, ...] = (),
    kwargs: dict[str, Any] | None = None,
    runtime_ctx: dict[str, str] | None = None,
) -> Any:
    """Top-level picklable entrypoint executed inside child worker processes."""
    _apply_worker_runtime_context(runtime_ctx)
    kw = kwargs or {}
    if task_name == "asset_chart":
        from .server import chart_payload
        return chart_payload(*args, **kw)
    if task_name == "backtest_skill_run":
        from . import skill_backtest
        skill_backtest.invalidate_catalogue_caches()
        return skill_backtest.run_skill_backtest(*args, **kw)
    if task_name == "factor_skill_run":
        from . import skill_backtest
        skill_backtest.invalidate_catalogue_caches()
        return skill_backtest.run_factor_skill_backtest(*args, **kw)
    if task_name == "watch_signal_eval":
        from .overview_strategies import compute_watch_strategy_signal
        return compute_watch_strategy_signal(*args, **kw)
    if task_name == "event_graph_render_payload":
        from .server import event_graph_payload
        return event_graph_payload(*args, **kw)
    raise ValueError(f"Unknown CPU worker task: {task_name}")


class ProcessWorkerPool:
    """Lifecycle-managed ``spawn`` process pool with automatic in-process fallback."""

    def __init__(self, max_workers: int | None = None) -> None:
        self._max_workers = max_workers or _default_max_workers()
        self._lock = threading.Lock()
        self._executor: ProcessPoolExecutor | None = None
        self._started = False
        self._submitted = 0
        self._completed = 0
        self._fallbacks = 0
        self._errors = 0
        self._active_tasks = 0
        self._total_ms = 0.0
        self._max_ms = 0.0

    @staticmethod
    def _pool_allowed() -> bool:
        if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1":
            return False
        if os.environ.get("ROOFTOP_DISABLE_PROCESS_POOL") == "1":
            return False
        if os.environ.get("ARGUS_DISABLE_PROCESS_POOL") == "1":
            return False
        return True

    def start(self) -> bool:
        """Start the spawn process pool when explicitly requested by ``server.run()``."""
        if not self._pool_allowed():
            return False
        with self._lock:
            if self._started and self._executor is not None:
                return True
            ctx = multiprocessing.get_context("spawn")
            self._executor = ProcessPoolExecutor(
                max_workers=self._max_workers,
                mp_context=ctx,
            )
            self._started = True
            return True

    def _mark_broken(self) -> None:
        with self._lock:
            old = self._executor
            self._executor = None
            self._started = False
        if old is not None:
            try:
                old.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass

    def run_or_fallback(
        self,
        task_name: str,
        fallback_fn: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        """Execute ``task_name`` in ``ProcessPoolExecutor`` if started, else fallback cleanly."""
        with self._lock:
            executor = self._executor if (self._started and self._pool_allowed()) else None
        if executor is None:
            with self._lock:
                self._fallbacks += 1
            return fallback_fn(*args, **kwargs)

        runtime_ctx: dict[str, str] = {}
        try:
            from . import local_skills
            runtime_ctx["skills_store_dir"] = str(local_skills.client_skills_store_root())
        except Exception:
            pass
        if os.environ.get("ARGUS_DATA_LAKE"):
            runtime_ctx["data_lake"] = str(os.environ.get("ARGUS_DATA_LAKE") or "")
        if os.environ.get("ARGUS_DESKTOP_RUNTIME"):
            runtime_ctx["desktop_runtime"] = str(os.environ.get("ARGUS_DESKTOP_RUNTIME") or "")

        t0 = time.perf_counter()
        try:
            future = executor.submit(execute_cpu_task, task_name, args, kwargs, runtime_ctx)
        except (BrokenProcessPool, pickle.PicklingError, TypeError, AttributeError, RuntimeError):
            with self._lock:
                self._fallbacks += 1
            return fallback_fn(*args, **kwargs)

        with self._lock:
            self._submitted += 1
            self._active_tasks += 1
        try:
            result = future.result()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            with self._lock:
                self._completed += 1
                self._total_ms += elapsed_ms
                if elapsed_ms > self._max_ms:
                    self._max_ms = elapsed_ms
            return result
        except BrokenProcessPool:
            self._mark_broken()
            with self._lock:
                self._fallbacks += 1
            return fallback_fn(*args, **kwargs)
        except Exception:
            with self._lock:
                self._errors += 1
            raise
        finally:
            with self._lock:
                self._active_tasks = max(0, self._active_tasks - 1)

    def shutdown(self) -> None:
        with self._lock:
            executor = self._executor
            self._executor = None
            self._started = False
        if executor is not None:
            try:
                executor.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass

    def status(self) -> dict[str, Any]:
        with self._lock:
            avg_ms = round(self._total_ms / self._completed, 2) if self._completed else 0.0
            return {
                "enabled": self._pool_allowed(),
                "started": self._started and self._executor is not None,
                "mp_context": "spawn",
                "max_workers": self._max_workers,
                "active_tasks": self._active_tasks,
                "submitted": self._submitted,
                "completed": self._completed,
                "fallbacks": self._fallbacks,
                "errors": self._errors,
                "avg_ms": avg_ms,
                "max_ms": round(self._max_ms, 2),
                "supported_tasks": list(CPU_TASK_NAMES),
            }


process_pool = ProcessWorkerPool()
