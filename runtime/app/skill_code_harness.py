"""Agent Chat Skill -> Verified Error-Free Python Code Synthesis & Execution Harness.

Supports three executable skill contracts:
1. ``strategy_skill`` -> ``generated_strategy.py``:
   ``def generate_target_weights(close_df, high_df, low_df, vol_df, params) -> pd.DataFrame``
2. ``factor_skill`` -> ``generated_factor.py``:
   ``def compute_factor_matrix(close_df, high_df, low_df, vol_df, amt_df) -> pd.DataFrame``
3. ``data_analysis_skill`` -> ``generated_analysis.py``:
   ``def analyze_market_series(df_bars, window=20) -> pd.DataFrame``

Every synthesized or compiled file passes:
- Strict AST security & contract validation (sandbox-safe imports/builtins, no negative shift/bfill).
- Real SQLite market bar smoke execution (non-NaN, finite variance, exact shape/columns/bounds).
- Strict causal prefix no-lookahead verification (``max(|f(x[:t]) - f(x[:T])[:t]|) <= 1e-8``).
"""

from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple, Union

from . import data_backend_client

ROOT = Path(__file__).resolve().parents[1]

SKILL_CONTRACTS: Dict[str, Dict[str, Any]] = {
    "strategy_skill": {
        "filename": "generated_strategy.py",
        "function_name": "generate_target_weights",
        "signature": (
            "def generate_target_weights("
            "close_df: pd.DataFrame, high_df: pd.DataFrame, low_df: pd.DataFrame, "
            "vol_df: pd.DataFrame, params: dict) -> pd.DataFrame"
        ),
        "required_args": 5,
    },
    "factor_skill": {
        "filename": "generated_factor.py",
        "function_name": "compute_factor_matrix",
        "signature": (
            "def compute_factor_matrix("
            "close_df: pd.DataFrame, high_df: pd.DataFrame, low_df: pd.DataFrame, "
            "vol_df: pd.DataFrame, amt_df: pd.DataFrame) -> pd.DataFrame"
        ),
        "required_args": 5,
    },
    "data_analysis_skill": {
        "filename": "generated_analysis.py",
        "function_name": "analyze_market_series",
        "signature": "def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame",
        "required_args": 1,
    },
}

SKILL_KIND_ALIASES: Dict[str, str] = {
    "strategy": "strategy_skill",
    "strategy_skill": "strategy_skill",
    "creator_skill": "strategy_skill",
    "factor": "factor_skill",
    "factor_skill": "factor_skill",
    "data_analysis": "data_analysis_skill",
    "data_analysis_skill": "data_analysis_skill",
}

ALLOWED_IMPORT_MODULES = {"math", "numpy", "pandas", "typing", "__future__"}

FORBIDDEN_AST_NAMES = {
    "open",
    "eval",
    "exec",
    "compile",
    "__import__",
    "globals",
    "locals",
    "vars",
    "getattr",
    "setattr",
    "delattr",
    "input",
    "breakpoint",
    "exit",
    "quit",
    "os",
    "sys",
    "subprocess",
    "socket",
    "pathlib",
    "shutil",
    "urllib",
    "http",
    "requests",
    "sqlite3",
    "ctypes",
    "pickle",
    "importlib",
    "inspect",
    "FixedForwardWindowIndexer",
    "query",
    "to_pickle",
    "to_csv",
    "to_json",
    "to_parquet",
    "to_hdf",
    "to_sql",
    "to_excel",
    "to_feather",
    "to_orc",
    "to_stata",
    "to_xml",
    "to_html",
    "to_clipboard",
    "to_latex",
    "to_markdown",
    "to_gbq",
    "tofile",
    "fromfile",
    "frombuffer",
    "memmap",
    "open_memmap",
    "save",
    "savez",
    "savez_compressed",
    "savetxt",
    "load",
    "loadtxt",
    "genfromtxt",
    "fromregex",
    "HDFStore",
    "ExcelWriter",
    "ExcelFile",
}

_FORBIDDEN_PANDAS_ATTRS = frozenset(
    {
        "eval",
        "io",
        "api",
        "core",
        "compat",
        "testing",
        "util",
        "errors",
        "plotting",
        "options",
        "set_option",
        "get_option",
        "reset_option",
        "option_context",
        "HDFStore",
        "ExcelFile",
        "ExcelWriter",
        "FixedForwardWindowIndexer",
        "to_pickle",
        "to_csv",
        "to_json",
        "to_parquet",
        "to_hdf",
        "to_sql",
        "to_excel",
        "to_feather",
        "to_orc",
        "to_stata",
        "to_xml",
        "to_html",
        "to_clipboard",
        "to_latex",
        "to_markdown",
        "to_gbq",
        "show_versions",
        "test",
    }
)

_FORBIDDEN_NUMPY_ATTRS = frozenset(
    {
        "load",
        "save",
        "savez",
        "savez_compressed",
        "loadtxt",
        "savetxt",
        "genfromtxt",
        "fromfile",
        "tofile",
        "frombuffer",
        "fromregex",
        "memmap",
        "open_memmap",
        "ctypeslib",
        "f2py",
        "testing",
        "distutils",
        "lib",
        "os",
        "sys",
        "core",
        "rec",
        "char",
        "DataSource",
        "source",
        "info",
        "show_config",
        "show_runtime",
        "test",
    }
)

_SAFE_TYPING_ATTRS = frozenset(
    {
        "Any",
        "Callable",
        "Dict",
        "Iterable",
        "List",
        "Mapping",
        "Optional",
        "Sequence",
        "Set",
        "Tuple",
        "Union",
    }
)


class _SafePandasProxy:
    """Read-only proxy for pandas blocking I/O, eval, forward indexers, and attribute mutation."""

    __slots__ = ("_mod",)

    def __init__(self, pd_mod: Any) -> None:
        object.__setattr__(self, "_mod", pd_mod)

    def __getattr__(self, name: str) -> Any:
        if (
            not isinstance(name, str)
            or name.startswith("_")
            or name.startswith("read_")
            or name in _FORBIDDEN_PANDAS_ATTRS
            or name in FORBIDDEN_AST_NAMES
        ):
            raise PermissionError(f"Sandbox blocks access to 'pandas.{name}'.")
        mod = object.__getattribute__(self, "_mod")
        return getattr(mod, name)

    def __setattr__(self, name: str, value: Any) -> None:
        raise PermissionError(f"Sandbox module 'pandas' is read-only; cannot set '.{name}'.")

    def __delattr__(self, name: str) -> None:
        raise PermissionError(f"Sandbox module 'pandas' is read-only; cannot delete '.{name}'.")

    def __dir__(self) -> List[str]:
        mod = object.__getattribute__(self, "_mod")
        return sorted(
            k
            for k in dir(mod)
            if not k.startswith("_")
            and not k.startswith("read_")
            and k not in _FORBIDDEN_PANDAS_ATTRS
            and k not in FORBIDDEN_AST_NAMES
        )

    def __repr__(self) -> str:
        return "<SafePandasProxy>"


class _SafeNumpyProxy:
    """Read-only proxy for numpy blocking file I/O, memmap, negative roll, and attribute mutation."""

    __slots__ = ("_mod",)

    def __init__(self, np_mod: Any) -> None:
        object.__setattr__(self, "_mod", np_mod)

    def __getattr__(self, name: str) -> Any:
        if (
            not isinstance(name, str)
            or name.startswith("_")
            or name.startswith("read_")
            or name in _FORBIDDEN_NUMPY_ATTRS
            or name in FORBIDDEN_AST_NAMES
        ):
            raise PermissionError(f"Sandbox blocks access to 'numpy.{name}'.")
        mod = object.__getattribute__(self, "_mod")
        if name == "roll":
            raw_roll = mod.roll

            def _safe_roll(a: Any, shift: Any, axis: Any = None) -> Any:
                if isinstance(shift, (tuple, list)):
                    if any(isinstance(v, (int, float)) and v < 0 for v in shift):
                        raise ValueError("Negative np.roll(shift < 0) introduces future lookahead.")
                elif isinstance(shift, (int, float)) and shift < 0:
                    raise ValueError("Negative np.roll(shift < 0) introduces future lookahead.")
                return raw_roll(a, shift, axis=axis)

            return _safe_roll
        return getattr(mod, name)

    def __setattr__(self, name: str, value: Any) -> None:
        raise PermissionError(f"Sandbox module 'numpy' is read-only; cannot set '.{name}'.")

    def __delattr__(self, name: str) -> None:
        raise PermissionError(f"Sandbox module 'numpy' is read-only; cannot delete '.{name}'.")

    def __dir__(self) -> List[str]:
        mod = object.__getattribute__(self, "_mod")
        return sorted(
            k
            for k in dir(mod)
            if not k.startswith("_")
            and not k.startswith("read_")
            and k not in _FORBIDDEN_NUMPY_ATTRS
            and k not in FORBIDDEN_AST_NAMES
        )

    def __repr__(self) -> str:
        return "<SafeNumpyProxy>"


class _SafeMathProxy:
    """Read-only proxy for math module."""

    __slots__ = ("_mod",)

    def __init__(self, math_mod: Any) -> None:
        object.__setattr__(self, "_mod", math_mod)

    def __getattr__(self, name: str) -> Any:
        if not isinstance(name, str) or name.startswith("_"):
            raise PermissionError(f"Sandbox blocks access to 'math.{name}'.")
        return getattr(object.__getattribute__(self, "_mod"), name)

    def __setattr__(self, name: str, value: Any) -> None:
        raise PermissionError(f"Sandbox module 'math' is read-only; cannot set '.{name}'.")

    def __delattr__(self, name: str) -> None:
        raise PermissionError(f"Sandbox module 'math' is read-only; cannot delete '.{name}'.")

    def __repr__(self) -> str:
        return "<SafeMathProxy>"


class _SafeTypingProxy:
    """Read-only proxy for typing module exposing type annotation generics only."""

    __slots__ = ("_mod",)

    def __init__(self, typing_mod: Any) -> None:
        object.__setattr__(self, "_mod", typing_mod)

    def __getattr__(self, name: str) -> Any:
        if not isinstance(name, str) or name not in _SAFE_TYPING_ATTRS:
            raise PermissionError(f"Sandbox blocks access to 'typing.{name}'.")
        return getattr(object.__getattribute__(self, "_mod"), name)

    def __setattr__(self, name: str, value: Any) -> None:
        raise PermissionError(f"Sandbox module 'typing' is read-only; cannot set '.{name}'.")

    def __delattr__(self, name: str) -> None:
        raise PermissionError(f"Sandbox module 'typing' is read-only; cannot delete '.{name}'.")

    def __repr__(self) -> str:
        return "<SafeTypingProxy>"


def _eval_ast_const_number(node: Optional[ast.AST]) -> Optional[float]:
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp):
        inner = _eval_ast_const_number(node.operand)
        if inner is None:
            return None
        if isinstance(node.op, ast.USub):
            return -inner
        if isinstance(node.op, ast.UAdd):
            return +inner
        return None
    if isinstance(node, ast.BinOp):
        left = _eval_ast_const_number(node.left)
        right = _eval_ast_const_number(node.right)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div) and right != 0.0:
            return left / right
        if isinstance(node.op, ast.FloorDiv) and right != 0.0:
            return left // right
        return None
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("int", "float") and len(node.args) == 1:
        return _eval_ast_const_number(node.args[0])
    return None


def _has_negative_ast_arg(node: Optional[ast.AST]) -> bool:
    if node is None:
        return False
    val = _eval_ast_const_number(node)
    if val is not None:
        return val < 0.0
    if isinstance(node, (ast.Tuple, ast.List)):
        return any(_has_negative_ast_arg(elt) for elt in node.elts)
    return False


def _eval_ast_const_string(node: Optional[ast.AST]) -> Optional[str]:
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _eval_ast_const_string(node.left)
        right = _eval_ast_const_string(node.right)
        if left is not None and right is not None:
            return left + right
        return None
    if isinstance(node, ast.JoinedStr):
        parts: List[str] = []
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                parts.append(v.value)
            elif isinstance(v, ast.FormattedValue):
                sv = _eval_ast_const_string(v.value)
                if sv is None:
                    return None
                parts.append(sv)
            else:
                return None
        return "".join(parts)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        attr = node.func.attr
        base_s = _eval_ast_const_string(node.func.value)
        if base_s is not None and attr in ("lower", "upper", "strip") and not node.args and not node.keywords:
            return getattr(base_s, attr)()
        if base_s is not None and attr == "join" and len(node.args) == 1 and isinstance(node.args[0], (ast.List, ast.Tuple)):
            elts: List[str] = []
            for elt in node.args[0].elts:
                sv = _eval_ast_const_string(elt)
                if sv is None:
                    return None
                elts.append(sv)
            return base_s.join(elts)
    return None


def _root_name_of_attr(node: ast.AST) -> Optional[str]:
    cur: ast.AST = node
    while isinstance(cur, ast.Attribute):
        cur = cur.value
    if isinstance(cur, ast.Name):
        return cur.id
    return None


def normalize_skill_kind(skill_kind: str) -> str:
    key = str(skill_kind or "").strip().lower()
    if key not in SKILL_KIND_ALIASES:
        raise ValueError(f"Unsupported skill_kind: {skill_kind!r}")
    return SKILL_KIND_ALIASES[key]


def contract_for_kind(skill_kind: str) -> Dict[str, Any]:
    return SKILL_CONTRACTS[normalize_skill_kind(skill_kind)]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def extract_python_code_block(raw_text: str) -> str:
    text = str(raw_text or "").strip()
    if not text:
        return ""
    fenced = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        # Pick the block that contains a `def ` definition if multiple blocks exist.
        for block in fenced:
            if "def " in block:
                return block.strip()
        return fenced[0].strip()
    if "def " in text:
        idx = text.find("import ")
        def_idx = text.find("def ")
        start = idx if (0 <= idx < def_idx) else def_idx
        return text[start:].strip()
    return text


def validate_skill_code_ast(code: str, skill_kind: str) -> Dict[str, Any]:
    """Validate Python syntax, sandbox AST safety, anti-lookahead AST idioms, and function contract."""
    norm_kind = normalize_skill_kind(skill_kind)
    contract = SKILL_CONTRACTS[norm_kind]
    expected_fn = contract["function_name"]
    src = str(code or "").strip()
    if not src:
        return {"ok": False, "error": "Empty Python code string."}

    try:
        tree = ast.parse(src, mode="exec")
    except SyntaxError as exc:
        return {"ok": False, "error": f"SyntaxError at line {exc.lineno}: {exc.msg}"}

    found_fn: Optional[ast.FunctionDef] = None
    module_aliases: set[str] = {"pd", "np", "math", "pandas", "numpy", "typing"}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in ALLOWED_IMPORT_MODULES:
                    return {"ok": False, "error": f"Forbidden import '{alias.name}' (allowed: math, numpy, pandas)."}
                bound = alias.asname or alias.name.split(".", 1)[0]
                module_aliases.add(bound)
        elif isinstance(node, ast.ImportFrom):
            mod_name = str(node.module or "")
            if node.level != 0 or mod_name not in ALLOWED_IMPORT_MODULES:
                return {"ok": False, "error": f"Forbidden from-import '{node.module}'."}
            for alias in node.names:
                imp_name = str(alias.name or "")
                if (
                    imp_name == "*"
                    or imp_name.startswith("_")
                    or imp_name.startswith("read_")
                    or imp_name in FORBIDDEN_AST_NAMES
                    or imp_name in _FORBIDDEN_PANDAS_ATTRS
                    or imp_name in _FORBIDDEN_NUMPY_ATTRS
                ):
                    return {"ok": False, "error": f"Forbidden from-import symbol '{mod_name}.{imp_name}'."}
        elif isinstance(node, ast.Assign):
            if isinstance(node.value, ast.Name) and node.value.id in module_aliases:
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name):
                        module_aliases.add(tgt.id)

    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if node.id in FORBIDDEN_AST_NAMES or node.id.startswith("__") or node.id.startswith("read_"):
                return {"ok": False, "error": f"Forbidden identifier '{node.id}' in sandbox AST."}
        elif isinstance(node, ast.Attribute):
            attr = str(node.attr or "")
            if (
                attr.startswith("__")
                or attr.startswith("read_")
                or attr in FORBIDDEN_AST_NAMES
            ):
                return {"ok": False, "error": f"Forbidden attribute access '.{attr}'."}
            if attr in {"bfill", "backfill"}:
                return {"ok": False, "error": f"Lookahead-prone '.{attr}()' is forbidden; use causal '.ffill()'."}
            if isinstance(node.ctx, (ast.Store, ast.Del)):
                root_nm = _root_name_of_attr(node.value)
                if root_nm in module_aliases:
                    return {"ok": False, "error": f"Module attribute mutation '{root_nm}.{attr}' is forbidden in sandbox AST."}
        elif isinstance(node, ast.Call):
            fn_attr = node.func.attr if isinstance(node.func, ast.Attribute) else (node.func.id if isinstance(node.func, ast.Name) else "")
            if fn_attr in {"shift", "pct_change", "diff"}:
                period_arg = node.args[0] if node.args else None
                for kw in node.keywords:
                    if kw.arg == "periods":
                        period_arg = kw.value
                if _has_negative_ast_arg(period_arg):
                    return {"ok": False, "error": f"Negative `.{fn_attr}(-k)` introduces future lookahead."}
            elif fn_attr == "roll":
                shift_arg = node.args[1] if len(node.args) >= 2 else None
                for kw in node.keywords:
                    if kw.arg == "shift":
                        shift_arg = kw.value
                if _has_negative_ast_arg(shift_arg):
                    return {"ok": False, "error": "Negative `roll(..., shift=-k)` introduces future lookahead."}
            elif fn_attr == "slice":
                step_arg = node.args[2] if len(node.args) >= 3 else None
                for kw in node.keywords:
                    if kw.arg == "step":
                        step_arg = kw.value
                if _has_negative_ast_arg(step_arg):
                    return {
                        "ok": False,
                        "error": "Negative-step `slice(..., -k)` is forbidden because reversing time series enables disguised future lookahead.",
                    }
            for kw in node.keywords:
                if kw.arg == "method":
                    const_m = _eval_ast_const_string(kw.value)
                    if const_m is not None and const_m.strip().lower() in {"bfill", "backfill"}:
                        return {"ok": False, "error": f"Lookahead-prone method={const_m!r} is forbidden; use causal 'ffill'."}
                    if fn_attr in {"fillna", "reindex", "asfreq", "pad"}:
                        is_safe_literal = (
                            isinstance(kw.value, ast.Constant)
                            and (
                                kw.value.value is None
                                or (isinstance(kw.value.value, str) and kw.value.value.strip().lower() in {"ffill", "pad"})
                            )
                        )
                        if not is_safe_literal:
                            return {"ok": False, "error": f"{fn_attr}(method=...) only permits literal 'ffill'/'pad'/None."}
                if kw.arg == "center":
                    if not (isinstance(kw.value, ast.Constant) and kw.value.value is False):
                        return {"ok": False, "error": "rolling(..., center=...) only permits literal center=False."}
        elif isinstance(node, ast.Subscript):
            # Block negative-step slicing (e.g. `[::-1]`, `[::-2]`, `iloc[::-1]`) to prevent
            # time-reversal lookahead like `iloc[::-1].ffill().iloc[::-1]`.
            # Allow only 1D cross-sectional `argsort(...)[::-1]` or `sort(...)[::-1]` without `axis=0`.
            is_sort_desc = (
                isinstance(node.value, ast.Call)
                and (
                    (isinstance(node.value.func, ast.Attribute) and node.value.func.attr in {"argsort", "sort"})
                    or (isinstance(node.value.func, ast.Name) and node.value.func.id in {"argsort", "sort"})
                )
                and not any(
                    kw.arg == "axis" and _eval_ast_const_number(kw.value) == 0.0
                    for kw in node.value.keywords
                )
            )
            slice_nodes: List[ast.Slice] = []
            if isinstance(node.slice, ast.Slice):
                slice_nodes.append(node.slice)
            elif isinstance(node.slice, ast.Tuple):
                slice_nodes.extend(elt for elt in node.slice.elts if isinstance(elt, ast.Slice))
            for sl in slice_nodes:
                if sl.step is not None and _has_negative_ast_arg(sl.step):
                    if not (is_sort_desc and len(slice_nodes) == 1 and sl.lower is None and sl.upper is None):
                        return {
                            "ok": False,
                            "error": "Negative-step slice (`[::-k]`) is forbidden because reversing time series enables disguised future lookahead.",
                        }

    for stmt in tree.body:
        if isinstance(stmt, ast.FunctionDef) and stmt.name == expected_fn:
            found_fn = stmt
            break

    if found_fn is None:
        return {"ok": False, "error": f"Missing required entry function `{expected_fn}`."}

    total_args = len(found_fn.args.args)
    defaults_n = len(found_fn.args.defaults)
    min_positional = total_args - defaults_n
    req = int(contract["required_args"])
    if total_args < req:
        return {
            "ok": False,
            "error": f"Function `{expected_fn}` has {total_args} parameters, expected at least {req}.",
        }
    if norm_kind == "data_analysis_skill" and total_args < 2 and found_fn.args.vararg is None:
        return {
            "ok": False,
            "error": "Function `analyze_market_series` must accept `(df_bars, window=20)`.",
        }
    if min_positional > 5:
        return {
            "ok": False,
            "error": f"Function `{expected_fn}` requires too many positional parameters ({min_positional}).",
        }

    return {
        "ok": True,
        "function_name": expected_fn,
        "arg_count": total_args,
    }


