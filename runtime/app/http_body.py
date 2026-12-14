"""RFC 9112 HTTP/1.1 request body reader supporting both ``Transfer-Encoding: chunked``
and ``Content-Length`` framing for ``BaseHTTPRequestHandler``.
"""

from __future__ import annotations

import json
from typing import Any


def _get_header(headers: Any, name: str) -> str | None:
    if headers is None:
        return None
    val = headers.get(name)
    if val is not None:
        return str(val)
    if isinstance(headers, dict):
        target = name.lower()
        for k, v in headers.items():
            if str(k).lower() == target and v is not None:
                return str(v)
    return None


def _is_chunked_transfer(headers: Any) -> bool:
    te = (_get_header(headers, "Transfer-Encoding") or "").strip().lower()
    if not te:
        return False
    return any(part.strip() == "chunked" for part in te.split(",")) or ("chunked" in te)


def read_http_body(headers: Any, rfile: Any, *, max_len: int = 5_000_000) -> bytes:
    """Read an HTTP request body from ``rfile`` honoring ``Transfer-Encoding: chunked``
    (RFC 9112 Section 7.1) or ``Content-Length``, enforcing ``max_len`` bytes.
    """
    if max_len < 0:
        raise ValueError("invalid body size")

    if _is_chunked_transfer(headers):
        chunks: list[bytes] = []
        total = 0
        while True:
            line = rfile.readline(65536)
            if not line:
                break
            if len(line) == 65536 and not line.endswith(b"\n"):
                raise ValueError("invalid chunked encoding")
            stripped = line.rstrip(b"\r\n")
            size_hex = stripped.split(b";", 1)[0].strip()
            if not size_hex:
                raise ValueError("invalid chunked encoding")
            try:
                chunk_size = int(size_hex, 16)
            except ValueError:
                raise ValueError("invalid chunked encoding") from None
            if chunk_size < 0:
                raise ValueError("invalid chunked encoding")
            if total + chunk_size > max_len:
                raise ValueError("invalid body size")
            if chunk_size == 0:
                # Consume optional trailer headers until blank line or EOF.
                while True:
                    tr = rfile.readline(65536)
                    if not tr or tr in (b"\r\n", b"\n"):
                        break
                break

            remaining = chunk_size
            part_list: list[bytes] = []
            while remaining > 0:
                buf = rfile.read(remaining)
                if not buf:
                    raise ValueError("invalid chunked encoding")
                part_list.append(buf)
                remaining -= len(buf)
            chunk_bytes = part_list[0] if len(part_list) == 1 else b"".join(part_list)
            chunks.append(chunk_bytes)
            total += len(chunk_bytes)

            # Consume trailing CRLF after chunk-data.
            crlf = rfile.readline(16)
            if crlf and crlf.strip(b"\r\n"):
                raise ValueError("invalid chunked encoding")

        return b"".join(chunks)

    raw_cl = _get_header(headers, "Content-Length")
    length = int(str(raw_cl if raw_cl is not None else "").strip() or "0")
    if length < 0 or length > max_len:
        raise ValueError("invalid body size")
    if length == 0:
        return b""

    remaining = length
    parts: list[bytes] = []
    while remaining > 0:
        buf = rfile.read(remaining)
        if not buf:
            break
        parts.append(buf)
        remaining -= len(buf)
    return parts[0] if len(parts) == 1 else b"".join(parts)


def read_http_json_dict(
    headers: Any,
    rfile: Any,
    *,
    max_len: int = 5_000_000,
    empty_as_dict: bool = True,
) -> dict[str, Any]:
    """Read and parse a JSON object body from ``rfile`` (chunked or Content-Length)."""
    raw = read_http_body(headers, rfile, max_len=max_len)
    if not raw or not raw.strip():
        if empty_as_dict:
            return {}
        raise ValueError("empty JSON body")
    obj = json.loads(raw.decode("utf-8"))
    if not isinstance(obj, dict):
        raise ValueError("request body must be a JSON object")
    return obj