def _is_offline_staging() -> bool:
    if os.environ.get("ROOFTOP_DISABLE_REMOTE_SANDBOX") == "1":
        return True
    if "--smoke-test" in sys.argv:
        return True
    if os.environ.get("ROOFTOP_HTTP_TEST_ISOLATED") == "1" and not os.environ.get("ROOFTOP_DATA_BACKEND_URL", "").strip():
        return True
    return False


def _synthetic_local_smoke_panel(n_bars: int = 620, n_syms: int = 8) -> Dict[str, Any]:
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(20261115)
    dates = pd.bdate_range("2023-06-01", periods=n_bars).strftime("%Y-%m-%d")
    symbols = [f"SYN{i:03d}" for i in range(1, n_syms + 1)]
    close_data: Dict[str, Any] = {}
    open_data: Dict[str, Any] = {}
    high_data: Dict[str, Any] = {}
    low_data: Dict[str, Any] = {}
    vol_data: Dict[str, Any] = {}
    amt_data: Dict[str, Any] = {}
    for idx, sym in enumerate(symbols):
        drift = 0.00035 * ((idx % 4) - 1.2)
        vol_scale = 0.012 + 0.004 * (idx % 3)
        rets = drift + rng.normal(0.0, vol_scale, size=n_bars)
        if n_bars >= 80:
            rets[45:55] += 0.011 * (1 if idx % 2 == 0 else -1)
            rets[70:78] -= 0.014
        if n_bars >= 240:
            rets[155:168] += 0.013 * (-1 if idx % 2 == 0 else 1)
            rets[205:220] -= 0.016 * (1 if idx % 3 == 0 else -0.4)
        if n_bars >= 480:
            rets[340:355] += 0.012 * (1 if idx % 2 == 0 else -0.8)
            rets[460:478] -= 0.015 * (-1 if idx % 3 == 0 else 0.7)
        close = 10.0 * np.exp(np.cumsum(rets))
        open_p = close * (1.0 + rng.normal(0.0, 0.004, size=n_bars))
        spread = np.abs(rng.normal(0.011, 0.004, size=n_bars))
        high = np.maximum(open_p, close) * (1.0 + spread)
        low = np.minimum(open_p, close) * (1.0 - spread * 0.95)
        vol = np.exp(13.5 + 0.35 * np.sin(np.linspace(0, 8.0, n_bars)) + rng.normal(0.0, 0.32, size=n_bars))
        amt = close * vol
        close_data[sym] = close
        open_data[sym] = open_p
        high_data[sym] = high
        low_data[sym] = low
        vol_data[sym] = vol
        amt_data[sym] = amt

    close_df = pd.DataFrame(close_data, index=dates, dtype=float)
    open_df = pd.DataFrame(open_data, index=dates, dtype=float)
    high_df = pd.DataFrame(high_data, index=dates, dtype=float)
    low_df = pd.DataFrame(low_data, index=dates, dtype=float)
    vol_df = pd.DataFrame(vol_data, index=dates, dtype=float)
    amt_df = pd.DataFrame(amt_data, index=dates, dtype=float)

    first_sym = symbols[0]
    single_bars = pd.DataFrame(
        {
            "open": open_df[first_sym],
            "high": high_df[first_sym],
            "low": low_df[first_sym],
            "close": close_df[first_sym],
            "volume": vol_df[first_sym],
            "amount": amt_df[first_sym],
        },
        index=dates,
        dtype=float,
    )
    return {
        "close_df": close_df,
        "high_df": high_df,
        "low_df": low_df,
        "vol_df": vol_df,
        "amt_df": amt_df,
        "single_bars": single_bars,
    }


def _build_future_shock_panel(panel: Dict[str, Any], t_shock: int) -> Dict[str, Any]:
    """Keep bars [0..t_shock-1] bit-for-bit identical and shock bars [t_shock..] drastically."""
    import numpy as np

    close_s = panel["close_df"].copy()
    high_s = panel["high_df"].copy()
    low_s = panel["low_df"].copy()
    vol_s = panel["vol_df"].copy()
    amt_s = panel["amt_df"].copy()
    single_s = panel["single_bars"].copy()

    n_tail = len(close_s) - t_shock
    if n_tail > 0:
        rng = np.random.default_rng(99112233)
        for col_i, sym in enumerate(close_s.columns):
            sign = 1.0 if col_i % 2 == 0 else -1.0
            mult = np.exp(np.cumsum(sign * 0.045 + rng.normal(0.0, 0.035, size=n_tail)))
            close_s.iloc[t_shock:, col_i] = close_s.iloc[t_shock - 1, col_i] * mult
            high_s.iloc[t_shock:, col_i] = close_s.iloc[t_shock:, col_i] * 1.04
            low_s.iloc[t_shock:, col_i] = close_s.iloc[t_shock:, col_i] * 0.96
            vol_s.iloc[t_shock:, col_i] = vol_s.iloc[t_shock:, col_i] * (3.2 if col_i % 2 == 0 else 0.25)
            amt_s.iloc[t_shock:, col_i] = close_s.iloc[t_shock:, col_i] * vol_s.iloc[t_shock:, col_i]

        first_sym = close_s.columns[0]
        single_s.iloc[t_shock:, single_s.columns.get_loc("close")] = close_s[first_sym].iloc[t_shock:]
        single_s.iloc[t_shock:, single_s.columns.get_loc("open")] = close_s[first_sym].iloc[t_shock:] * 0.99
        single_s.iloc[t_shock:, single_s.columns.get_loc("high")] = high_s[first_sym].iloc[t_shock:]
        single_s.iloc[t_shock:, single_s.columns.get_loc("low")] = low_s[first_sym].iloc[t_shock:]
        single_s.iloc[t_shock:, single_s.columns.get_loc("volume")] = vol_s[first_sym].iloc[t_shock:]
        single_s.iloc[t_shock:, single_s.columns.get_loc("amount")] = amt_s[first_sym].iloc[t_shock:]

    return {
        "close_df": close_s,
        "high_df": high_s,
        "low_df": low_s,
        "vol_df": vol_s,
        "amt_df": amt_s,
        "single_bars": single_s,
    }


def _prefix_max_diff(a: Any, b: Any) -> Tuple[float, bool]:
    import numpy as np

    arr_a = np.asarray(a, dtype=float)
    arr_b = np.asarray(b, dtype=float)
    if arr_a.shape != arr_b.shape:
        return float("inf"), True
    nan_mismatch = bool(np.any(np.isnan(arr_a) ^ np.isnan(arr_b)))
    if nan_mismatch:
        return float("inf"), True
    both_finite = np.isfinite(arr_a) & np.isfinite(arr_b)
    if not np.any(both_finite):
        return 0.0, False
    return float(np.max(np.abs(arr_a[both_finite] - arr_b[both_finite]))), False


class _OutputContractError(ValueError):
    """Structured output contract violation raised before prefix/counterfactual comparison."""

    def __init__(self, code: str, detail: str) -> None:
        self.code = str(code)
        self.detail = str(detail)
        super().__init__(f"{self.code}: {self.detail}")


def _is_real_numeric_dtype(dt: Any) -> bool:
    import pandas as pd

    if pd.api.types.is_bool_dtype(dt) or pd.api.types.is_complex_dtype(dt):
        return False
    if pd.api.types.is_object_dtype(dt) or pd.api.types.is_string_dtype(dt):
        return False
    return bool(pd.api.types.is_numeric_dtype(dt))


def _validate_output_contract(
    out: Any,
    ref_df: Any,
    norm_kind: str,
    *,
    check_full_stats: bool = True,
) -> Any:
    """Validate skill output type, index, columns, dtype, finiteness, and variance prior to prefix checks."""
    import numpy as np
    import pandas as pd

    if not isinstance(out, pd.DataFrame):
        raise _OutputContractError(
            "INVALID_OUTPUT_TYPE",
            f"Expected pd.DataFrame return, got {type(out).__name__}.",
        )

    if len(out.index) != len(ref_df.index) or list(out.index) != list(ref_df.index):
        raise _OutputContractError(
            "INVALID_OUTPUT_INDEX",
            "Returned DataFrame index must match input index in exact order (no reversal, reset, or misalignment).",
        )

    if norm_kind in {"strategy_skill", "factor_skill"}:
        ref_cols = list(ref_df.columns)
        out_cols = list(out.columns)
        if len(out_cols) != len(ref_cols) or set(out_cols) != set(ref_cols) or bool(out.columns.has_duplicates):
            raise _OutputContractError(
                "INVALID_OUTPUT_COLUMNS",
                f"Returned DataFrame columns must match `close_df.columns` (expected {len(ref_cols)} unique symbols).",
            )
        if out_cols != ref_cols:
            out = out.reindex(columns=ref_df.columns)

        for col in out.columns:
            dt = out[col].dtype
            if not _is_real_numeric_dtype(dt):
                raise _OutputContractError(
                    "INVALID_OUTPUT_DTYPE",
                    f"Output column {col!r} has non-numeric dtype '{dt}'; expected float/int numeric values.",
                )

        vals = out.to_numpy(dtype=float)
        if np.isinf(vals).any():
            raise _OutputContractError(
                "NON_FINITE_OUTPUT",
                "Output matrix contains +/-Inf; guard denominators with `+ 1e-8` and replace/clip Inf.",
            )

        if norm_kind == "strategy_skill":
            if np.isnan(vals).any():
                raise _OutputContractError(
                    "NON_FINITE_OUTPUT",
                    "Strategy target weights must not contain NaN (fill warmup bars with 0.0).",
                )
            if float(np.min(vals)) < -1e-7:
                raise _OutputContractError(
                    "INVALID_STRATEGY_WEIGHTS",
                    f"Strategy target weights must be non-negative, min={float(np.min(vals)):.6f}.",
                )
            row_sums = np.sum(vals, axis=1)
            if float(np.max(row_sums)) > 1.0 + 1e-4:
                raise _OutputContractError(
                    "INVALID_STRATEGY_WEIGHTS",
                    f"Row weight sum exceeds 1.0 (max={float(np.max(row_sums)):.6f}).",
                )
            if check_full_stats and float(np.std(vals)) < 1e-6 and float(np.max(row_sums)) < 1e-4:
                raise _OutputContractError(
                    "INVALID_STRATEGY_WEIGHTS",
                    "Strategy weights are identically zero across the entire smoke window.",
                )
        else:
            if check_full_stats:
                finite_vals = vals[np.isfinite(vals)]
                if finite_vals.size < max(16, int(vals.size * 0.20)):
                    raise _OutputContractError(
                        "INVALID_FACTOR_OUTPUT",
                        f"Factor matrix has <20% finite coverage ({finite_vals.size}/{vals.size} finite values).",
                    )
                if float(np.std(finite_vals)) <= 1e-8:
                    raise _OutputContractError(
                        "INVALID_FACTOR_OUTPUT",
                        "Factor matrix has zero variance (constant output).",
                    )
        return out

    # data_analysis_skill
    req_cols = ["score", "upper_thresh", "lower_thresh", "detected"]
    missing_cols = [c for c in req_cols if c not in out.columns]
    if missing_cols:
        raise _OutputContractError(
            "INVALID_OUTPUT_COLUMNS",
            f"Returned DataFrame missing required columns: {missing_cols}.",
        )
    for col in ("score", "upper_thresh", "lower_thresh"):
        dt = out[col].dtype
        if not _is_real_numeric_dtype(dt):
            raise _OutputContractError(
                "INVALID_OUTPUT_DTYPE",
                f"Column {col!r} has non-numeric dtype '{dt}'.",
            )
        arr = out[col].to_numpy(dtype=float)
        if np.isinf(arr).any():
            raise _OutputContractError(
                "NON_FINITE_OUTPUT",
                f"`{col}` column contains +/-Inf.",
            )
    det_dt = out["detected"].dtype
    if not (pd.api.types.is_bool_dtype(det_dt) or _is_real_numeric_dtype(det_dt)):
        raise _OutputContractError(
            "INVALID_OUTPUT_DTYPE",
            f"Column 'detected' has non-boolean/non-numeric dtype '{det_dt}'.",
        )
    score_arr = out["score"].to_numpy(dtype=float)
    if check_full_stats:
        finite_scores = score_arr[np.isfinite(score_arr)]
        if finite_scores.size < max(25, int(score_arr.size * 0.20)) or float(np.std(finite_scores)) <= 1e-8:
            raise _OutputContractError(
                "INVALID_FACTOR_OUTPUT",
                "`score` column has insufficient finite values (<20%) or zero variance.",
            )
    return out


def _verify_skill_code_local(code: str, norm_kind: str) -> Dict[str, Any]:
    """Execute fresh-namespace multi-cut prefix invariance + counterfactual future-shock verification locally."""
    import numpy as np
    import pandas as pd

    fn_name = SKILL_CONTRACTS[norm_kind]["function_name"]
    panel = _synthetic_local_smoke_panel(n_bars=620, n_syms=8)
    close_df: pd.DataFrame = panel["close_df"]
    high_df: pd.DataFrame = panel["high_df"]
    low_df: pd.DataFrame = panel["low_df"]
    vol_df: pd.DataFrame = panel["vol_df"]
    amt_df: pd.DataFrame = panel["amt_df"]
    single_bars: pd.DataFrame = panel["single_bars"]

    total_bars = len(close_df)
    # Multi-cut points straddling len <= 150, len <= 200, and len <= 500 to defeat sleeper thresholds
    cuts = [
        max(48, int(total_bars * 0.22)),
        max(160, int(total_bars * 0.42)),
        max(220, int(total_bars * 0.66)),
        max(480, int(total_bars * 0.86)),
    ]
    cuts = sorted({c for c in cuts if 24 < c < total_bars})
    t_shock = max(24, min(total_bars - 12, int(0.84 * total_bars)))
    shocked = _build_future_shock_panel(panel, t_shock)

    try:
        fn_full = _compile_sandboxed_callable(code, norm_kind)
    except Exception as exc:
        return {
            "ok": False,
            "passed": False,
            "ast_safe": False,
            "smoke_run_passed": False,
            "lookahead_free": False,
            "smoke_source": "local_sandbox_prefix_invariance",
            "error": f"Sandbox compilation error: {exc}",
            "function_name": fn_name,
        }

    max_diff_seen = 0.0

    try:
        if norm_kind == "strategy_skill":
            params = {"max_gross_exposure": 0.95, "stop_loss_pct": 0.07, "window": 20}
            out_full = fn_full(close_df.copy(), high_df.copy(), low_df.copy(), vol_df.copy(), dict(params))
            out_full = _validate_output_contract(out_full, close_df, norm_kind, check_full_stats=True)

            # Short-window edge-case check (12 bars) in a fresh namespace
            fn_short = _compile_sandboxed_callable(code, norm_kind)
            out_short = fn_short(
                close_df.iloc[:12].copy(),
                high_df.iloc[:12].copy(),
                low_df.iloc[:12].copy(),
                vol_df.iloc[:12].copy(),
                dict(params),
            )
            _validate_output_contract(out_short, close_df.iloc[:12], norm_kind, check_full_stats=False)

            # Fresh-namespace multi-cut prefix invariance
            for t_cut in cuts:
                fn_cut = _compile_sandboxed_callable(code, norm_kind)
                out_prefix = fn_cut(
                    close_df.iloc[:t_cut].copy(),
                    high_df.iloc[:t_cut].copy(),
                    low_df.iloc[:t_cut].copy(),
                    vol_df.iloc[:t_cut].copy(),
                    dict(params),
                )
                out_prefix = _validate_output_contract(
                    out_prefix, close_df.iloc[:t_cut], norm_kind, check_full_stats=False
                )
                diff, nan_bad = _prefix_max_diff(
                    out_full.iloc[:t_cut].to_numpy(dtype=float),
                    out_prefix.to_numpy(dtype=float),
                )
                max_diff_seen = max(max_diff_seen, diff)
                if nan_bad or diff > 1e-8:
                    return {
                        "ok": False,
                        "passed": False,
                        "ast_safe": True,
                        "smoke_run_passed": True,
                        "lookahead_free": False,
                        "smoke_source": "local_sandbox_prefix_invariance",
                        "smoke_shape": [int(close_df.shape[0]), int(close_df.shape[1])],
                        "prefix_cuts": cuts,
                        "shock_cut": t_shock,
                        "max_prefix_diff": float(diff) if np.isfinite(diff) else 1.0,
                        "error": f"LOOKAHEAD_BIAS_DETECTED: Causal prefix invariance failed at t_cut={t_cut} (max_prefix_diff={diff:.2e}).",
                        "function_name": fn_name,
                    }

            # Fresh-namespace same-length counterfactual future-shock invariance
            fn_shock = _compile_sandboxed_callable(code, norm_kind)
            out_shock = fn_shock(
                shocked["close_df"].copy(),
                shocked["high_df"].copy(),
                shocked["low_df"].copy(),
                shocked["vol_df"].copy(),
                dict(params),
            )
            out_shock = _validate_output_contract(
                out_shock, shocked["close_df"], norm_kind, check_full_stats=False
            )
            s_diff, s_nan = _prefix_max_diff(
                out_full.iloc[:t_shock].to_numpy(dtype=float),
                out_shock.iloc[:t_shock].to_numpy(dtype=float),
            )
            max_diff_seen = max(max_diff_seen, s_diff)
            if s_nan or s_diff > 1e-8:
                return {
                    "ok": False,
                    "passed": False,
                    "ast_safe": True,
                    "smoke_run_passed": True,
                    "lookahead_free": False,
                    "smoke_source": "local_sandbox_prefix_invariance",
                    "smoke_shape": [int(close_df.shape[0]), int(close_df.shape[1])],
                    "prefix_cuts": cuts,
                    "shock_cut": t_shock,
                    "max_prefix_diff": float(s_diff) if np.isfinite(s_diff) else 1.0,
                    "error": f"LOOKAHEAD_BIAS_DETECTED: Future-shock invariance failed at t_cut={t_shock} (max_prefix_diff={s_diff:.2e}).",
                    "function_name": fn_name,
                }

        elif norm_kind == "factor_skill":
            out_full = fn_full(close_df.copy(), high_df.copy(), low_df.copy(), vol_df.copy(), amt_df.copy())
            out_full = _validate_output_contract(out_full, close_df, norm_kind, check_full_stats=True)

            fn_short = _compile_sandboxed_callable(code, norm_kind)
            out_short = fn_short(
                close_df.iloc[:12].copy(),
                high_df.iloc[:12].copy(),
                low_df.iloc[:12].copy(),
                vol_df.iloc[:12].copy(),
                amt_df.iloc[:12].copy(),
            )
            _validate_output_contract(out_short, close_df.iloc[:12], norm_kind, check_full_stats=False)

            for t_cut in cuts:
                fn_cut = _compile_sandboxed_callable(code, norm_kind)
                out_prefix = fn_cut(
                    close_df.iloc[:t_cut].copy(),
                    high_df.iloc[:t_cut].copy(),
                    low_df.iloc[:t_cut].copy(),
                    vol_df.iloc[:t_cut].copy(),
                    amt_df.iloc[:t_cut].copy(),
                )
                out_prefix = _validate_output_contract(
                    out_prefix, close_df.iloc[:t_cut], norm_kind, check_full_stats=False
                )
                diff, nan_bad = _prefix_max_diff(
                    out_full.iloc[:t_cut].to_numpy(dtype=float),
                    out_prefix.to_numpy(dtype=float),
                )
                max_diff_seen = max(max_diff_seen, diff)
                if nan_bad or diff > 1e-8:
                    return {
                        "ok": False,
                        "passed": False,
                        "ast_safe": True,
                        "smoke_run_passed": True,
                        "lookahead_free": False,
                        "smoke_source": "local_sandbox_prefix_invariance",
                        "smoke_shape": [int(close_df.shape[0]), int(close_df.shape[1])],
                        "prefix_cuts": cuts,
                        "shock_cut": t_shock,
                        "max_prefix_diff": float(diff) if np.isfinite(diff) else 1.0,
                        "error": f"LOOKAHEAD_BIAS_DETECTED: Factor causal prefix invariance failed at t_cut={t_cut} (max_prefix_diff={diff:.2e}).",
                        "function_name": fn_name,
                    }

            fn_shock = _compile_sandboxed_callable(code, norm_kind)
            out_shock = fn_shock(
                shocked["close_df"].copy(),
                shocked["high_df"].copy(),
                shocked["low_df"].copy(),
                shocked["vol_df"].copy(),
                shocked["amt_df"].copy(),
            )
            out_shock = _validate_output_contract(
                out_shock, shocked["close_df"], norm_kind, check_full_stats=False
            )
            s_diff, s_nan = _prefix_max_diff(
                out_full.iloc[:t_shock].to_numpy(dtype=float),
                out_shock.iloc[:t_shock].to_numpy(dtype=float),
            )
            max_diff_seen = max(max_diff_seen, s_diff)
            if s_nan or s_diff > 1e-8:
                return {
                    "ok": False,
                    "passed": False,
                    "ast_safe": True,
                    "smoke_run_passed": True,
                    "lookahead_free": False,
                    "smoke_source": "local_sandbox_prefix_invariance",
                    "smoke_shape": [int(close_df.shape[0]), int(close_df.shape[1])],
                    "prefix_cuts": cuts,
                    "shock_cut": t_shock,
                    "max_prefix_diff": float(s_diff) if np.isfinite(s_diff) else 1.0,
                    "error": f"LOOKAHEAD_BIAS_DETECTED: Factor future-shock invariance failed at t_cut={t_shock} (max_prefix_diff={s_diff:.2e}).",
                    "function_name": fn_name,
                }

        else:  # data_analysis_skill
            def _extract_da_mat(df_res: pd.DataFrame, limit: Optional[int] = None) -> Any:
                sl = df_res.iloc[:limit] if limit is not None else df_res
                return np.column_stack(
                    [
                        pd.to_numeric(sl["score"], errors="coerce").to_numpy(dtype=float),
                        pd.to_numeric(sl["upper_thresh"], errors="coerce").to_numpy(dtype=float),
                        pd.to_numeric(sl["lower_thresh"], errors="coerce").to_numpy(dtype=float),
                        sl["detected"].astype(bool).astype(float).to_numpy(dtype=float),
                    ]
                )

            out_full = fn_full(single_bars.copy(), 20)
            out_full = _validate_output_contract(out_full, single_bars, norm_kind, check_full_stats=True)

            fn_short = _compile_sandboxed_callable(code, norm_kind)
            out_short = fn_short(single_bars.iloc[:12].copy(), 10)
            _validate_output_contract(out_short, single_bars.iloc[:12], norm_kind, check_full_stats=False)

            for t_cut in cuts:
                fn_cut = _compile_sandboxed_callable(code, norm_kind)
                out_prefix = fn_cut(single_bars.iloc[:t_cut].copy(), 20)
                out_prefix = _validate_output_contract(
                    out_prefix, single_bars.iloc[:t_cut], norm_kind, check_full_stats=False
                )
                diff, nan_bad = _prefix_max_diff(_extract_da_mat(out_full, t_cut), _extract_da_mat(out_prefix))
                max_diff_seen = max(max_diff_seen, diff)
                if nan_bad or diff > 1e-8:
                    return {
                        "ok": False,
                        "passed": False,
                        "ast_safe": True,
                        "smoke_run_passed": True,
                        "lookahead_free": False,
                        "smoke_source": "local_sandbox_prefix_invariance",
                        "smoke_shape": [int(single_bars.shape[0]), int(single_bars.shape[1])],
                        "prefix_cuts": cuts,
                        "shock_cut": t_shock,
                        "max_prefix_diff": float(diff) if np.isfinite(diff) else 1.0,
                        "error": f"LOOKAHEAD_BIAS_DETECTED: Data analysis causal prefix invariance failed at t_cut={t_cut} (max_prefix_diff={diff:.2e}).",
                        "function_name": fn_name,
                    }

            fn_shock = _compile_sandboxed_callable(code, norm_kind)
            out_shock = fn_shock(shocked["single_bars"].copy(), 20)
            out_shock = _validate_output_contract(
                out_shock, shocked["single_bars"], norm_kind, check_full_stats=False
            )
            s_diff, s_nan = _prefix_max_diff(_extract_da_mat(out_full, t_shock), _extract_da_mat(out_shock, t_shock))
            max_diff_seen = max(max_diff_seen, s_diff)
            if s_nan or s_diff > 1e-8:
                return {
                    "ok": False,
                    "passed": False,
                    "ast_safe": True,
                    "smoke_run_passed": True,
                    "lookahead_free": False,
                    "smoke_source": "local_sandbox_prefix_invariance",
                    "smoke_shape": [int(single_bars.shape[0]), int(single_bars.shape[1])],
                    "prefix_cuts": cuts,
                    "shock_cut": t_shock,
                    "max_prefix_diff": float(s_diff) if np.isfinite(s_diff) else 1.0,
                    "error": f"LOOKAHEAD_BIAS_DETECTED: Data analysis future-shock invariance failed at t_cut={t_shock} (max_prefix_diff={s_diff:.2e}).",
                    "function_name": fn_name,
                }
    except _OutputContractError as exc:
        return {
            "ok": False,
            "passed": False,
            "ast_safe": True,
            "smoke_run_passed": False,
            "lookahead_free": False,
            "smoke_source": "local_sandbox_prefix_invariance",
            "error_code": exc.code,
            "error": f"{exc.code}: {exc.detail}",
            "function_name": fn_name,
        }
    except Exception as exc:
        return {
            "ok": False,
            "passed": False,
            "ast_safe": True,
            "smoke_run_passed": False,
            "lookahead_free": False,
            "smoke_source": "local_sandbox_prefix_invariance",
            "error": f"Local sandbox verification error: {exc}",
            "function_name": fn_name,
        }

    smoke_shape = (
        [int(single_bars.shape[0]), int(single_bars.shape[1])]
        if norm_kind == "data_analysis_skill"
        else [int(close_df.shape[0]), int(close_df.shape[1])]
    )
    return {
        "ok": True,
        "passed": True,
        "ast_safe": True,
        "smoke_run_passed": True,
        "lookahead_free": True,
        "smoke_source": "local_sandbox_prefix_invariance",
        "smoke_shape": smoke_shape,
        "prefix_cuts": cuts,
        "shock_cut": t_shock,
        "max_prefix_diff": float(max_diff_seen),
        "function_name": fn_name,
    }


def verify_skill_code_runtime(
    code: str,
    skill_kind: str,
    *,
    allow_local_fallback: bool = True,
) -> Dict[str, Any]:
    """Validate AST safety locally, then run remote backend or local fresh-namespace causal verification (fail-closed)."""
    norm_kind = normalize_skill_kind(skill_kind)
    fn_name = SKILL_CONTRACTS[norm_kind]["function_name"]
    ast_res = validate_skill_code_ast(code, norm_kind)
    if not ast_res.get("ok"):
        return {
            "ok": False,
            "passed": False,
            "ast_safe": False,
            "smoke_run_passed": False,
            "lookahead_free": False,
            "error": str(ast_res.get("error")),
            "function_name": fn_name,
        }

    from . import remote_backtest

    remote_unavailable_reason = ""
    if not _is_offline_staging() and remote_backtest.has_remote_sandbox():
        try:
            remote_res = remote_backtest.verify_remote_skill_code(
                norm_kind,
                code,
                mode="verify",
                timeout=45.0,
            )
            if isinstance(remote_res, dict):
                out = dict(remote_res)
                out.setdefault("ast_safe", True)
                out.setdefault("function_name", fn_name)
                passed = bool(out.get("ok", out.get("passed", False)))
                out["ok"] = passed
                out["passed"] = passed
                if not passed:
                    out.setdefault("lookahead_free", False)
                    out.setdefault("smoke_run_passed", False)
                return out
            remote_unavailable_reason = "Remote sandbox returned invalid verification response."
        except remote_backtest.RemoteSandboxAuthError as exc:
            return {
                "ok": False,
                "passed": False,
                "ast_safe": True,
                "smoke_run_passed": False,
                "lookahead_free": False,
                "smoke_source": "remote_auth_rejected",
                "error": str(exc) or "REMOTE_SANDBOX_AUTH_ERROR",
                "function_name": fn_name,
            }
        except remote_backtest.RemoteSandboxUnavailableError as exc:
            remote_unavailable_reason = str(exc) or "REMOTE_SANDBOX_VERIFICATION_UNAVAILABLE"
        except ValueError as exc:
            return {
                "ok": False,
                "passed": False,
                "ast_safe": True,
                "smoke_run_passed": False,
                "lookahead_free": False,
                "error": str(exc),
                "function_name": fn_name,
            }

    if allow_local_fallback and os.environ.get("ROOFTOP_DISABLE_LOCAL_SANDBOX") != "1":
        try:
            import numpy as _np_check  # noqa: F401
            import pandas as _pd_check  # noqa: F401

            local_available = True
        except Exception:
            local_available = False
        if local_available:
            return _verify_skill_code_local(code, norm_kind)

    return {
        "ok": False,
        "passed": False,
        "ast_safe": True,
        "smoke_run_passed": False,
        "lookahead_free": False,
        "smoke_source": "unavailable",
        "error": "REMOTE_SANDBOX_VERIFICATION_UNAVAILABLE",
        "detail": remote_unavailable_reason or "Remote sandbox unavailable and local verification disabled.",
        "function_name": fn_name,
    }


def verify_skill_code_strict(code: str, skill_kind: str = "strategy_skill") -> Dict[str, Any]:
    """Strict AST + sandbox runtime + zero-lookahead prefix invariance gate."""
    res = verify_skill_code_runtime(code, skill_kind)
    out = dict(res)
    out["passed"] = bool(res.get("ok"))
    return out


# ---------------------------------------------------------------------------
# Domain-Aware Verified Code Compiler (Offline / Self-Repair Guaranteed Gate)
# ---------------------------------------------------------------------------


def _extract_int_hint(text: str, pattern: str, default: int, lo: int, hi: int) -> int:
    m = re.search(pattern, text, flags=re.IGNORECASE)
    if not m:
        return default
    try:
        val = int(m.group(1))
        return max(lo, min(hi, val))
    except Exception:
        return default


def _compile_factor_domain_code(
    skill_id: str,
    title: str,
    skill_markdown: str,
    custom_instruction: str = "",
) -> str:
    sid = str(skill_id or "").strip().lower()
    blob = f"{sid}\n{title}\n{custom_instruction}\n{skill_markdown[:2400]}".lower()

    if "mom-crowding-ortho" in sid or ("正交" in blob and "拥挤" in blob and "低波" not in sid):
        mom_w = _extract_int_hint(custom_instruction or title, r"(\d+)\s*[日dD]\s*动量", 20, 5, 90)
        return f'''import numpy as np
import pandas as pd


def compute_factor_matrix(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    amt_df: pd.DataFrame,
) -> pd.DataFrame:
    """20日风险调整动量与换手拥挤度截面正交因子 + 极值上影线诱多惩罚 (严格因果 <= t)."""
    eps = 1e-8
    ret_1d = close_df.pct_change(1).fillna(0.0)
    mom_raw = close_df.pct_change({mom_w})
    rvol = ret_1d.rolling({mom_w}, min_periods=5).std().clip(lower=1e-4)
    risk_adj_mom = mom_raw / (rvol + eps)

    # 短期/中期成交量拥挤度比值: log(1 + Vol_5D / Vol_20D)
    vol_fast = vol_df.rolling(5, min_periods=2).mean()
    vol_slow = vol_df.rolling(20, min_periods=5).mean()
    crowding = np.log1p((vol_fast / (vol_slow + eps)).clip(lower=0.0, upper=20.0))

    # 截面标准化工具函数 (仅在当日横截面内标准化, 零未来函数)
    def _cs_z(mat: pd.DataFrame) -> pd.DataFrame:
        mu = mat.mean(axis=1)
        sd = mat.std(axis=1).replace(0.0, np.nan)
        return mat.sub(mu, axis=0).div(sd + eps, axis=0)

    z_mom = _cs_z(risk_adj_mom)
    z_crowd = _cs_z(crowding)

    # 逐日截面 OLS 正交化: 剥离拥挤度线性暴露 e_i = z_mom - beta_t * z_crowd
    cov_mc = (z_mom * z_crowd).mean(axis=1)
    var_c = (z_crowd * z_crowd).mean(axis=1) + 1e-6
    beta_t = (cov_mc / var_c).fillna(0.0)
    ortho_mom = z_mom.sub(z_crowd.mul(beta_t, axis=0))

    # 高位长上影线诱多过热惩罚: 近5日上影线占全天振幅比例
    prev_close = close_df.shift(1).fillna(close_df)
    body_top = np.maximum(close_df, prev_close)
    bar_range = (high_df - low_df).clip(lower=close_df * 1e-4 + eps)
    upper_wick_ratio = ((high_df - body_top).clip(lower=0.0) / bar_range).rolling(5, min_periods=2).mean()
    z_wick = _cs_z(upper_wick_ratio).clip(lower=-3.0, upper=3.0).fillna(0.0)

    raw_score = ortho_mom - 0.32 * z_wick.clip(lower=0.0)
    final_score = _cs_z(raw_score).clip(lower=-3.5, upper=3.5)
    return final_score.replace([np.inf, -np.inf], np.nan)
'''

    if "lowvol-reversal-shield" in sid or ("低波" in blob and ("超跌" in blob or "反转" in blob or "护盾" in blob)):
        rev_w = _extract_int_hint(custom_instruction or title, r"(\d+)\s*[日dD]\s*(?:超跌|反转|均线)", 10, 5, 60)
        return f'''import numpy as np
import pandas as pd


def compute_factor_matrix(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    amt_df: pd.DataFrame,
) -> pd.DataFrame:
    """特质低波与{rev_w}日超跌均值回归 + 下行波动加速接飞刀护盾因子 (严格因果 <= t)."""
    eps = 1e-8
    ret_1d = close_df.pct_change(1).fillna(0.0)

    def _cs_z(mat: pd.DataFrame) -> pd.DataFrame:
        mu = mat.mean(axis=1)
        sd = mat.std(axis=1).replace(0.0, np.nan)
        return mat.sub(mu, axis=0).div(sd + eps, axis=0)

    # 1) 20日已实现低波溢价 (-RealizedVol_20D)
    realized_vol_20 = ret_1d.rolling(20, min_periods=5).std()
    low_vol_z = _cs_z(-realized_vol_20)

    # 2) {rev_w}日均线偏离超跌均值回归 Z-score
    ma_rev = close_df.rolling({rev_w}, min_periods=3).mean()
    dev_rev = (close_df - ma_rev) / (ma_rev + eps)
    oversold_rev_z = _cs_z(-dev_rev)

    # 3) 下行半波动加速护盾: 防止在基本面崩塌放量破位下跌中盲目抄底("接飞刀")
    downside_sq = (ret_1d.clip(upper=0.0)) ** 2
    down_vol_5 = np.sqrt(downside_sq.rolling(5, min_periods=2).mean() + eps)
    down_vol_20 = np.sqrt(downside_sq.rolling(20, min_periods=5).mean() + eps)
    knife_accel = (down_vol_5 / (down_vol_20 + eps)).clip(lower=0.2, upper=5.0)
    vol_surge = (vol_df.rolling(3, min_periods=1).mean() / (vol_df.rolling(20, min_periods=5).mean() + eps)).clip(0.2, 5.0)

    # 当下行半波动陡增 (>1.35x) 且伴随放量宣泄未企稳时, 衰减反转项权重并施加风险惩罚
    shield_gate = (1.0 / (1.0 + np.maximum(0.0, knife_accel - 1.25) * vol_surge)).clip(lower=0.15, upper=1.0)
    knife_penalty = _cs_z(np.maximum(0.0, knife_accel - 1.35) * vol_surge).clip(lower=0.0, upper=3.0).fillna(0.0)

    composite = 0.52 * low_vol_z + 0.48 * (oversold_rev_z * shield_gate) - 0.30 * knife_penalty
    return _cs_z(composite).clip(lower=-3.5, upper=3.5).replace([np.inf, -np.inf], np.nan)
'''

    if "trend-efficiency-liquidity" in sid or ("考夫曼" in blob or "kaufman" in blob or "amihud" in blob):
        ker_w = _extract_int_hint(custom_instruction or title, r"(\d+)\s*[日dD]", 20, 8, 60)
        return f'''import numpy as np
import pandas as pd


def compute_factor_matrix(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    amt_df: pd.DataFrame,
) -> pd.DataFrame:
    """{ker_w}日考夫曼路径效率 (KER) × 有向趋势强度 × Amihud 流动性确认因子 (严格因果 <= t)."""
    eps = 1e-8

    def _cs_z(mat: pd.DataFrame) -> pd.DataFrame:
        mu = mat.mean(axis=1)
        sd = mat.std(axis=1).replace(0.0, np.nan)
        return mat.sub(mu, axis=0).div(sd + eps, axis=0)

    # 1) 考夫曼效率系数 KER = |Close_t - Close_(t-W)| / sum(|Delta Close|)
    net_disp = (close_df - close_df.shift({ker_w})).abs()
    path_len = close_df.diff(1).abs().rolling({ker_w}, min_periods=5).sum()
    ker = (net_disp / (path_len + eps)).clip(lower=0.0, upper=1.0)

    # 2) 有向趋势收益与平滑斜率确认
    signed_ret = close_df.pct_change({ker_w})
    ma_fast = close_df.rolling(10, min_periods=3).mean()
    ma_slow = close_df.rolling({ker_w}, min_periods=5).mean()
    trend_align = ((ma_fast - ma_slow) / (ma_slow + eps)).clip(lower=-0.5, upper=0.5)
    efficient_trend = ker * _cs_z(0.65 * signed_ret + 0.35 * trend_align)

    # 3) Amihud 非流动性冲击惩罚: mean(|r_t| / Amount_t) 越低代表机构真实承接深度越好
    ret_abs = close_df.pct_change(1).abs().fillna(0.0)
    safe_amt = amt_df.clip(lower=1.0)
    amihud_20 = np.log1p((ret_abs / safe_amt) * 1e8).rolling({ker_w}, min_periods=5).mean()
    liquidity_confirm_z = _cs_z(-amihud_20).clip(lower=-2.5, upper=2.5).fillna(0.0)

    # 过滤缩量虚涨(高非流动性冲击下虚高的趋势)
    liq_multiplier = (1.0 + 0.22 * liquidity_confirm_z).clip(lower=0.45, upper=1.55)
    composite = efficient_trend * liq_multiplier + 0.25 * liquidity_confirm_z
    return _cs_z(composite).clip(lower=-3.5, upper=3.5).replace([np.inf, -np.inf], np.nan)
'''

    if "60d-resistance" in sid or ("压力" in blob and ("盈亏比" in blob or "ma60" in blob)):
        res_w = _extract_int_hint(custom_instruction or title, r"(\d+)\s*[日dD]", 60, 20, 120)
        return f'''import numpy as np
import pandas as pd


def compute_factor_matrix(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    amt_df: pd.DataFrame,
) -> pd.DataFrame:
    """量价结构·{res_w}日密集成交压力空间与 MA60 缩量回踩韧性盈亏比因子 (严格因果 <= t)."""
    eps = 1e-8

    def _cs_z(mat: pd.DataFrame) -> pd.DataFrame:
        mu = mat.mean(axis=1)
        sd = mat.std(axis=1).replace(0.0, np.nan)
        return mat.sub(mu, axis=0).div(sd + eps, axis=0)

    # 1) 距过去 {res_w} 日最高密集成交压力位的上方百分比空间
    high_w = high_df.rolling({res_w}, min_periods=15).max()
    upside_room = ((high_w - close_df) / (close_df + eps)).clip(lower=0.0, upper=0.80)

    # 距强阻力 < 3.8% 且近期已累积较大涨幅时盈亏比恶化(不追高惩罚); 6%~24% 为黄金盈亏比甜蜜区
    ret_20 = close_df.pct_change(20).fillna(0.0)
    crowded_ceiling_penalty = np.where((upside_room <= 0.038) & (ret_20 > 0.04), -1.35, 0.0)
    sweet_spot_rr = np.exp(-((upside_room - 0.13) ** 2) / (2.0 * (0.095 ** 2)))
    rr_component = pd.DataFrame(sweet_spot_rr + crowded_ceiling_penalty, index=close_df.index, columns=close_df.columns)

    # 2) MA60 央行/机构底仓支撑韧性 (Close >= 0.985 * MA60 + 下影线吸收)
    ma_60 = close_df.rolling({res_w}, min_periods=15).mean()
    ma_ratio = close_df / (ma_60 + eps)
    # 守住 0.985 * MA60 且未过度透支 (< 1.18 * MA60)
    floor_hold = ((ma_ratio >= 0.985) & (ma_ratio <= 1.18)).astype(float)
    breakdown_pen = np.where(ma_ratio < 0.975, -0.85, 0.0)

    # 3) 缩量回踩与下影线承接度确认
    vol_ratio = (vol_df.rolling(5, min_periods=2).mean() / (vol_df.rolling(20, min_periods=5).mean() + eps)).clip(0.2, 4.0)
    prev_c = close_df.shift(1).fillna(close_df)
    lower_wick = (np.minimum(close_df, prev_c) - low_df).clip(lower=0.0) / ((high_df - low_df).clip(lower=close_df * 1e-4 + eps))
    pullback_support = floor_hold * (1.25 - 0.35 * vol_ratio.clip(upper=2.2)) + 0.40 * lower_wick.rolling(5, min_periods=2).mean()

    raw_factor = 0.50 * _cs_z(rr_component) + 0.35 * _cs_z(pullback_support + breakdown_pen) + 0.15 * _cs_z(ret_20)
    return _cs_z(raw_factor).clip(lower=-3.5, upper=3.5).replace([np.inf, -np.inf], np.nan)
'''

    # Custom / general factor synthesis based on markdown & custom_instruction cues
    lookback = _extract_int_hint(f"{custom_instruction} {title}", r"(\d+)\s*[日dD天]", 20, 5, 90)
    w_mom = 0.45 if ("动量" in blob or "趋势" in blob or "momentum" in blob) else 0.25
    w_rev = 0.45 if ("反转" in blob or "超跌" in blob or "均值回归" in blob or "reversion" in blob) else 0.20
    w_lowvol = 0.35 if ("低波" in blob or "波动" in blob or "防守" in blob or "vol" in blob) else 0.25
    w_liq = 0.25
    return f'''import numpy as np
import pandas as pd


def compute_factor_matrix(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    amt_df: pd.DataFrame,
) -> pd.DataFrame:
    """Agent Chat 验证合成截面多因子评分矩阵 (窗口={lookback}日, 严格因果 <= t)."""
    eps = 1e-8

    def _cs_z(mat: pd.DataFrame) -> pd.DataFrame:
        mu = mat.mean(axis=1)
        sd = mat.std(axis=1).replace(0.0, np.nan)
        return mat.sub(mu, axis=0).div(sd + eps, axis=0)

    ret_1d = close_df.pct_change(1).fillna(0.0)
    vol_w = ret_1d.rolling({lookback}, min_periods=5).std().clip(lower=1e-4)

    # 风险调整趋势动量项
    mom_term = _cs_z(close_df.pct_change({lookback}) / (vol_w + eps))
    # 短期偏离均值回归项
    ma_short = close_df.rolling(max(5, {lookback} // 2), min_periods=3).mean()
    rev_term = _cs_z(-(close_df - ma_short) / (ma_short + eps))
    # 特质低波稳健项
    lowvol_term = _cs_z(-vol_w)
    # 换手拥挤度与流动性质量修正项
    vol_crowd = np.log1p((vol_df.rolling(5, min_periods=2).mean() / (vol_df.rolling({lookback}, min_periods=5).mean() + eps)).clip(0.0, 15.0))
    crowd_pen = _cs_z(-vol_crowd)

    raw = ({w_mom:.2f} * mom_term) + ({w_rev:.2f} * rev_term) + ({w_lowvol:.2f} * lowvol_term) + ({w_liq:.2f} * crowd_pen)
    return _cs_z(raw).clip(lower=-3.5, upper=3.5).replace([np.inf, -np.inf], np.nan)
'''


def _compile_data_analysis_domain_code(
    skill_id: str,
    title: str,
    skill_markdown: str,
    custom_instruction: str = "",
) -> str:
    sid = str(skill_id or "").strip().lower()
    blob = f"{sid}\n{title}\n{custom_instruction}\n{skill_markdown[:2400]}".lower()

    if "60d-resistance-double-top" in sid or ("双头" in blob and "压力" in blob):
        return '''import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """量价结构·60日密集成交压力区与双头量价背离诊断算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    w_res = max(20, w * 3 if w <= 25 else w)

    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    o_raw = pd.to_numeric(df_bars["open"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_raw = pd.to_numeric(df_bars["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)

    # 因果滚动 3.5×MAD 抗尖峰清洗 (防脏数据孤立尖峰扭曲压力区与分位数)
    c_med = c_raw.rolling(w, min_periods=2).median().fillna(c_raw)
    c_mad = (c_raw - c_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    close = c_raw.clip(c_med - 3.5 * (1.4826 * c_mad + eps), c_med + 3.5 * (1.4826 * c_mad + eps))
    spread_med = (h_raw - c_raw).clip(lower=0.0).rolling(w, min_periods=1).median().fillna(0.0)
    high = np.maximum(close, h_raw.clip(upper=c_med + 4.2 * (1.4826 * c_mad + eps) + spread_med))
    low = l_raw.clip(upper=close, lower=np.maximum(eps, c_med - 4.2 * (1.4826 * c_mad + eps)))
    open_p = o_raw.clip(lower=low, upper=high)
    log_v = np.log1p(v_raw)
    lv_med = log_v.rolling(w, min_periods=2).median().fillna(log_v)
    lv_mad = (log_v - lv_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    log_v_clean = log_v.clip(lv_med - 3.5 * (1.4826 * lv_mad + 1e-4), lv_med + 3.5 * (1.4826 * lv_mad + 1e-4))

    # 1) 距滚动密集成交压力区百分比空间 Upside_Room_Pct = (High_W - Close) / Close
    prev_high_w = high.rolling(w_res, min_periods=5).max()
    upside_room_pct = ((prev_high_w - close) / (close + eps)).clip(lower=0.0, upper=0.60)
    resistance_proximity = np.exp(-upside_room_pct / 0.042)

    # 2) 双头量价背离: 逼近前高阻力 (<4%) 且对数量能相对峰值回落 + 上影线受阻 + ATR 张力蓄势
    lv_fast = log_v_clean.rolling(max(3, w // 4), min_periods=2).mean()
    lv_peak = lv_fast.rolling(w_res, min_periods=5).max()
    vol_shrink_div = (lv_peak - lv_fast).clip(lower=0.0, upper=2.5)

    bar_rng = (high - low).clip(lower=close * 1e-4 + eps)
    upper_wick = ((high - np.maximum(open_p, close)).clip(lower=0.0) / bar_rng).rolling(3, min_periods=1).mean()
    atr_fast = bar_rng.rolling(max(3, w // 4), min_periods=2).mean()
    atr_slow = bar_rng.rolling(w, min_periods=4).mean()
    atr_tension = (atr_fast / (atr_slow + eps)).clip(0.4, 2.8)

    raw_hazard = (0.48 * resistance_proximity * (0.55 + 0.45 * vol_shrink_div) + 0.27 * upper_wick + 0.25 * (atr_tension - 0.85))
    r_med = raw_hazard.rolling(w * 2, min_periods=4).median().fillna(raw_hazard)
    r_mad = (raw_hazard - r_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    z_score = ((raw_hazard - r_med) / (1.4826 * r_mad + 1e-5)).clip(-3.5, 4.5)
    score = z_score.where(has_var, 0.0).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    upper_thresh = pd.Series(1.28, index=df_bars.index, dtype=float)
    lower_thresh = pd.Series(-1.15, index=df_bars.index, dtype=float)
    detected = (score >= upper_thresh) & has_var

    return pd.DataFrame(
        {
            "score": score.astype(float),
            "upper_thresh": upper_thresh,
            "lower_thresh": lower_thresh,
            "detected": detected.fillna(False).astype(bool),
        },
        index=df_bars.index,
    )
'''

    if "ma60-pinbar-vs-breakdown" in sid or ("单针探底" in blob or "插针" in blob or "pinbar" in blob):
        return '''import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """均线结构·MA60 单针探底插针 vs 反抽不过有效跌破鉴别算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    ma_len = max(20, w * 3 if w <= 25 else w)

    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    o_raw = pd.to_numeric(df_bars["open"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_raw = pd.to_numeric(df_bars["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)

    c_med = c_raw.rolling(w, min_periods=2).median().fillna(c_raw)
    c_mad = (c_raw - c_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    close = c_raw.clip(c_med - 3.5 * (1.4826 * c_mad + eps), c_med + 3.5 * (1.4826 * c_mad + eps))
    high = np.maximum(close, h_raw.clip(c_med - 4.0 * (1.4826 * c_mad + eps), c_med + 4.0 * (1.4826 * c_mad + eps)))
    low = np.minimum(close, np.maximum(eps, l_raw.clip(c_med - 4.0 * (1.4826 * c_mad + eps), c_med + 4.0 * (1.4826 * c_mad + eps))))
    open_p = o_raw.clip(lower=low, upper=high)
    log_v = np.log1p(v_raw)
    lv_med = log_v.rolling(w, min_periods=2).median().fillna(log_v)
    lv_mad = (log_v - lv_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    lv_clean = log_v.clip(lv_med - 3.5 * (1.4826 * lv_mad + 1e-4), lv_med + 3.5 * (1.4826 * lv_mad + 1e-4))

    ma_anchor = close.rolling(ma_len, min_periods=5).mean()
    bar_rng = (high - low).clip(lower=close * 1e-4 + eps)

    # 1) 单针探底洗盘吸收强度: 均线附近长下影线收回 Close >= 0.985 * MA60 + 波幅收敛蓄势比
    lower_shadow = ((np.minimum(open_p, close) - low).clip(lower=0.0) / bar_rng).rolling(3, min_periods=1).mean()
    support_touch = np.exp(-(((low / (ma_anchor + eps)) - 0.995) ** 2) / (2.0 * (0.045 ** 2)))
    pinbar_absorb = lower_shadow * (0.45 + 0.55 * support_touch) * (close >= 0.982 * ma_anchor).astype(float)

    # 2) 反抽不过有效破位张力: 偏离均线张力 × ATR 快慢波幅压缩蓄势比 (捕捉破位/反抽前的波幅拐点)
    atr_fast = bar_rng.rolling(max(3, w // 3), min_periods=2).mean()
    atr_slow = bar_rng.rolling(ma_len, min_periods=5).mean()
    atr_squeeze = (atr_slow / (atr_fast + eps)).clip(0.35, 3.2)
    ma_dev_tension = ((close - ma_anchor).abs() / (atr_fast + eps)).clip(0.0, 4.0)
    below_ma = (close < 0.995 * ma_anchor).rolling(3, min_periods=1).mean()
    failed_retest = (high.rolling(3, min_periods=1).max() <= 1.008 * ma_anchor).astype(float)
    vol_confirm = ((lv_clean - lv_med).clip(-1.0, 2.0) * 0.20 + 1.0)
    breakdown_force = (0.45 * below_ma * (0.4 + 0.6 * failed_retest) + 0.55 * (ma_dev_tension / 2.5)) * atr_squeeze

    # 综合关键支撑位博弈拐点强度 (单针洗盘反转张力 + 有效破位蓄势张力)
    pivot_intensity = (0.42 * pinbar_absorb * atr_squeeze + 0.58 * breakdown_force) * vol_confirm
    p_med = pivot_intensity.rolling(w * 2, min_periods=4).median().fillna(pivot_intensity)
    p_mad = (pivot_intensity - p_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((pivot_intensity - p_med) / (1.4826 * p_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0)
    score = score.replace([np.inf, -np.inf], 0.0).fillna(0.0)
    upper_thresh = pd.Series(1.32, index=df_bars.index, dtype=float)
    lower_thresh = pd.Series(-1.10, index=df_bars.index, dtype=float)
    detected = (score >= upper_thresh) & has_var

    return pd.DataFrame(
        {
            "score": score.astype(float),
            "upper_thresh": upper_thresh,
            "lower_thresh": lower_thresh,
            "detected": detected.fillna(False).astype(bool),
        },
        index=df_bars.index,
    )
'''

    if "three-band-cost-overheat" in sid or ("三段式" in blob or "成本通道" in blob or "过热反噬" in blob):
        return '''import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """成本通道·三段式边际成本通道偏离与 >=1.25x 过热反噬诊断算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    cost_win = max(24, w * 3 if w <= 25 else w)

    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_raw = pd.to_numeric(df_bars["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)

    c_med = c_raw.rolling(w, min_periods=2).median().fillna(c_raw)
    c_mad = (c_raw - c_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    close = c_raw.clip(c_med - 3.5 * (1.4826 * c_mad + eps), c_med + 3.5 * (1.4826 * c_mad + eps))
    high = np.maximum(close, h_raw.clip(c_med - 4.0 * (1.4826 * c_mad + eps), c_med + 4.0 * (1.4826 * c_mad + eps)))
    low = np.minimum(close, np.maximum(eps, l_raw.clip(c_med - 4.0 * (1.4826 * c_mad + eps), c_med + 4.0 * (1.4826 * c_mad + eps))))
    log_v = np.log1p(v_raw)
    lv_med = log_v.rolling(w, min_periods=2).median().fillna(log_v)
    lv_mad = (log_v - lv_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    vol_clean = np.expm1(log_v.clip(lv_med - 3.5 * (1.4826 * lv_mad + 1e-4), lv_med + 3.5 * (1.4826 * lv_mad + 1e-4))).clip(lower=1.0)

    # 1) 滚动成交量加权 + 低分位复合边际成本锚定线 (Marginal_Cost_Anchor)
    tp = (high + low + close) / 3.0
    vwap_anchor = (tp * vol_clean).rolling(cost_win, min_periods=5).sum() / (vol_clean.rolling(cost_win, min_periods=5).sum() + eps)
    q25_anchor = close.rolling(cost_win, min_periods=5).quantile(0.25)
    marginal_cost = 0.45 * vwap_anchor + 0.55 * q25_anchor

    # 2) 三段式成本比值 Cost_Band_Ratio 与波动扩张张力
    cost_band_ratio = close / (marginal_cost + eps)
    tr_pct = ((high - low) / (close + eps)).rolling(max(3, w // 4), min_periods=2).mean()
    tr_base = ((high - low) / (close + eps)).rolling(w, min_periods=4).median()
    vol_exp_z = (tr_pct / (tr_base + eps)).clip(0.4, 3.0)

    # 度量处于 >=1.25x 过热冲击带或极端破位区的均值回归张力
    overheat_tension = np.maximum(0.0, cost_band_ratio - 1.12) * 2.2 + np.maximum(0.0, 1.02 - cost_band_ratio) * 1.6
    channel_shock = (0.58 * overheat_tension + 0.42 * (vol_exp_z - 0.85)) * vol_exp_z

    s_med = channel_shock.rolling(w * 2, min_periods=4).median().fillna(channel_shock)
    s_mad = (channel_shock - s_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((channel_shock - s_med) / (1.4826 * s_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0)
    score = score.replace([np.inf, -np.inf], 0.0).fillna(0.0)
    upper_thresh = pd.Series(1.35, index=df_bars.index, dtype=float)
    lower_thresh = pd.Series(-1.10, index=df_bars.index, dtype=float)
    detected = ((score >= upper_thresh) | ((cost_band_ratio >= 1.25) & (score >= 1.05))) & has_var

    return pd.DataFrame(
        {
            "score": score.astype(float),
            "upper_thresh": upper_thresh,
            "lower_thresh": lower_thresh,
            "detected": detected.fillna(False).astype(bool),
        },
        index=df_bars.index,
    )
'''

    if "liquidity-drain-tail-contagion" in sid or ("抽水" in blob or "踩踏" in blob):
        return '''import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """流动性结构·存量流动性抽水与高Beta拥挤踩踏尾部预警算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    w_fast = max(3, w // 4)

    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_raw = pd.to_numeric(df_bars["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)
    amt_col = df_bars["amount"] if "amount" in df_bars.columns else (c_raw * v_raw)
    a_raw = pd.to_numeric(amt_col, errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw * v_raw).clip(lower=1.0)

    ret = c_raw.pct_change(fill_method=None).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    r_med = ret.rolling(w, min_periods=2).median().fillna(0.0)
    r_mad = (ret - r_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    ret_clean = ret.clip(r_med - 3.5 * (1.4826 * r_mad + 1e-6), r_med + 3.5 * (1.4826 * r_mad + 1e-6))

    log_a = np.log1p(a_raw)
    la_med = log_a.rolling(w, min_periods=2).median().fillna(log_a)
    la_mad = (log_a - la_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    la_clean = log_a.clip(la_med - 3.5 * (1.4826 * la_mad + 1e-4), la_med + 3.5 * (1.4826 * la_mad + 1e-4))

    # 1) 存量资金抽水斜率与高位放量滞涨背离
    la_fast = la_clean.rolling(w_fast, min_periods=2).mean()
    la_slow = la_clean.rolling(w, min_periods=4).mean()
    liq_drain = (la_slow - la_fast).clip(lower=-1.0, upper=1.8)
    stall_pressure = (-ret_clean.rolling(w_fast, min_periods=2).sum()).clip(lower=-0.04, upper=0.20) * 6.0

    # 2) 下行半方差跃迁 (Downside Semi-Variance Jump)
    down_sq = (ret_clean.clip(upper=0.0)) ** 2
    d_fast = np.sqrt(down_sq.rolling(w_fast, min_periods=2).mean() + eps)
    d_slow = np.sqrt(down_sq.rolling(w * 2, min_periods=4).mean() + eps)
    semivar_jump = (d_fast / (d_slow + eps)).clip(0.2, 4.0)

    hl_frag = (((h_raw - c_raw).clip(lower=0.0)) / ((h_raw - l_raw).clip(lower=c_raw * 1e-4 + eps))).rolling(w_fast, min_periods=2).mean()
    hazard = 0.45 * semivar_jump + 0.30 * (0.5 * liq_drain + 0.5 * stall_pressure) + 0.25 * hl_frag

    h_med = hazard.rolling(w * 2, min_periods=4).median().fillna(hazard)
    h_mad = (hazard - h_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((hazard - h_med) / (1.4826 * h_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0)
    score = score.replace([np.inf, -np.inf], 0.0).fillna(0.0)
    upper_thresh = pd.Series(1.32, index=df_bars.index, dtype=float)
    lower_thresh = pd.Series(-1.15, index=df_bars.index, dtype=float)
    detected = (score >= upper_thresh) & has_var

    return pd.DataFrame(
        {
            "score": score.astype(float),
            "upper_thresh": upper_thresh,
            "lower_thresh": lower_thresh,
            "detected": detected.fillna(False).astype(bool),
        },
        index=df_bars.index,
    )
'''

    if "cusum" in sid or "changepoint" in sid or "变点" in blob:
        return '''import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """Page-CUSUM 方差结构变点与波动率制度跃迁检测算子 (严格因果 <= t)."""
    w = max(5, int(window or 20))
    c = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c)
    l = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c)

    ret = c.pct_change(fill_method=None).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    med_r = ret.rolling(w, min_periods=2).median().fillna(0.0)
    mad_r = (ret - med_r).abs().rolling(w, min_periods=2).median().fillna(0.0)
    scale_r = 1.4826 * mad_r + 1e-6
    ret_clean = ret.clip(med_r - 3.5 * scale_r, med_r + 3.5 * scale_r)

    hl_range = ((h - l).abs() / (c.abs() + 1e-8)).replace([np.inf, -np.inf], 0.0).fillna(0.0).clip(0.0, 0.25)
    inst_vol = 0.65 * ret_clean.abs() + 0.35 * hl_range
    short_w = max(3, w // 3)
    fast_vol = inst_vol.rolling(short_w, min_periods=2).mean().fillna(0.0)
    base_med = inst_vol.shift(1).rolling(w * 2, min_periods=3).median().fillna(fast_vol)
    base_mad = (inst_vol.shift(1) - base_med).abs().rolling(w * 2, min_periods=3).median().fillna(0.0)
    innov_z = ((fast_vol - base_med) / (1.4826 * base_mad + 1e-6)).clip(-4.0, 4.0).fillna(0.0)

    cusum_vals = np.zeros(len(df_bars), dtype=float)
    vals = innov_z.to_numpy(dtype=float)
    for i in range(1, len(vals)):
        cusum_vals[i] = min(6.0, max(0.0, cusum_vals[i - 1] + vals[i] - 0.35))

    has_var = c.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8
    raw = pd.Series(0.55 * cusum_vals + 0.45 * vals, index=df_bars.index)
    score = raw.where(has_var, 0.0).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    upper = pd.Series(1.40, index=df_bars.index, dtype=float)
    lower = pd.Series(-1.00, index=df_bars.index, dtype=float)
    detected = (score >= upper) & (fast_vol > base_med * 1.08) & has_var
    return pd.DataFrame(
        {"score": score, "upper_thresh": upper, "lower_thresh": lower, "detected": detected.fillna(False).astype(bool)},
        index=df_bars.index,
    )
'''

    if "chip-divergence" in sid or "筹码" in blob:
        return '''import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """筹码振幅收敛与滚动量价秩背离非参数检验算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_raw = pd.to_numeric(df_bars["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)

    c_med = c_raw.rolling(w, min_periods=2).median().fillna(c_raw)
    c_mad = (c_raw - c_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    c = c_raw.clip(c_med - 3.5 * (1.4826 * c_mad + eps), c_med + 3.5 * (1.4826 * c_mad + eps))
    lv = np.log1p(v_raw)
    lv_med = lv.rolling(w, min_periods=2).median().fillna(lv)
    lv_mad = (lv - lv_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    lv_clean = lv.clip(lv_med - 3.5 * (1.4826 * lv_mad + 1e-4), lv_med + 3.5 * (1.4826 * lv_mad + 1e-4))

    p_pct = (c - c.rolling(w, min_periods=3).min()) / ((c.rolling(w, min_periods=3).max() - c.rolling(w, min_periods=3).min()) + eps)
    v_pct = (lv_clean - lv_clean.rolling(w, min_periods=3).min()) / (
        (lv_clean.rolling(w, min_periods=3).max() - lv_clean.rolling(w, min_periods=3).min()) + eps
    )
    rank_div = (p_pct - v_pct).abs()
    atr = (h_raw - l_raw).abs().clip(upper=c * 0.25)
    atr_ratio = (atr.rolling(max(3, w // 3), min_periods=2).mean() / (atr.rolling(w, min_periods=3).median() + eps)).clip(0.3, 3.0)

    raw_sig = 0.55 * rank_div + 0.45 * (atr_ratio - 0.85)
    s_med = raw_sig.rolling(w * 2, min_periods=4).median().fillna(raw_sig)
    s_mad = (raw_sig - s_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((raw_sig - s_med) / (1.4826 * s_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0).fillna(0.0)
    upper = pd.Series(1.32, index=df_bars.index, dtype=float)
    lower = pd.Series(-1.05, index=df_bars.index, dtype=float)
    detected = (score >= upper) & has_var
    return pd.DataFrame(
        {"score": score.astype(float), "upper_thresh": upper, "lower_thresh": lower, "detected": detected.fillna(False).astype(bool)},
        index=df_bars.index,
    )
'''

    if "tail-contagion" in sid or "尾部" in blob:
        return '''import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """下行半方差残差与左尾极端风险传染检测算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_raw = pd.to_numeric(df_bars["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)

    ret = c_raw.pct_change(fill_method=None).replace([np.inf, -np.inf], 0.0).fillna(0.0)
    r_med = ret.rolling(w, min_periods=2).median().fillna(0.0)
    r_mad = (ret - r_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    ret_clean = ret.clip(r_med - 3.5 * (1.4826 * r_mad + 1e-6), r_med + 3.5 * (1.4826 * r_mad + 1e-6))

    down_sq = (ret_clean.clip(upper=0.0)) ** 2
    d_fast = np.sqrt(down_sq.rolling(max(3, w // 3), min_periods=2).mean() + eps)
    d_slow = np.sqrt(down_sq.rolling(w * 2, min_periods=4).mean() + eps)
    intrabar_drop = ((c_raw - l_raw).clip(lower=0.0) / (c_raw.abs() + eps)).clip(0.0, 0.20).rolling(max(3, w // 4), min_periods=2).mean()

    lv = np.log1p(v_raw)
    lv_z = ((lv - lv.rolling(w, min_periods=3).median()) / (1.4826 * (lv - lv.rolling(w, min_periods=3).median()).abs().rolling(w, min_periods=3).median() + 1e-3)).clip(-2.0, 2.5).fillna(0.0)
    tail_raw = 0.55 * (d_fast / (d_slow + eps)).clip(0.2, 4.0) + 0.30 * (intrabar_drop * 25.0) + 0.15 * lv_z

    t_med = tail_raw.rolling(w * 2, min_periods=4).median().fillna(tail_raw)
    t_mad = (tail_raw - t_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((tail_raw - t_med) / (1.4826 * t_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0).fillna(0.0)
    upper = pd.Series(1.35, index=df_bars.index, dtype=float)
    lower = pd.Series(-1.10, index=df_bars.index, dtype=float)
    detected = (score >= upper) & has_var
    return pd.DataFrame(
        {"score": score.astype(float), "upper_thresh": upper, "lower_thresh": lower, "detected": detected.fillna(False).astype(bool)},
        index=df_bars.index,
    )
'''

    # Generic custom data analysis detector (with causal FFill + 3.5x MAD anti-spike + has_var guard)
    z_mult = 1.38
    m_sig = re.search(r"([123](?:\.\d+)?)\s*(?:sigma|倍标准差|σ)", blob)
    if m_sig:
        try:
            z_mult = max(1.15, min(2.4, float(m_sig.group(1))))
        except Exception:
            z_mult = 1.38

    return f'''import numpy as np
import pandas as pd


def analyze_market_series(df_bars: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """Agent Chat 验证合成时序体制变点与量价异常诊断算子 (严格因果 <= t)."""
    eps = 1e-8
    w = max(6, int(window or 20))
    c_raw = pd.to_numeric(df_bars["close"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0)
    h_raw = pd.to_numeric(df_bars["high"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    l_raw = pd.to_numeric(df_bars["low"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(c_raw)
    v_raw = pd.to_numeric(df_bars["volume"], errors="coerce").replace([np.inf, -np.inf], np.nan).ffill().fillna(1.0).clip(lower=1.0)

    c_med = c_raw.rolling(w, min_periods=2).median().fillna(c_raw)
    c_mad = (c_raw - c_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    close = c_raw.clip(c_med - 3.5 * (1.4826 * c_mad + eps), c_med + 3.5 * (1.4826 * c_mad + eps))

    ma = close.rolling(w, min_periods=3).mean()
    atr = (h_raw - l_raw).abs().clip(upper=close * 0.25).rolling(w, min_periods=3).mean().clip(lower=close * 1e-4 + eps)
    dev_mag = (close - ma).abs() / atr
    lv = np.log1p(v_raw)
    lv_med = lv.rolling(w, min_periods=2).median().fillna(lv)
    lv_mad = (lv - lv_med).abs().rolling(w, min_periods=2).median().fillna(0.0)
    lv_clean = lv.clip(lv_med - 3.5 * (1.4826 * lv_mad + 1e-4), lv_med + 3.5 * (1.4826 * lv_mad + 1e-4))
    vol_impulse = ((lv_clean - lv_med) / (1.4826 * lv_mad + 1e-3)).clip(-1.5, 2.5)

    composite = 0.65 * dev_mag + 0.35 * np.maximum(0.0, vol_impulse)
    s_med = composite.rolling(w * 2, min_periods=4).median().fillna(composite)
    s_mad = (composite - s_med).abs().rolling(w * 2, min_periods=4).median().fillna(0.0)
    has_var = c_raw.rolling(w, min_periods=2).std(ddof=0).fillna(0.0) > 1e-8

    score = (((composite - s_med) / (1.4826 * s_mad + 1e-5)).clip(-3.5, 4.5)).where(has_var, 0.0).fillna(0.0)
    upper_thresh = pd.Series({z_mult:.2f}, index=df_bars.index, dtype=float)
    lower_thresh = pd.Series(-1.10, index=df_bars.index, dtype=float)
    detected = (score >= upper_thresh) & has_var

    return pd.DataFrame(
        {{
            "score": score.astype(float),
            "upper_thresh": upper_thresh,
            "lower_thresh": lower_thresh,
            "detected": detected.fillna(False).astype(bool),
        }},
        index=df_bars.index,
    )
'''


def _parse_strategy_paradigm_slot(
    skill_id: str,
    title: str = "",
    blob: str = "",
) -> Tuple[Optional[int], str, bool]:
    """Resolve `(strategy_index 1..8 or None, variant 'original'|'newest', has_517520_anchor)`."""
    sid = str(skill_id or "").strip().lower()
    t_low = str(title or "").strip().lower()
    idx: Optional[int] = None

    m_off = re.search(
        r"(?:official[-_]strategy[-_]skill|rooftop[-_]strategy|strategy[-_]skill|official[-_]strategy)[-_]([1-8])(?:\b|[-_])",
        sid,
    )
    if m_off:
        idx = int(m_off.group(1))
    else:
        m_creator = re.search(r"(zhanguo|tudou)[-_]method[-_]([1-4])(?:\b|[-_])", sid)
        if m_creator:
            base_offset = 0 if m_creator.group(1) == "zhanguo" else 4
            idx = base_offset + int(m_creator.group(2))
        else:
            m_title = re.search(r"skill[-_]([1-8])(?:\b|[-_])", t_low)
            if m_title:
                idx = int(m_title.group(1))

    if "original" in sid or ("original" in t_low and "newest" not in sid):
        variant = "original"
    elif (
        "newest" in sid
        or "newest" in t_low
        or bool(re.search(r"[-_]20\d{6}(?:[-_]\d{4,6})?", sid))
        or "每日" in t_low
    ):
        variant = "newest"
    else:
        variant = "original"

    has_517520 = "517520" in sid
    return idx, variant, has_517520


def _build_517520_anchor_block(has_517520: bool, anchor_floor: float = 0.16) -> str:
    # Disabled for canonical parity: collected copies (e.g. `*_517520`) must compile
    # identically to their source paradigm unless explicitly modified by the user.
    _ = (has_517520, anchor_floor)
    return ""


def _parse_classic_strategy_template(skill_id: str, title: str, blob: str = "") -> Optional[str]:
    """Identify one of the 4 classic market strategy templates (`ma`, `reversion`, `breakout`, `factor`)."""
    s = re.sub(r"[^a-z0-9]+", "_", str(skill_id or "").strip().lower()).strip("_")
    t = str(title or "").strip().lower()
    b = str(blob or "").strip().lower()
    if (
        "classic_strategy_ma" in s
        or "ma_trend_20_60" in s
        or ("20/60" in t and "双均线" in t)
        or "method_id: ma_trend_20_60" in b
    ):
        return "ma"
    if (
        "classic_strategy_reversion" in s
        or "mean_reversion_z20" in s
        or ("布林" in t and "均值回归" in t)
        or "method_id: mean_reversion_z20" in b
    ):
        return "reversion"
    if (
        "classic_strategy_breakout" in s
        or "breakout_20" in s
        or ("唐奇安" in t and "突破" in t)
        or "method_id: breakout_20" in b
    ):
        return "breakout"
    if (
        "classic_strategy_factor" in s
        or "factor_mix" in s
        or ("动量低波" in t and "多因子" in t)
        or "method_id: factor_mix" in b
    ):
        return "factor"
    return None


def _compile_classic_strategy_template_code(classic_key: str) -> str:
    """Compile distinct, deterministic, strictly causal `generate_target_weights` for the 4 classic templates."""
    if classic_key == "ma":
        return '''import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """经典量化模板1：20/60 双均线趋势策略 (ma_trend_20_60, ATR波动率反比定仓, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.92))))
    single_cap = float(min(0.45, max(0.15, p.get("single_sector_cap", 0.35))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.10))))

    ma_20 = close_df.rolling(20, min_periods=5).mean()
    ma_60 = close_df.rolling(60, min_periods=12).mean()
    ma_20_prev5 = ma_20.shift(5).fillna(ma_20)

    # ATR-14 百分比真实波幅用于逆波动率风险预算定仓
    prev_c = close_df.shift(1).fillna(close_df)
    tr = np.maximum(
        (high_df - low_df).clip(lower=0.0),
        np.maximum((high_df - prev_c).abs(), (low_df - prev_c).abs()),
    )
    atr_pct = (tr / (close_df + eps)).rolling(14, min_periods=4).mean().clip(lower=0.005).fillna(0.018)

    # 双均线多头排列 + 20日均线斜率向上确认
    bull_align = ((close_df > ma_20) & (ma_20 > ma_60)).astype(float)
    slope_20 = ((ma_20 - ma_20_prev5) / (ma_20_prev5 + eps)).clip(lower=0.0, upper=0.18)
    spread_20_60 = ((ma_20 - ma_60) / (ma_60 + eps)).clip(lower=0.0, upper=0.35)
    trend_score = bull_align * (0.35 + 4.2 * spread_20_60 + 5.5 * slope_20)

    roll_pk = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where((dd_20 >= stop_loss_pct) | (close_df < 0.985 * ma_60), 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    raw_w = ((trend_score ** 1.55) / (atr_pct + 0.004) * stop_gate).clip(lower=0.0).fillna(0.0)
    breadth = bull_align.mean(axis=1).fillna(0.4)
    target_gross = (0.48 + 0.52 * (breadth * 1.5).clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
'''

    if classic_key == "reversion":
        return '''import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """经典量化模板2：20日布林/Z-Score均值回归策略 (mean_reversion_z20, 中期上升通道内5日回撤低吸+布林上轨2sigma过热止盈, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.96, max(0.25, p.get("max_gross_exposure", 0.90))))
    single_cap = float(min(0.42, max(0.15, p.get("single_sector_cap", 0.35))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.10))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ret_5d = close_df.pct_change(5).fillna(0.0)
    ret_60d = close_df.pct_change(60).fillna(close_df.pct_change(20).fillna(0.0))
    ma_20 = close_df.rolling(20, min_periods=5).mean()
    std_20 = close_df.rolling(20, min_periods=5).std().fillna(close_df * 0.02)
    ma_60 = close_df.rolling(60, min_periods=12).mean()
    rvol_20 = ret_1d.rolling(20, min_periods=5).std().clip(lower=0.004).fillna(0.015)

    # 20日布林 Z-Score: 在中期结构前35%强势池内做回踩均值回归，冲破上轨 (>+2.15) 过热止盈退出
    z_20 = ((close_df - ma_20) / (std_20 + eps)).clip(lower=-3.2, upper=3.2)
    struct_snr = ((ret_60d.clip(lower=0.0) + 0.01) / (rvol_20 + 0.004)).clip(0.0, 14.0)
    leader_pool = (struct_snr.rank(axis=1, pct=True) >= 0.68).astype(float)
    bollinger_band_ok = ((z_20 >= -1.60) & (z_20 <= 2.15) & (close_df >= 0.99 * ma_60)).astype(float) * leader_pool

    # 短期5日回踩均值回归溢价: 优选布林中下轨回踩蓄势标的，高Z过热降权
    dip_bonus = (1.25 - 0.28 * z_20.clip(-1.5, 2.0) - 1.8 * ret_5d.clip(-0.06, 0.08)).clip(0.35, 2.10)

    roll_pk = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where(dd_20 >= stop_loss_pct, 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    rev_alpha = bollinger_band_ok * stop_gate * dip_bonus * (struct_snr ** 1.25)
    raw_w = ((rev_alpha ** 1.45) / (rvol_20 + 0.004)).clip(lower=0.0).fillna(0.0)

    breadth = (close_df >= ma_60).mean(axis=1).fillna(0.45)
    target_gross = (0.55 + 0.45 * breadth.clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
'''

    if classic_key == "breakout":
        return '''import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """经典量化模板3：20日唐奇安通道突破策略 (breakout_20, 20日前高放量突破+10日通道下轨跟踪止盈, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.95))))
    single_cap = float(min(0.45, max(0.15, p.get("single_sector_cap", 0.35))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.10))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    rvol_20 = ret_1d.rolling(20, min_periods=5).std().clip(lower=0.004).fillna(0.016)
    ma_60 = close_df.rolling(60, min_periods=10).mean()

    # 唐奇安上轨 (t-1前20日最高价) 与 10日跟踪退出下轨 (t-1前10日最低价)
    donchian_hi20 = high_df.shift(1).rolling(20, min_periods=5).max().fillna(high_df)
    donchian_lo10 = low_df.shift(1).rolling(10, min_periods=4).min().fillna(low_df)

    fresh_break = (close_df >= 0.995 * donchian_hi20).astype(float)
    active_channel = (
        (fresh_break.rolling(8, min_periods=1).max().fillna(0.0) > 0.5)
        & (close_df > donchian_lo10)
        & (close_df >= 0.98 * ma_60)
    ).astype(float)

    vol_5 = vol_df.rolling(5, min_periods=2).mean()
    vol_20 = vol_df.rolling(20, min_periods=5).mean()
    vol_surge = (vol_5 / (vol_20 + eps)).clip(0.65, 2.40)

    ret_20 = close_df.pct_change(20).fillna(0.0).clip(lower=0.0)
    prox_score = (close_df / (donchian_hi20 + eps)).clip(0.85, 1.15) - 0.85

    roll_pk = close_df.rolling(15, min_periods=2).max()
    dd_15 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where((dd_15 >= stop_loss_pct) | (close_df <= donchian_lo10), 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    brk_conv = active_channel * stop_gate * vol_surge * (((ret_20 / (rvol_20 + 0.003)) + 2.0 * prox_score) ** 1.85)
    no_brk = (brk_conv.sum(axis=1) < 1e-8).astype(float)
    tight_leader = ((close_df >= 0.96 * donchian_hi20) & (close_df > donchian_lo10) & (close_df >= ma_60)).astype(float) * 0.20
    raw_w = (brk_conv + tight_leader.mul(no_brk, axis=0)).clip(lower=0.0).fillna(0.0)

    active_frac = active_channel.mean(axis=1).fillna(0.3)
    target_gross = (0.45 + 0.55 * (active_frac * 2.2).clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
'''

    # classic_key == "factor": 动量低波多因子组合策略 (1.0 * Z(Mom_20D) - 0.5 * Z(Vol_20D))
    return '''import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """经典量化模板4：动量低波多因子组合策略 (factor_mix, Score = 1.0*Z(Mom_20D) - 0.5*Z(Vol_20D), 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", 0.93))))
    single_cap = float(min(0.45, max(0.15, p.get("single_sector_cap", 0.35))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.10))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    mom_20 = close_df.pct_change(20).fillna(0.0)
    vol_20 = ret_1d.rolling(20, min_periods=5).std().clip(lower=0.003).fillna(0.015)
    ma_60 = close_df.rolling(60, min_periods=10).mean()

    # 截面标准化 Z-Score: Score_{i,t} = 1.0 * Z(Mom_20D) - 0.5 * Z(Vol_20D)
    mom_z = mom_20.sub(mom_20.mean(axis=1), axis=0).div(mom_20.std(axis=1).replace(0.0, np.nan) + eps, axis=0).fillna(0.0).clip(-3.0, 3.0)
    vol_z = vol_20.sub(vol_20.mean(axis=1), axis=0).div(vol_20.std(axis=1).replace(0.0, np.nan) + eps, axis=0).fillna(0.0).clip(-3.0, 3.0)
    composite = (1.0 * mom_z - 0.5 * vol_z).clip(-3.0, 3.5)

    trend_ok = (close_df >= 0.975 * ma_60).astype(float)
    roll_pk = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where(dd_20 >= stop_loss_pct, 0.08, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    pos_alpha = (composite + 0.15).clip(lower=0.0) * trend_ok * stop_gate
    raw_w = ((pos_alpha ** 1.70) / (vol_20 + 0.004)).clip(lower=0.0).fillna(0.0)

    breadth = (close_df >= ma_60).mean(axis=1).fillna(0.5)
    target_gross = (0.64 + 0.36 * breadth.clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
'''


def _compile_strategy_domain_code(
    skill_id: str,
    title: str,
    skill_markdown: str,
    custom_instruction: str = "",
) -> str:
    sid = str(skill_id or "").strip().lower()
    blob = f"{sid}\n{title}\n{custom_instruction}\n{skill_markdown[:2600]}".lower()
    slot_idx, variant, has_517520 = _parse_strategy_paradigm_slot(skill_id, title, blob)
    is_newest = variant == "newest"
    fast_scale = 0.72 if is_newest else 1.0
    v_label = "newest 敏捷演进参数" if is_newest else "original 稳健基线参数"

    if slot_idx == 1:
        # Strategy 1: 宏观跨资产 · 经验规则自演进与情景记忆调权
        w_f = max(5, int(round(10 * fast_scale)))
        w_m = max(10, int(round(20 * fast_scale)))
        w_s = max(30, int(round(60 * fast_scale)))
        max_exp = 0.94 if is_newest else 0.90
        single_cap = 0.36 if is_newest else 0.33
        pow_hi = 2.15 if is_newest else 1.80
        pow_lo = 1.25 if is_newest else 1.10
        accel_w = 0.24 if is_newest else 0.0
        ext_cap = 0.20 if is_newest else 0.24
        anchor_blk = _build_517520_anchor_block(has_517520, 0.17)
        return f'''import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式1：宏观跨资产 · 多周期风险调整动量 + 量能突破确认 + 120日截面离散度情景记忆调权 ({v_label}, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {{}}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", {max_exp:.2f}))))
    single_cap = float(min(0.45, max(0.15, p.get("single_sector_cap", {single_cap:.2f}))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    rvol_m = ret_1d.rolling({w_m}, min_periods=4).std().clip(lower=0.004).fillna(0.015)
    rvol_s = ret_1d.rolling({w_s}, min_periods=8).std().clip(lower=0.004).fillna(0.015)

    # 1) 多周期夏普式趋势动量评分 ({w_f}d / {w_m}d / {w_s}d)
    s_fast = close_df.pct_change({w_f}).fillna(0.0) / (rvol_m * np.sqrt({w_f}.0) + eps)
    s_mid = close_df.pct_change({w_m}).fillna(0.0) / (rvol_m * np.sqrt({w_m}.0) + eps)
    s_slow = close_df.pct_change({w_s}).fillna(0.0) / (rvol_s * np.sqrt({w_s}.0) + eps)
    accel_term = (s_fast - s_mid).clip(lower=0.0, upper=1.8) * {accel_w:.2f}
    trend_sharpe = (0.34 * s_fast + 0.41 * s_mid + 0.25 * s_slow + accel_term).clip(lower=-2.0, upper=3.5)

    # 2) 量能突破确认与抛物线过热锁利门控
    vol_5 = vol_df.rolling(5, min_periods=2).mean()
    vol_25 = vol_df.rolling(25, min_periods=5).mean()
    vol_confirm = (0.75 + 0.35 * (vol_5 / (vol_25 + eps)).clip(0.4, 2.2)).clip(0.75, 1.50)

    ma_slow = close_df.rolling({w_s}, min_periods=8).mean()
    stretch = (close_df - ma_slow) / (ma_slow + eps)
    parabolic_trim = pd.DataFrame(
        np.where(stretch > {ext_cap:.3f}, 0.48, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    roll_pk = close_df.rolling({w_m}, min_periods=3).max()
    dd_local = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where((dd_local >= stop_loss_pct) & (close_df < 0.985 * ma_slow), 0.10, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    # 3) 120日情景记忆：当截面20日收益离散度高于120日滚动中位数时高幂次集中龙头，低离散震荡期降仓平铺
    ret_20 = close_df.pct_change(20).fillna(0.0)
    cs_disp = ret_20.std(axis=1).fillna(0.0)
    disp_med_120 = cs_disp.rolling(120, min_periods=15).median().fillna(cs_disp)
    high_disp_flag = (cs_disp >= disp_med_120).astype(float)

    cs_med = trend_sharpe.median(axis=1)
    pos_edge = trend_sharpe.sub(cs_med * 0.35, axis=0).clip(lower=0.0) + 0.02 * (close_df >= ma_slow).astype(float)
    hi_conv = (pos_edge ** {pow_hi:.2f}) / (rvol_m + 0.004)
    lo_conv = (pos_edge ** {pow_lo:.2f}) / (rvol_s + 0.005)
    episodic_w = hi_conv.mul(high_disp_flag, axis=0) + lo_conv.mul(1.0 - high_disp_flag, axis=0)
    raw_w = (episodic_w * vol_confirm * parabolic_trim * stop_gate).clip(lower=0.0).fillna(0.0)

    breadth = (close_df >= ma_slow).mean(axis=1).fillna(0.5)
    regime_gross = np.where(high_disp_flag > 0.5, 0.86 + 0.14 * breadth, 0.64 + 0.20 * breadth)
    target_gross = pd.Series(regime_gross, index=close_df.index).clip(0.35, 1.0) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
{anchor_blk}
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
'''

    if slot_idx == 2:
        # Strategy 2: 宏观跨资产 · 多角色协同分析与多空辩论风控
        w_m = max(10, int(round(20 * fast_scale)))
        w_s = max(32, int(round(60 * fast_scale)))
        rsi_w = max(9, int(round(14 * fast_scale)))
        rsi_cap = 73.0 if is_newest else 75.5
        bear_mult = 1.18 if is_newest else 1.10
        conv_pow = 1.75 if is_newest else 1.45
        max_exp = 0.93 if is_newest else 0.90
        single_cap = 0.35 if is_newest else 0.32
        anchor_blk = _build_517520_anchor_block(has_517520, 0.16)
        return f'''import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式2：宏观跨资产 · 看多/看空多角色辩论共识 + 全天候下行半波动风险平价配权 ({v_label}, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {{}}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", {max_exp:.2f}))))
    single_cap = float(min(0.42, max(0.15, p.get("single_sector_cap", {single_cap:.2f}))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_mid = close_df.rolling({w_m}, min_periods=4).mean()
    ma_slow = close_df.rolling({w_s}, min_periods=8).mean()
    ret_mid = close_df.pct_change({w_m}).fillna(0.0)
    ret_slow = close_df.pct_change({w_s}).fillna(ret_mid)

    # 1) Bull Agent: 中期均线多头排列 + 趋势动量确认 + OBV能量潮资金净流入斜率
    ma_align = (
        0.38 * (close_df > ma_mid).astype(float)
        + 0.32 * (ma_mid > ma_slow).astype(float)
        + ((0.60 * ret_mid + 0.40 * ret_slow) * 3.8).clip(lower=-0.25, upper=0.95)
    )
    signed_vol = np.sign(ret_1d) * vol_df
    obv_slope = (
        signed_vol.rolling({w_m}, min_periods=4).sum()
        / (vol_df.rolling({w_m}, min_periods=4).sum() + eps)
    ).clip(lower=-0.5, upper=0.8)
    bull_score = ((ma_align + 0.42 * obv_slope) * (ret_slow > -0.01).astype(float)).clip(lower=0.0, upper=2.2)

    # 2) Bear Agent Veto: {rsi_w}日RSI过热 + 40日前高长上影受阻 + 连续放量下跌一票否决
    gain = ret_1d.clip(lower=0.0).rolling({rsi_w}, min_periods=3).mean()
    loss = (-ret_1d.clip(upper=0.0)).rolling({rsi_w}, min_periods=3).mean()
    rsi = 100.0 - (100.0 / (1.0 + gain / (loss + eps)))
    rsi_overheat = ((rsi - {rsi_cap:.1f}) / 18.0).clip(lower=0.0, upper=1.2)

    prev_c = close_df.shift(1).fillna(close_df)
    bar_rng = (high_df - low_df).clip(lower=close_df * 1e-4 + eps)
    upper_wick = ((high_df - np.maximum(close_df, prev_c)).clip(lower=0.0) / bar_rng).rolling(3, min_periods=1).mean()
    high_40 = high_df.rolling(40, min_periods=6).max()
    wick_reject = np.where((close_df >= 0.965 * high_40) & (upper_wick > 0.50), 0.50, 0.0)

    vol_20 = vol_df.rolling(20, min_periods=4).mean()
    vol_drop = ((ret_1d < -0.009) & (vol_df > 1.25 * vol_20)).astype(float).rolling(4, min_periods=1).sum()
    drop_veto = np.where(vol_drop >= 2.0, 0.75, 0.0)

    bear_veto = rsi_overheat + pd.DataFrame(wick_reject + drop_veto, index=close_df.index, columns=close_df.columns)

    # 3) 多空辩论净确信度 + 全天候30日下行半波动率风险平价 (1 / DownsideVol_30^1.25)
    net_debate = (bull_score - {bear_mult:.2f} * bear_veto).clip(lower=0.0)
    cs_q60 = net_debate.quantile(0.55, axis=1)
    consensus = pd.DataFrame(
        np.where((net_debate >= 0.22) & net_debate.ge(cs_q60, axis=0), net_debate, 0.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    down_sq = (ret_1d.clip(upper=0.0)) ** 2
    down_vol_30 = np.sqrt(down_sq.rolling(30, min_periods=5).mean() + 1e-6).clip(lower=0.0065)
    inv_down_parity = 1.0 / (down_vol_30 ** 1.25 + 1e-4)

    roll_pk = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where(dd_20 >= stop_loss_pct, 0.08, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    raw_w = (inv_down_parity * (consensus ** {conv_pow:.2f}) * stop_gate).clip(lower=0.0).fillna(0.0)
    pass_ratio = (consensus > 0.0).mean(axis=1).fillna(0.3)
    target_gross = (0.58 + 0.42 * (pass_ratio * 1.8).clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
{anchor_blk}
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
'''

    if slot_idx == 3:
        # Strategy 3: 宏观跨资产 · 分层决策树与确定性规则执行
        w_m = max(12, int(round(20 * fast_scale)))
        w_h = max(30, int(round(45 * fast_scale)))
        prox_th = 0.942 if is_newest else 0.925
        stop_keep = 0.963 if is_newest else 0.956
        conv_pow = 2.60 if is_newest else 2.25
        max_exp = 0.97 if is_newest else 0.94
        single_cap = 0.38 if is_newest else 0.35
        accel_bonus = 0.35 if is_newest else 0.0
        anchor_blk = _build_517520_anchor_block(has_517520, 0.16)
        return f'''import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式3：宏观跨资产 · 确定性三级分层决策树 (L1广度闸门 -> L2突破过滤 -> L3凸性龙头集中与硬止损, {v_label}, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {{}}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", {max_exp:.2f}))))
    single_cap = float(min(0.45, max(0.15, p.get("single_sector_cap", {single_cap:.2f}))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.075))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_mid = close_df.rolling({w_m}, min_periods=4).mean()
    ma_60 = close_df.rolling(60, min_periods=10).mean()
    high_ref = high_df.rolling({w_h}, min_periods=6).max()

    # Layer 1: 宏观市场广度体制闸门 -> 决定目标总敞口档位 (0.40 / 0.72 / 0.98)
    breadth = (ma_mid >= ma_60).mean(axis=1).fillna(0.5)
    l1_tier = np.where(breadth >= 0.56, 0.98, np.where(breadth >= 0.34, 0.72, 0.40))
    target_gross = pd.Series(l1_tier * (max_gross / 0.98), index=close_df.index).clip(0.25, max_gross)

    # Layer 2: 确定性突破与ATR扩张硬过滤
    tr_pct = ((high_df - low_df).clip(lower=0.0) / (close_df + eps))
    atr_fast = tr_pct.rolling(5, min_periods=2).mean()
    atr_slow = tr_pct.rolling(25, min_periods=5).mean()
    atr_expand = (atr_fast >= 0.88 * atr_slow).astype(float) * 0.45 + 0.55

    l2_pass = (
        (close_df >= ma_mid)
        & (ma_mid >= 0.995 * ma_60)
        & (close_df >= {prox_th:.3f} * high_ref)
    ).astype(float)

    # 极端熊市兜底：若当日无标的满足硬突破，仅保留相对60日均线最强且未破位的防御种子
    rel_60 = (close_df / (ma_60 + eps)).rank(axis=1, pct=True)
    fallback_seed = ((rel_60 >= 0.80) & (close_df >= 0.975 * ma_60)).astype(float) * 0.25
    no_pass = (l2_pass.sum(axis=1) < 0.5).astype(float)
    effective_gate = l2_pass + fallback_seed.mul(no_pass, axis=0)

    # Layer 3: 凸性龙头幂次集中 (score^{conv_pow:.2f}) + 15日峰值回撤硬剪枝
    ret_mid = close_df.pct_change({w_m}).fillna(0.0)
    ret_fast = close_df.pct_change(5).fillna(0.0)
    rvol = ret_1d.rolling({w_m}, min_periods=4).std().clip(lower=0.004).fillna(0.015)
    breakout_strength = (
        (ret_mid / (rvol + 0.003)).clip(lower=0.0)
        + {accel_bonus:.2f} * (ret_fast / (rvol + 0.003)).clip(lower=0.0)
        + 0.35 * (close_df / (high_ref + eps)).clip(0.0, 1.05)
    ).clip(lower=0.0)

    roll_pk_15 = close_df.rolling(15, min_periods=2).max()
    dd_15 = (roll_pk_15 - close_df) / (roll_pk_15 + eps)
    hard_prune = pd.DataFrame(
        np.where((close_df < {stop_keep:.3f} * roll_pk_15) | (dd_15 >= stop_loss_pct), 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    raw_w = ((breakout_strength ** {conv_pow:.2f}) * effective_gate * atr_expand * hard_prune).clip(lower=0.0).fillna(0.0)

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
{anchor_blk}
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
'''

    if slot_idx == 4:
        # Strategy 4: 宏观跨资产 · 历史错题反事实比对与尾部风控
        w_m = max(14, int(round(20 * fast_scale)))
        stress_ret_th = -0.017 if is_newest else -0.022
        stress_vol_th = 1.23 if is_newest else 1.30
        haven_share = 0.82 if is_newest else 0.74
        max_exp = 0.92 if is_newest else 0.89
        single_cap = 0.35 if is_newest else 0.33
        anchor_blk = _build_517520_anchor_block(has_517520, 0.18)
        return f'''import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式4：宏观跨资产 · 反事实诱多陷阱削减 + 左尾压力体制主动避险资产轮动 ({v_label}, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {{}}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", {max_exp:.2f}))))
    single_cap = float(min(0.42, max(0.15, p.get("single_sector_cap", {single_cap:.2f}))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.075))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_20 = close_df.rolling(20, min_periods=4).mean()
    ma_60 = close_df.rolling(60, min_periods=10).mean()
    high_60 = high_df.rolling(60, min_periods=10).max()
    vol_5 = vol_df.rolling(5, min_periods=2).mean()
    vol_20 = vol_df.rolling(20, min_periods=4).mean()
    rvol_30 = ret_1d.rolling(30, min_periods=6).std().clip(lower=0.0025).fillna(0.015)

    # 1) 历史错题反事实诱多拦截：逼近60日高点3%以内 + 缩量(<0.78*Vol20) + 收盘位于日内振幅下40% -> 0.15x重度削减
    close_loc = (close_df - low_df).clip(lower=0.0) / ((high_df - low_df).clip(lower=close_df * 1e-4 + eps))
    bull_trap = (
        (close_df >= 0.97 * high_60)
        & (vol_5 < 0.78 * vol_20)
        & (close_loc < 0.40)
    )
    trap_haircut = pd.DataFrame(
        np.where(bull_trap, 0.15, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    roll_pk = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where(dd_20 >= stop_loss_pct, 0.08, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    # 2) 平静/多头期稳健动量袖套
    ret_m = close_df.pct_change({w_m}).fillna(0.0)
    calm_mom = ((ret_m / (rvol_30 + 0.004)).clip(lower=0.0) * (close_df >= 0.985 * ma_60).astype(float))
    calm_sleeve = (calm_mom ** 1.65) * trap_haircut * stop_gate
    calm_norm = calm_sleeve.div(calm_sleeve.sum(axis=1).replace(0.0, np.nan), axis=0).fillna(0.0)

    # 3) 左尾压力检测与主动避险袖套 (低波前30%分位 + 近20日抗跌 ret_20 >= -0.012，天然锁定黄金/国债/低波防御龙头)
    ret_20 = close_df.pct_change(20).fillna(0.0)
    vol_pct_rank = rvol_30.rank(axis=1, pct=True)
    haven_eligible = ((vol_pct_rank <= 0.34) & (ret_20 >= -0.015)).astype(float)
    no_haven = (haven_eligible.sum(axis=1) < 0.5).astype(float)
    haven_mask = haven_eligible + ((vol_pct_rank <= 0.40).astype(float)).mul(no_haven, axis=0)
    haven_score = haven_mask * ((1.0 / (rvol_30 + 0.002)) ** 1.35) * (1.0 + ret_20.clip(-0.02, 0.15))
    haven_norm = haven_score.div(haven_score.sum(axis=1).replace(0.0, np.nan), axis=0).fillna(0.0)

    mkt_1d = ret_1d.mean(axis=1)
    mkt_5d = mkt_1d.rolling(5, min_periods=2).sum().fillna(0.0)
    mkt_vf = mkt_1d.rolling(5, min_periods=2).std().fillna(0.01)
    mkt_vs = mkt_1d.rolling(30, min_periods=6).std().fillna(0.01)
    tail_stress = ((mkt_5d < {stress_ret_th:.3f}) | ((mkt_vf / (mkt_vs + eps)) > {stress_vol_th:.2f})).astype(float)
    stress_weight = (0.18 + ({haven_share:.2f} - 0.18) * tail_stress).clip(0.15, 0.90)

    blended = calm_norm.mul(1.0 - stress_weight, axis=0) + haven_norm.mul(stress_weight, axis=0)
    target_gross = pd.Series(np.where(tail_stress > 0.5, 0.78 * max_gross, max_gross), index=close_df.index)

    row_sum = blended.sum(axis=1)
    norm_w = blended.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
{anchor_blk}
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
'''

    if slot_idx == 5:
        # Strategy 5: 财报基本面 · 三表排雷自演进与情景记忆调权 (High-SNR Compounder Growth)
        w_ker = max(24, int(round(40 * fast_scale)))
        w_win = max(36, int(round(60 * fast_scale)))
        spike_th = 2.95 if is_newest else 3.20
        conv_pow = 2.15 if is_newest else 1.90
        accel_k = 0.25 if is_newest else 0.0
        max_exp = 0.95 if is_newest else 0.91
        single_cap = 0.36 if is_newest else 0.33
        anchor_blk = _build_517520_anchor_block(has_517520, 0.15)
        return f'''import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式5：财报基本面 · 高信噪比复利成长 ({w_ker}日考夫曼效率 × {w_win}日正收益胜率一致性 × 机构稳态吸筹惩罚暴量游资, {v_label}, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {{}}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", {max_exp:.2f}))))
    single_cap = float(min(0.44, max(0.15, p.get("single_sector_cap", {single_cap:.2f}))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_60 = close_df.rolling(60, min_periods=10).mean()

    # 1) {w_ker}日有向考夫曼路径效率系数 KER = max(0, Close - Close_W) / sum(|diff_1|, W)
    pos_disp = (close_df - close_df.shift({w_ker})).clip(lower=0.0).fillna(0.0)
    path_len = close_df.diff(1).abs().rolling({w_ker}, min_periods=6).sum()
    ker = (pos_disp / (path_len + eps)).clip(lower=0.0, upper=1.0)

    # 2) {w_win}日日度正收益胜率一致性 (高ROE/现金流白马平稳复利轨迹特征)
    win_consistency = (ret_1d > 0.0).astype(float).rolling({w_win}, min_periods=10).mean().fillna(0.45)

    # 3) 机构稳态吸筹确认：惩罚单日 > {spike_th:.2f}x 均量的题材游资爆炒脉冲
    vol_20 = vol_df.rolling(20, min_periods=4).mean()
    spec_spikes = ((vol_df / (vol_20 + eps)) > {spike_th:.2f}).astype(float).rolling(15, min_periods=2).sum().fillna(0.0)
    steady_accum = np.exp(-0.42 * spec_spikes)

    rvol_30 = ret_1d.rolling(30, min_periods=6).std().clip(lower=0.004).fillna(0.015)
    ret_ker = close_df.pct_change({w_ker}).fillna(0.0).clip(lower=0.0)
    ret_fast = close_df.pct_change(10).fillna(0.0).clip(lower=0.0)
    compounder_quality = (
        (ker + 0.04 * (close_df >= ma_60).astype(float))
        * (win_consistency ** 1.45)
        * steady_accum
        * ((ret_ker + {accel_k:.2f} * ret_fast + 0.015) / (rvol_30 + 0.004))
    )

    roll_pk = close_df.rolling(25, min_periods=3).max()
    dd_25 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where((dd_25 >= stop_loss_pct) & (close_df < 0.98 * ma_60), 0.10, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    cs_med = compounder_quality.median(axis=1)
    alpha_edge = compounder_quality.sub(cs_med * 0.50, axis=0).clip(lower=0.0)
    raw_w = ((alpha_edge ** {conv_pow:.2f}) * stop_gate).clip(lower=0.0).fillna(0.0)

    healthy_frac = (close_df >= 0.99 * ma_60).mean(axis=1).fillna(0.5)
    target_gross = (0.68 + 0.32 * healthy_frac.clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
{anchor_blk}
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
'''

    if slot_idx == 6:
        # Strategy 6: 财报基本面 · 多角色财报审计与多空辩论风控 (Valuation-Overdraft Pruning & Uptrend Pullback Buying)
        overdraft_th = 0.175 if is_newest else 0.145
        z_lo = -0.45 if is_newest else -0.55
        z_hi = 1.30 if is_newest else 1.15
        z_center = 0.22 if is_newest else 0.05
        w_trend = 38 if is_newest else 50
        max_exp = 0.92 if is_newest else 0.88
        single_cap = 0.35 if is_newest else 0.32
        anchor_blk = _build_517520_anchor_block(has_517520, 0.16)
        return f'''import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式6：财报基本面 · 估值透支上限剪枝与长期结构上升趋势缩量回踩低吸 ({v_label}, 透支线={overdraft_th:.3f}, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {{}}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", {max_exp:.2f}))))
    single_cap = float(min(0.42, max(0.15, p.get("single_sector_cap", {single_cap:.2f}))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_20 = close_df.rolling(20, min_periods=4).mean()
    std_20 = close_df.rolling(20, min_periods=4).std().fillna(close_df * 0.02)
    ma_60 = close_df.rolling(60, min_periods=10).mean()
    ma_120 = close_df.rolling(120, min_periods=20).mean()
    ret_long = close_df.pct_change({w_trend}).fillna(close_df.pct_change(20).fillna(0.0))
    rvol_30 = ret_1d.rolling(30, min_periods=5).std().clip(lower=0.0055).fillna(0.015)

    # 1) 长期结构基本面上升趋势健康门控：MA60 >= 0.995 * MA120、均线向上且中期趋势风险收益比为正
    ma_rising = ((ma_20 >= ma_20.shift(5).fillna(ma_20)) & (ma_60 >= ma_60.shift(10).fillna(ma_60)))
    struct_health = ((ma_60 >= 0.995 * ma_120) & (ret_long > 0.02) & ma_rising).astype(float)
    no_struct = (struct_health.sum(axis=1) < 0.5).astype(float)
    health_gate = struct_health + ((close_df >= ma_60).astype(float) * 0.30).mul(no_struct, axis=0)

    # 2) Bear Valuation Auditor: 当 (Close - MA60)/MA60 > {overdraft_th:.3f} 时判定估值透支提前止盈剪枝
    stretch_60 = (close_df - ma_60) / (ma_60 + eps)
    overdraft_veto = pd.DataFrame(
        np.where(stretch_60 > {overdraft_th:.3f}, 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    # 3) Bull Value Buyer: 上升趋势龙头缩量回踩 MA20/MA60 甜蜜区 z_20 in [{z_lo:.2f}, {z_hi:.2f}] (剔除深破均线飞刀)
    z_20 = ((close_df - ma_20) / (std_20 + eps)).clip(lower=-3.0, upper=3.0)
    in_sweet_band = ((z_20 >= {z_lo:.2f}) & (z_20 <= {z_hi:.2f}) & (close_df >= 0.99 * ma_60)).astype(float)
    pullback_bell = np.exp(-((z_20 - ({z_center:.2f})) ** 2) / (2.0 * (0.68 ** 2)))

    vol_5 = vol_df.rolling(5, min_periods=2).mean()
    vol_20 = vol_df.rolling(20, min_periods=4).mean()
    shrink_vol_ok = np.where(vol_5 <= 1.05 * vol_20, 1.32, 0.76)

    close_pos_in_bar = ((close_df - low_df).clip(lower=0.0) / ((high_df - low_df).clip(lower=close_df * 1e-4 + eps)))
    stabilize_confirm = (0.72 + 0.56 * close_pos_in_bar.rolling(2, min_periods=1).mean()).clip(0.72, 1.28)

    trend_quality = ((ret_long.clip(lower=0.0) / (rvol_30 + 0.004)) ** 1.35)
    roll_pk = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk - close_df) / (roll_pk + eps)
    stop_gate = pd.DataFrame(
        np.where((dd_20 >= stop_loss_pct) | (close_df < 0.98 * ma_60), 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    value_score = health_gate * in_sweet_band * pullback_bell * shrink_vol_ok * stabilize_confirm * trend_quality * overdraft_veto * stop_gate
    empty_row = (value_score.sum(axis=1) < 1e-8).astype(float)
    safe_fallback = ((close_df >= ma_60) & (stretch_60 <= {overdraft_th:.3f})).astype(float) * (1.0 / (rvol_30 + 0.004)) * 0.25
    eff_score = value_score + safe_fallback.mul(empty_row, axis=0)

    raw_w = (eff_score ** 1.75).clip(lower=0.0).fillna(0.0)
    opp_density = (value_score > 1e-6).mean(axis=1).fillna(0.3)
    target_gross = (0.55 + 0.45 * (opp_density * 3.0).clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
{anchor_blk}
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
'''

    if slot_idx == 7:
        # Strategy 7: 财报基本面 · 分层财报排雷树与确定性规则执行 (3-Stage Fragility/Crowding Elimination + Sortino Ranking)
        w_sortino = max(30, int(round(45 * fast_scale)))
        frag_cut = 0.42 if is_newest else 0.40
        crowd_cut = 0.73 if is_newest else 0.75
        sortino_pow = 1.65 if is_newest else 1.35
        max_exp = 0.93 if is_newest else 0.90
        single_cap = 0.35 if is_newest else 0.32
        anchor_blk = _build_517520_anchor_block(has_517520, 0.15)
        return f'''import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式7：财报基本面 · 三级排雷淘汰树 (S1剔除后40%最大回撤脆弱标的 -> S2剔除前25%投机振幅拥挤标的 -> S3按{w_sortino}日索提诺比率配权, {v_label}, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {{}}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", {max_exp:.2f}))))
    single_cap = float(min(0.42, max(0.15, p.get("single_sector_cap", {single_cap:.2f}))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    ret_1d = close_df.pct_change(1).fillna(0.0)

    # Stage 1: 资产负债脆弱性红线 — 剔除截面60日最大回撤与下行半标准差最差的后40%标的
    roll_pk_60 = close_df.rolling(60, min_periods=8).max()
    cur_dd_60 = (roll_pk_60 - close_df) / (roll_pk_60 + eps)
    max_dd_60 = cur_dd_60.rolling(60, min_periods=8).max().fillna(cur_dd_60)
    down_sq = (ret_1d.clip(upper=0.0)) ** 2
    down_std = np.sqrt(down_sq.rolling({w_sortino}, min_periods=6).mean() + 1e-6)
    safety_score = -(0.60 * max_dd_60.rank(axis=1, pct=True) + 0.40 * down_std.rank(axis=1, pct=True))
    stage1_survive = (safety_score.rank(axis=1, pct=True) > {frag_cut:.2f}).astype(float)

    # Stage 2: 投机拥挤淘汰门 — 剔除20日振幅扩张与长上影投机度最高的前25%标的
    prev_c = close_df.shift(1).fillna(close_df)
    bar_rng = (high_df - low_df).clip(lower=close_df * 1e-4 + eps)
    amp_20 = (bar_rng / (close_df + eps)).rolling(20, min_periods=4).mean()
    wick_20 = ((high_df - np.maximum(close_df, prev_c)).clip(lower=0.0) / bar_rng).rolling(15, min_periods=3).mean()
    spec_crowd = 0.65 * amp_20.rank(axis=1, pct=True) + 0.35 * wick_20.rank(axis=1, pct=True)
    stage2_survive = (spec_crowd.rank(axis=1, pct=True) <= {crowd_cut:.2f}).astype(float)

    survivors = stage1_survive * stage2_survive
    no_surv = (survivors.sum(axis=1) < 0.5).astype(float)
    eff_survivors = survivors + stage1_survive.mul(no_surv, axis=0)

    # Stage 3: 幸存优质标的按 {w_sortino} 日索提诺比率 (Sortino Ratio) 纪律配权
    mean_ret = ret_1d.rolling({w_sortino}, min_periods=6).mean().fillna(0.0)
    sortino = (mean_ret / (down_std + 0.0025)).clip(lower=-1.0, upper=3.5)
    pos_sortino = (sortino.clip(lower=0.0) + 0.05 * (mean_ret > -0.0005).astype(float))

    roll_pk_20 = close_df.rolling(20, min_periods=3).max()
    dd_20 = (roll_pk_20 - close_df) / (roll_pk_20 + eps)
    stop_gate = pd.DataFrame(
        np.where(dd_20 >= stop_loss_pct, 0.08, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    raw_w = (eff_survivors * (pos_sortino ** {sortino_pow:.2f}) * stop_gate).clip(lower=0.0).fillna(0.0)
    pos_ratio = ((eff_survivors > 0.5) & (sortino > 0.0)).mean(axis=1).fillna(0.4)
    target_gross = (0.62 + 0.38 * (pos_ratio * 2.0).clip(0.0, 1.0)) * max_gross

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
{anchor_blk}
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
'''

    if slot_idx == 8:
        # Strategy 8: 财报基本面 · 财务陷阱反事实拦截与红利防守风控 (Dynamic Dividend-Defense + Growth-Breakout Barbell)
        w_off = max(14, int(round(20 * fast_scale)))
        off_hi = 0.78 if is_newest else 0.72
        off_lo = 0.36 if is_newest else 0.32
        trap_drop = -0.036 if is_newest else -0.040
        max_exp = 0.94 if is_newest else 0.91
        single_cap = 0.35 if is_newest else 0.33
        anchor_blk = _build_517520_anchor_block(has_517520, 0.16)
        return f'''import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """策略范式8：财报基本面 · 红利低波防守袖套 + 反事实排雷高弹性突破袖套动态杠铃策略 ({v_label}, 严格因果 <= t)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {{}}
    max_gross = float(min(0.98, max(0.25, p.get("max_gross_exposure", {max_exp:.2f}))))
    single_cap = float(min(0.42, max(0.15, p.get("single_sector_cap", {single_cap:.2f}))))
    stop_loss_pct = float(min(0.25, max(0.03, p.get("stop_loss_pct", 0.08))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_20 = close_df.rolling(20, min_periods=4).mean()
    ma_60 = close_df.rolling(60, min_periods=10).mean()
    ma_120 = close_df.rolling(120, min_periods=20).mean()
    vol_20 = vol_df.rolling(20, min_periods=4).mean()
    rvol_60 = ret_1d.rolling(60, min_periods=10).std().clip(lower=0.003).fillna(0.015)

    # 1) 反事实财务陷阱一票否决：拦截近10日放量跳空破位 (ret_1d < {trap_drop:.3f} 且 Vol > 1.8*Vol20) 及双均线空头阴跌陷阱
    dist_shock = ((ret_1d < {trap_drop:.3f}) & (vol_df > 1.80 * vol_20)).astype(float).rolling(10, min_periods=1).max().fillna(0.0)
    value_trap = ((close_df < 0.94 * ma_60) & (ma_20 < 0.985 * ma_60)).astype(float)
    trap_clean = pd.DataFrame(
        np.where((dist_shock > 0.5) | (value_trap > 0.5), 0.0, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    roll_pk_25 = close_df.rolling(25, min_periods=3).max()
    dd_25 = (roll_pk_25 - close_df) / (roll_pk_25 + eps)
    stop_gate = pd.DataFrame(
        np.where(dd_25 >= stop_loss_pct, 0.08, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    # 2) 防守红利/低波袖套 (Sleeve A): 低60日波动 + 浅回撤 + 90日稳健正漂移 (聚焦前3防守核心)
    roll_pk_60 = close_df.rolling(60, min_periods=8).max()
    dd_60 = (roll_pk_60 - close_df) / (roll_pk_60 + eps)
    ret_90 = close_df.pct_change(90).fillna(close_df.pct_change(30).fillna(0.0))
    def_drift_ok = ((ma_60 >= 0.99 * ma_120) & (ret_90 > -0.02)).astype(float) * 0.75 + 0.25
    def_raw = trap_clean * def_drift_ok * (1.0 / (rvol_60 + 0.003)) * np.exp(-3.5 * dd_60)
    def_rank = def_raw.rank(axis=1, method="first", ascending=False)
    def_top = def_raw.where(def_rank <= 3, 0.0)
    def_sleeve = def_top.div(def_top.sum(axis=1).replace(0.0, np.nan), axis=0).fillna(0.0)

    # 3) 进攻高弹性突破袖套 (Sleeve B): {w_off}日/40日动量 + 量能放大确认 × 反事实陷阱否决 (聚焦前3进攻核心)
    ret_off_f = close_df.pct_change({w_off}).fillna(0.0)
    ret_off_s = close_df.pct_change(40).fillna(ret_off_f)
    vol_ratio = (vol_df.rolling(5, min_periods=2).mean() / (vol_20 + eps)).clip(0.5, 2.3)
    off_raw = (
        trap_clean
        * stop_gate
        * ((0.60 * ret_off_f + 0.40 * ret_off_s).clip(lower=0.0) ** 1.45)
        * vol_ratio
        * (close_df >= ma_20).astype(float)
    )
    off_rank = off_raw.rank(axis=1, method="first", ascending=False)
    off_top = off_raw.where(off_rank <= 3, 0.0)
    off_sleeve = off_top.div(off_top.sum(axis=1).replace(0.0, np.nan), axis=0).fillna(0.0)

    # 4) 动态杠铃配比：弱广度期 65%红利防守/35%进攻 <-> 强广度期 25%红利防守/75%进攻
    breadth = (close_df >= ma_60).mean(axis=1).fillna(0.5)
    off_mix = ({off_lo:.2f} + ({off_hi:.2f} - {off_lo:.2f}) * ((breadth - 0.35) / 0.30).clip(0.0, 1.0))
    has_off = (off_sleeve.sum(axis=1) > 1e-6).astype(float)
    eff_off_mix = off_mix * has_off

    barbell = def_sleeve.mul(1.0 - eff_off_mix, axis=0) + off_sleeve.mul(eff_off_mix, axis=0)
    target_gross = (0.76 + 0.24 * breadth.clip(0.0, 1.0)) * max_gross

    row_sum = barbell.sum(axis=1)
    norm_w = barbell.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
{anchor_blk}
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
'''

    classic_key = _parse_classic_strategy_template(skill_id, title, blob)
    if classic_key is not None:
        return _compile_classic_strategy_template_code(classic_key)

    # Generic / custom strategy skill compiler
    lookback = _extract_int_hint(f"{custom_instruction} {title}", r"(\d+)\s*[日dD天]", 20, 5, 90)
    is_reversion = any(k in blob for k in ("均值回归", "超跌", "反转", "低吸", "reversion"))
    signal_expr = (
        f"(-(close_df - ma_w) / (ma_w + eps)).clip(-0.20, 0.25)"
        if is_reversion
        else f"((close_df / (ma_w + eps)) - 1.0).clip(-0.20, 0.30)"
    )
    anchor_blk = _build_517520_anchor_block(has_517520, 0.16)
    return f'''import numpy as np
import pandas as pd


def generate_target_weights(
    close_df: pd.DataFrame,
    high_df: pd.DataFrame,
    low_df: pd.DataFrame,
    vol_df: pd.DataFrame,
    params: dict,
) -> pd.DataFrame:
    """Agent Chat 验证合成动态风控目标权重算子 (窗口={lookback}日, 严格因果 <= t, 行和 <= 1.0)."""
    if close_df.shape[1] == 0:
        return pd.DataFrame(0.0, index=close_df.index, columns=close_df.columns, dtype=float)
    eps = 1e-8
    p = params if isinstance(params, dict) else {{}}
    max_gross = float(min(0.98, max(0.20, p.get("max_gross_exposure", 0.90))))
    single_cap = float(min(0.45, max(0.15, p.get("single_sector_cap", 0.36))))
    stop_loss_pct = float(min(0.22, max(0.03, p.get("stop_loss_pct", 0.075))))

    ret_1d = close_df.pct_change(1).fillna(0.0)
    ma_w = close_df.rolling({lookback}, min_periods=4).mean()
    ma_long = close_df.rolling(max(30, {lookback} * 2), min_periods=8).mean()
    vol_w = ret_1d.rolling({lookback}, min_periods=5).std().clip(lower=0.004).fillna(0.015)

    alpha_sig = {signal_expr}
    regime_ok = (close_df >= 0.98 * ma_long).astype(float) * 0.55 + 0.45

    roll_peak = close_df.rolling({lookback}, min_periods=3).max()
    dd = (roll_peak - close_df) / (roll_peak + eps)
    stop_gate = pd.DataFrame(
        np.where(dd >= stop_loss_pct, 0.20, 1.0),
        index=close_df.index,
        columns=close_df.columns,
    )

    inv_vol = (1.0 / (vol_w + 0.005)).fillna(0.0)
    raw_w = (inv_vol * (1.0 + 3.0 * alpha_sig).clip(0.10, 2.50) * regime_ok * stop_gate).clip(lower=0.0).fillna(0.0)
    target_gross = pd.Series(max_gross, index=close_df.index)

    row_sum = raw_w.sum(axis=1)
    norm_w = raw_w.div(row_sum.replace(0.0, np.nan), axis=0).fillna(0.0)
    weights = norm_w.mul(target_gross, axis=0).clip(lower=0.0, upper=single_cap)
{anchor_blk}
    final_sum = weights.sum(axis=1)
    scale_down = np.minimum(1.0, 0.999 / (final_sum + eps))
    return weights.mul(scale_down, axis=0).fillna(0.0).clip(lower=0.0, upper=1.0)
'''


def compile_domain_verified_skill_code(
    skill_kind: str,
    skill_id: str,
    skill_markdown: str,
    title: str = "",
    custom_instruction: str = "",
) -> str:
    norm_kind = normalize_skill_kind(skill_kind)
    if norm_kind == "factor_skill":
        return _compile_factor_domain_code(skill_id, title, skill_markdown, custom_instruction)
    if norm_kind == "data_analysis_skill":
        return _compile_data_analysis_domain_code(skill_id, title, skill_markdown, custom_instruction)
    return _compile_strategy_domain_code(skill_id, title, skill_markdown, custom_instruction)


# ---------------------------------------------------------------------------
# Agent Chat LLM Prompting + Multi-Attempt Self-Repair + Persistence
# ---------------------------------------------------------------------------


def _build_llm_synthesis_messages(
    skill_kind: str,
    skill_id: str,
    skill_markdown: str,
    title: str = "",
    custom_instruction: str = "",
) -> List[Dict[str, str]]:
    norm_kind = normalize_skill_kind(skill_kind)
    contract = SKILL_CONTRACTS[norm_kind]
    sig = contract["signature"]

    if norm_kind == "strategy_skill":
        spec_rules = (
            "1. Implement EXACT signature:\n"
            f"   `{sig}`\n"
            "2. Inputs: `close_df, high_df, low_df, vol_df` are float DataFrames (index=date, columns=symbols); `params` is a dict.\n"
            "3. Return a `pd.DataFrame` (`index=close_df.index`, `columns=close_df.columns`) of non-negative daily target weights (`>= 0.0`), "
            "no NaN/Inf (use `.fillna(0.0)`), where every row sum is `<= 1.0` (cash is `1 - row_sum`).\n"
            "4. Strictly causal (`<= t`): use ONLY `.rolling(..., min_periods=...)`, `.pct_change()`, `.diff()`, `.shift(k>=1)`. "
            "NEVER use `.shift(-k)`, `.bfill()`, or `center=True`."
        )
    elif norm_kind == "factor_skill":
        spec_rules = (
            "1. Implement EXACT signature:\n"
            f"   `{sig}`\n"
            "2. Inputs: `close_df, high_df, low_df, vol_df, amt_df` are float DataFrames (index=date, columns=symbols).\n"
            "3. Return a cross-sectional factor score `pd.DataFrame` (`index=close_df.index`, `columns=close_df.columns`) with finite variance and no +/-Inf.\n"
            "4. Cross-sectionally standardize on each row (`mat.sub(mat.mean(axis=1), axis=0).div(mat.std(axis=1) + 1e-8, axis=0)`).\n"
            "5. Strictly causal (`<= t`): NEVER use `.shift(-k)`, `.bfill()`, or full-sample `.mean(axis=0)` across time."
        )
    else:
        spec_rules = (
            "1. Implement EXACT signature:\n"
            f"   `{sig}`\n"
            "2. Input `df_bars` has float columns `['open', 'high', 'low', 'close', 'volume', 'amount']`; `window` is an int (default 20).\n"
            "3. Return a `pd.DataFrame` (`index=df_bars.index`) with EXACT columns `['score', 'upper_thresh', 'lower_thresh', 'detected']` "
            "(`score/upper_thresh/lower_thresh` float without Inf, `detected` bool).\n"
            "4. Strictly causal (`<= t`): NEVER use `.shift(-k)`, `.bfill()`, or full-series `df_bars['close'].mean()`."
        )

    system_prompt = (
        "You are a quantitative Python compiler for a strict causal backtest sandbox. "
        "Output ONLY a single ```python ... ``` code block implementing the requested function. "
        "Allowed imports ONLY: `import math`, `import numpy as np`, `import pandas as pd`. "
        "Do NOT import os, sys, pathlib, typing-extensions, scipy, or statsmodels. "
        "Guard all divisions with `+ 1e-8`."
    )
    user_prompt = (
        f"Skill Kind: {norm_kind}\n"
        f"Skill ID: {skill_id}\n"
        f"Title: {title or skill_id}\n"
        f"Custom Instruction: {custom_instruction or '(follow SKILL.md rules faithfully)'}\n\n"
        f"Contract Requirements:\n{spec_rules}\n\n"
        f"SKILL.md Specification:\n{str(skill_markdown or '')[:3200]}\n"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def _invoke_llm_with_timeout(
    messages: List[Dict[str, str]],
    model_id: Optional[str] = None,
    timeout_sec: float = 35.0,
) -> Dict[str, Any]:
    clean_mid = str(model_id or "").strip()
    pass_model_ids: Optional[List[str]] = None
    try:
        cat = data_backend_client.model_catalog() or {}
        known_ids = {str(m.get("id", "")) for m in (cat.get("models") or []) if isinstance(m, dict)}
        if clean_mid and clean_mid not in {"task-route", "workflow-config", "auto", "default"}:
            if not known_ids or clean_mid in known_ids:
                pass_model_ids = [clean_mid]
        else:
            fast_candidates = [mid for mid in ("creator-analysis-deepseek", "default-deepseek-flash") if mid in known_ids]
            if fast_candidates:
                pass_model_ids = fast_candidates
    except Exception:
        pass_model_ids = None

    is_deepseek_route = not pass_model_ids or any("deepseek" in m.lower() for m in pass_model_ids)

    def _call() -> Dict[str, Any]:
        kwargs: Dict[str, Any] = {
            "model_ids": pass_model_ids,
            "reasoning_effort": "max",
        }
        if is_deepseek_route:
            kwargs["thinking"] = {"type": "enabled"}
        return data_backend_client.invoke("chat", messages, **kwargs)

    pool = ThreadPoolExecutor(max_workers=1)
    fut = pool.submit(_call)
    try:
        return fut.result(timeout=timeout_sec)
    except FuturesTimeoutError as exc:
        pool.shutdown(wait=False, cancel_futures=True)
        raise TimeoutError(f"Agent Chat LLM synthesis timed out after {timeout_sec:.0f}s") from exc
    except Exception:
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    finally:
        pool.shutdown(wait=False)


def synthesize_and_verify_skill_code(
    skill_kind: str,
    skill_id: str,
    skill_markdown: str,
    title: str = "",
    custom_instruction: str = "",
    model_id: Optional[str] = None,
    skill_dir: Optional[Union[str, Path]] = None,
    force_llm: bool = False,
) -> Dict[str, Any]:
    """Synthesize, self-repair, AST-check, SQLite smoke-test, and causally verify Python skill code."""
    t_start = time.perf_counter()
    norm_kind = normalize_skill_kind(skill_kind)
    contract = SKILL_CONTRACTS[norm_kind]
    fn_name = contract["function_name"]
    filename = contract["filename"]

    trace: List[Dict[str, Any]] = []
    step_no = 0

    def _add_step(stage: str, detail: str, elapsed_ms: float) -> None:
        nonlocal step_no
        step_no += 1
        trace.append(
            {
                "step": step_no,
                "stage": stage,
                "detail": detail,
                "duration_ms": round(float(elapsed_ms), 2),
            }
        )

    t0 = time.perf_counter()
    md_len = len(str(skill_markdown or ""))
    _add_step(
        "parse_skill_contract",
        f"解析 `{skill_id}` ({norm_kind}) 契约签名 `{fn_name}` 与 SKILL.md ({md_len} chars)",
        (time.perf_counter() - t0) * 1000.0,
    )

    verified_code: Optional[str] = None
    verify_report: Optional[Dict[str, Any]] = None
    generator_label = "domain_verified_compiler"
    llm_model_used = ""
    attempts = 0

    remote_ok = False
    if force_llm:
        try:
            remote_ok = bool(data_backend_client.remote_models())
        except Exception:
            remote_ok = False

    if force_llm and remote_ok:
        messages = _build_llm_synthesis_messages(
            norm_kind,
            skill_id=skill_id,
            skill_markdown=skill_markdown,
            title=title,
            custom_instruction=custom_instruction,
        )
        for attempt_idx in (1, 2):
            attempts = attempt_idx
            t_llm = time.perf_counter()
            try:
                resp = _invoke_llm_with_timeout(messages, model_id=model_id, timeout_sec=35.0)
                raw_text = str((resp or {}).get("content") or (resp or {}).get("output") or (resp or {}).get("text") or "")
                llm_model_used = str((resp or {}).get("model_id") or (resp or {}).get("model") or model_id or "remote-llm")
                candidate_code = extract_python_code_block(raw_text)
                _add_step(
                    f"agent_chat_llm_attempt_{attempt_idx}",
                    f"调用 Agent Chat 模型 `{llm_model_used}` 生成 `{filename}` 候选代码 ({len(candidate_code)} chars)",
                    (time.perf_counter() - t_llm) * 1000.0,
                )
            except Exception as exc:
                _add_step(
                    f"agent_chat_llm_attempt_{attempt_idx}",
                    f"远程模型调用异常，切入确定性领域验证编译器兜底: {str(exc)[:140]}",
                    (time.perf_counter() - t_llm) * 1000.0,
                )
                break

            t_val = time.perf_counter()
            v_res = verify_skill_code_runtime(candidate_code, norm_kind)
            if v_res.get("ok"):
                verified_code = candidate_code
                verify_report = v_res
                generator_label = (
                    f"agent_chat_llm:{llm_model_used}"
                    if attempt_idx == 1
                    else f"agent_chat_llm_self_repaired:{llm_model_used}"
                )
                _add_step(
                    f"sandbox_causal_verify_attempt_{attempt_idx}",
                    f"AST 安全门控 + SQLite 真值冒烟 + 零前视因果检验通过 (max_prefix_diff={v_res.get('max_prefix_diff', 0.0):.2e})",
                    (time.perf_counter() - t_val) * 1000.0,
                )
                break

            err_msg = str(v_res.get("error") or "Unknown validation error")
            _add_step(
                f"sandbox_verify_reject_attempt_{attempt_idx}",
                f"候选代码未通过门控 ({err_msg[:150]})" + (" -> 触发自修复重试" if attempt_idx == 1 else " -> 启用确定性领域编译器"),
                (time.perf_counter() - t_val) * 1000.0,
            )
            if attempt_idx == 1:
                messages = list(messages) + [
                    {"role": "assistant", "content": f"```python\n{candidate_code}\n```"},
                    {
                        "role": "user",
                        "content": (
                            f"Your code failed automated AST/SQLite/causality verification with error:\n"
                            f"{err_msg}\n\n"
                            f"Fix the bug strictly following `{contract['signature']}` with zero future lookahead, "
                            f"no forbidden imports/attributes, and return ONLY the corrected ```python ... ``` block."
                        ),
                    },
                ]
    elif force_llm and not remote_ok:
        _add_step(
            "agent_chat_route_probe",
            "当前未配置在线远程模型路由，自动启用本地领域感知确定性验证编译器 (Domain-Aware Verified Compiler)",
            0.2,
        )

    if verified_code is None or verify_report is None:
        attempts += 1
        t_comp = time.perf_counter()
        compiled_code = compile_domain_verified_skill_code(
            norm_kind,
            skill_id=skill_id,
            skill_markdown=skill_markdown,
            title=title,
            custom_instruction=custom_instruction,
        )
        v_res = verify_skill_code_runtime(compiled_code, norm_kind)
        if not v_res.get("ok"):
            raise RuntimeError(f"Domain-aware compiler unexpectedly failed verification for {skill_id}: {v_res}")
        verified_code = compiled_code
        verify_report = v_res
        generator_label = "domain_verified_compiler"
        _add_step(
            "domain_compiler_and_causal_gate",
            f"领域规则编译 `{filename}` 并通过 AST 沙箱 + SQLite 冒烟 ({v_res.get('smoke_source')}) + 因果前缀一致性核验 (diff={v_res.get('max_prefix_diff', 0.0):.2e})",
            (time.perf_counter() - t_comp) * 1000.0,
        )

    verified_at = _utc_now_iso()
    total_ms = round((time.perf_counter() - t_start) * 1000.0, 2)

    code_path_str = ""
    if skill_dir is not None:
        sdir = Path(skill_dir)
        sdir.mkdir(parents=True, exist_ok=True)
        code_file = sdir / filename
        code_file.write_text(verified_code.rstrip() + "\n", encoding="utf-8")
        try:
            code_path_str = code_file.resolve().relative_to(ROOT.resolve()).as_posix()
        except Exception:
            code_path_str = code_file.as_posix()
        _add_step(
            "persist_verified_artifact",
            f"落盘已验证可执行代码 `{code_path_str}` 与 `code_verification.json`",
            0.8,
        )

    verification_payload: Dict[str, Any] = {
        "passed": True,
        "ast_safe": True,
        "smoke_run_passed": True,
        "lookahead_free": True,
        "skill_kind": norm_kind,
        "skill_id": str(skill_id),
        "filename": filename,
        "function_name": fn_name,
        "signature": contract["signature"],
        "generator": generator_label,
        "model_id": llm_model_used or (str(model_id) if model_id else "domain-compiler"),
        "attempts": attempts,
        "smoke_source": verify_report.get("smoke_source", "sqlite"),
        "smoke_shape": verify_report.get("smoke_shape", [120, 8]),
        "max_prefix_diff": verify_report.get("max_prefix_diff", 0.0),
        "custom_instruction": str(custom_instruction or ""),
        "verified_at": verified_at,
        "total_duration_ms": total_ms,
        "invocation_trace": trace,
    }

    if skill_dir is not None:
        ver_file = Path(skill_dir) / "code_verification.json"
        ver_file.write_text(json.dumps(verification_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "ok": True,
        "skill_id": str(skill_id),
        "skill_kind": norm_kind,
        "generated_code": verified_code.rstrip() + "\n",
        "generated_code_path": code_path_str,
        "code_verification": verification_payload,
        "invocation_trace": trace,
    }


def load_skill_code_bundle(
    skill_dir: Optional[Union[str, Path]],
    skill_kind: str,
    skill_id: str,
    skill_markdown: str = "",
    title: str = "",
    auto_materialize: bool = True,
) -> Dict[str, Any]:
    """Load `<skill_dir>/generated_*.py` + `code_verification.json`, or synthesize deterministically if missing."""
    norm_kind = normalize_skill_kind(skill_kind)
    contract = SKILL_CONTRACTS[norm_kind]
    filename = contract["filename"]

    if skill_dir is not None:
        sdir = Path(skill_dir)
        code_file = sdir / filename
        ver_file = sdir / "code_verification.json"
        if code_file.is_file():
            try:
                code_text = code_file.read_text(encoding="utf-8")
                user_mod = False
                origin_file = sdir / ".skill_origin.json"
                if origin_file.is_file():
                    try:
                        user_mod = bool(json.loads(origin_file.read_text(encoding="utf-8")).get("user_modified"))
                    except Exception:
                        user_mod = False
                needs_canonical_refresh = False
                if norm_kind == "strategy_skill" and not user_mod:
                    if "# 517520 黄金股ETF趋势感知核心底仓锚定" in code_text:
                        needs_canonical_refresh = True
                    elif (
                        "Agent Chat 验证合成动态风控目标权重算子" in code_text
                        and _parse_classic_strategy_template(skill_id, title, "") is not None
                    ):
                        needs_canonical_refresh = True
                ast_ok = {"ok": False} if needs_canonical_refresh else validate_skill_code_ast(code_text, norm_kind)
                if ast_ok.get("ok"):
                    try:
                        rel_path = code_file.resolve().relative_to(ROOT.resolve()).as_posix()
                    except Exception:
                        rel_path = code_file.as_posix()
                    ver_meta: Dict[str, Any] = {}
                    if ver_file.is_file():
                        try:
                            ver_meta = json.loads(ver_file.read_text(encoding="utf-8"))
                        except Exception:
                            ver_meta = {}
                    if not ver_meta.get("passed"):
                        v_chk = verify_skill_code_runtime(code_text, norm_kind)
                        if not v_chk.get("ok"):
                            raise ValueError(str(v_chk.get("error") or "On-disk skill code failed verification"))
                        ver_meta = {
                            "passed": True,
                            "ast_safe": bool(v_chk.get("ast_safe", True)),
                            "smoke_run_passed": bool(v_chk.get("smoke_run_passed", True)),
                            "lookahead_free": bool(v_chk.get("lookahead_free", True)),
                            "smoke_source": v_chk.get("smoke_source", "on_disk_verified"),
                            "max_prefix_diff": float(v_chk.get("max_prefix_diff", 0.0)),
                            "skill_kind": norm_kind,
                            "skill_id": str(skill_id),
                            "filename": filename,
                            "function_name": contract["function_name"],
                            "signature": contract["signature"],
                            "generator": ver_meta.get("generator", "on_disk_verified"),
                            "attempts": int(ver_meta.get("attempts", 1)),
                            "verified_at": _utc_now_iso(),
                            "invocation_trace": ver_meta.get("invocation_trace") or [],
                        }
                    return {
                        "ok": True,
                        "skill_id": str(skill_id),
                        "skill_kind": norm_kind,
                        "generated_code": code_text,
                        "generated_code_path": rel_path,
                        "code_verification": ver_meta,
                        "invocation_trace": ver_meta.get("invocation_trace") or [],
                    }
            except Exception:
                pass

        if not skill_markdown and (sdir / "SKILL.md").is_file():
            try:
                skill_markdown = (sdir / "SKILL.md").read_text(encoding="utf-8")
            except Exception:
                skill_markdown = ""

    return synthesize_and_verify_skill_code(
        skill_kind=norm_kind,
        skill_id=skill_id,
        skill_markdown=skill_markdown,
        title=title,
        skill_dir=skill_dir if (skill_dir is not None and auto_materialize) else None,
        force_llm=False,
    )


def _compile_sandboxed_callable(code: str, skill_kind: str):
    import __future__ as _future
    import math as _math
    import numpy as _np
    import pandas as _pd
    import typing as _typing

    norm_kind = normalize_skill_kind(skill_kind)
    ast_res = validate_skill_code_ast(code, norm_kind)
    if not ast_res.get("ok"):
        raise ValueError(f"Unsafe or invalid {norm_kind} code: {ast_res.get('error')}")

    safe_math = _SafeMathProxy(_math)
    safe_np = _SafeNumpyProxy(_np)
    safe_pd = _SafePandasProxy(_pd)
    safe_typing = _SafeTypingProxy(_typing)
    allowed_modules = {
        "math": safe_math,
        "numpy": safe_np,
        "pandas": safe_pd,
        "typing": safe_typing,
        "__future__": _future,
    }

    def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
        mod_name = str(name or "")
        if level != 0 or mod_name not in allowed_modules:
            raise ImportError(f"Import of '{name}' is blocked in causal sandbox")
        return allowed_modules[mod_name]

    def _safe_slice(*slice_args: Any) -> slice:
        if len(slice_args) >= 3:
            step = slice_args[2]
            if isinstance(step, (int, float)) and not isinstance(step, bool) and step < 0:
                raise ValueError("Negative-step `slice(..., -k)` is forbidden in causal sandbox.")
        return slice(*slice_args)

    safe_builtins = {
        "__import__": _safe_import,
        "abs": abs,
        "all": all,
        "any": any,
        "bool": bool,
        "dict": dict,
        "enumerate": enumerate,
        "filter": filter,
        "float": float,
        "int": int,
        "isinstance": isinstance,
        "len": len,
        "list": list,
        "map": map,
        "max": max,
        "min": min,
        "pow": pow,
        "range": range,
        "reversed": reversed,
        "round": round,
        "set": set,
        "slice": _safe_slice,
        "sorted": sorted,
        "str": str,
        "sum": sum,
        "tuple": tuple,
        "zip": zip,
        "True": True,
        "False": False,
        "None": None,
        "Exception": Exception,
        "ValueError": ValueError,
        "TypeError": TypeError,
        "ZeroDivisionError": ZeroDivisionError,
    }
    ns: Dict[str, Any] = {
        "__builtins__": safe_builtins,
        "__name__": "__skill_sandbox__",
        "math": safe_math,
        "np": safe_np,
        "pd": safe_pd,
    }
    exec(compile(code, f"<verified_{norm_kind}>", "exec"), ns, ns)
    fn_name = SKILL_CONTRACTS[norm_kind]["function_name"]
    fn = ns.get(fn_name)
    if not callable(fn):
        raise ValueError(f"Compiled {norm_kind} module did not define callable `{fn_name}`")
    return fn


def load_and_execute_verified_code(
    skill_kind: str,
    *args: Any,
    skill_dir: Optional[Union[str, Path]] = None,
    skill_id: str = "inline-skill",
    code_override: Optional[str] = None,
    skill_markdown: str = "",
    title: str = "",
) -> Tuple[Any, Dict[str, Any]]:
    """Load `<skill_dir>/generated_*.py` (or `code_override`), verify AST + causal prefix invariance, and execute."""
    norm_kind = normalize_skill_kind(skill_kind)
    contract = SKILL_CONTRACTS[norm_kind]
    filename = contract["filename"]

    if code_override and str(code_override).strip():
        ver_chk = verify_skill_code_runtime(str(code_override), norm_kind)
        if not ver_chk.get("ok"):
            raise ValueError(str(ver_chk.get("error") or f"Unsafe or non-causal {norm_kind} code"))
        bundle = {
            "ok": True,
            "skill_id": str(skill_id),
            "skill_kind": norm_kind,
            "generated_code": str(code_override),
            "generated_code_path": f"inline/{skill_id}/{filename}",
            "code_verification": {
                "passed": True,
                "ast_safe": bool(ver_chk.get("ast_safe", True)),
                "smoke_run_passed": bool(ver_chk.get("smoke_run_passed", True)),
                "lookahead_free": bool(ver_chk.get("lookahead_free", True)),
                "smoke_source": ver_chk.get("smoke_source", "local_sandbox_prefix_invariance"),
                "max_prefix_diff": float(ver_chk.get("max_prefix_diff", 0.0)),
                "skill_kind": norm_kind,
                "skill_id": str(skill_id),
                "filename": filename,
                "function_name": contract["function_name"],
                "generator": "inline_override",
                "attempts": 1,
                "verified_at": _utc_now_iso(),
                "invocation_trace": [],
            },
        }
        fn = _compile_sandboxed_callable(bundle["generated_code"], norm_kind)
        return fn(*args), bundle

    bundle = load_skill_code_bundle(
        skill_dir=skill_dir,
        skill_kind=norm_kind,
        skill_id=skill_id,
        skill_markdown=skill_markdown,
        title=title,
        auto_materialize=True,
    )
    fn = _compile_sandboxed_callable(bundle["generated_code"], norm_kind)
    return fn(*args), bundle
