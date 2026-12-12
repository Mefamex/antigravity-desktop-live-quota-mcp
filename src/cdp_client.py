"""
Zero-Dependency Chrome DevTools Protocol (CDP) Client (src/cdp_client.py)

Why the Standard Library (`socket`) Is Used:
Performs the RFC-6455 WebSocket handshake and frame transmission using only
Python's built-in modules (`socket`, `base64`, `struct`, `urllib.parse`), with
no external `websockets` package or virtual environment (venv) dependency.
This ensures packages never break even across Python version upgrades.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import time
from typing import Any
from urllib.parse import urlparse

import config

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_MAX_WS_PAYLOAD_BYTES = 16 * 1024 * 1024  # 16 MiB safety cap per frame/message
_MAX_HTTP_HEADER_BYTES = 64 * 1024        # 64 KiB safety cap for HTTP 101 response
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _compute_ws_accept(ws_key: str) -> str:
    """Computes the RFC-6455 Sec-WebSocket-Accept header value."""
    digest = hashlib.sha1((ws_key + _WS_GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


def _send_ws_frame(sock: socket.socket, opcode: int, payload: bytes = b"") -> None:
    """Sends an RFC-6455 client-masked WebSocket frame (FIN=1)."""
    length = len(payload)
    mask_key = os.urandom(4)

    header = bytearray()
    header.append(0x80 | (opcode & 0x0F))

    if length <= 125:
        header.append(0x80 | length)
    elif length <= 65535:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))

    header.extend(mask_key)
    masked_payload = bytearray(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    sock.sendall(header + masked_payload)


def _send_ws_text_frame(sock: socket.socket, text: str) -> None:
    """Sends an RFC-6455 client-masked text frame."""
    _send_ws_frame(sock, 0x01, text.encode("utf-8"))


def _send_ws_control_frame(sock: socket.socket, opcode: int, payload: bytes = b"") -> None:
    """Sends an RFC-6455 client-masked control frame (e.g., Pong)."""
    _send_ws_frame(sock, opcode, payload)


def _recv_exact(sock: socket.socket, n: int, buffer: bytearray | None = None) -> bytes:
    """Reads exactly `n` bytes, draining any buffered bytes left over from handshake first."""
    buf = bytearray()
    if buffer:
        take = min(n, len(buffer))
        buf.extend(buffer[:take])
        del buffer[:take]
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("WebSocket connection closed prematurely.")
        buf.extend(chunk)
    return bytes(buf)


def _apply_deadline(sock: socket.socket, deadline: float | None) -> None:
    """Updates socket timeout from a monotonic deadline; raises TimeoutError once expired."""
    if deadline is None:
        return
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Timed out waiting for CDP WebSocket response.")
    sock.settimeout(remaining)


def _recv_ws_text_frame(
    sock: socket.socket,
    buffer: bytearray | None = None,
    deadline: float | None = None,
) -> str:
    """Reads a (possibly fragmented) text frame from the server and replies to Pings with Pong."""
    fragments = bytearray()
    in_text_message = False

    while True:
        _apply_deadline(sock, deadline)
        first_two = _recv_exact(sock, 2, buffer)
        fin = bool(first_two[0] & 0x80)
        opcode = first_two[0] & 0x0F
        is_masked = bool(first_two[1] & 0x80)
        length = first_two[1] & 0x7F

        if length == 126:
            length = struct.unpack("!H", _recv_exact(sock, 2, buffer))[0]
        elif length == 127:
            length = struct.unpack("!Q", _recv_exact(sock, 8, buffer))[0]

        if length > _MAX_WS_PAYLOAD_BYTES:
            raise ConnectionError(f"WebSocket frame exceeds safety limit ({length} bytes).")

        mask_key = _recv_exact(sock, 4, buffer) if is_masked else b""
        payload = _recv_exact(sock, length, buffer)

        if is_masked:
            payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))

        if opcode == 0x08:  # Connection Close
            raise ConnectionError("CDP WebSocket server closed the connection.")
        if opcode == 0x09:  # Ping -> send Pong
            _send_ws_control_frame(sock, 0x0A, payload)
            continue
        if opcode == 0x0A:  # Pong
            continue
        if opcode == 0x01:  # Text frame (start of single or fragmented message)
            fragments = bytearray(payload)
            in_text_message = True
            if fin:
                return fragments.decode("utf-8", errors="ignore")
            continue
        if opcode == 0x00:  # Continuation frame
            if not in_text_message:
                continue
            if len(fragments) + len(payload) > _MAX_WS_PAYLOAD_BYTES:
                raise ConnectionError("Reassembled WebSocket message exceeds safety limit.")
            fragments.extend(payload)
            if fin:
                return fragments.decode("utf-8", errors="ignore")
            continue


def cdp_evaluate(
    ws_url: str,
    expression: str,
    await_promise: bool = False,
    return_by_value: bool = True,
) -> dict[str, Any]:
    """
    Connects to the specified CDP WebSocket URL, invokes `Runtime.evaluate`,
    returns the result, and cleanly closes the socket.
    """
    parsed = urlparse(ws_url)
    host = (parsed.hostname or "127.0.0.1").lower()
    if host not in _LOOPBACK_HOSTS:
        raise ValueError(f"Refusing non-loopback CDP WebSocket host: {host!r}")
    port = parsed.port or 80
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
    expected_accept = _compute_ws_accept(ws_key)
    handshake = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        f"Upgrade: websocket\r\n"
        f"Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {ws_key}\r\n"
        f"Sec-WebSocket-Version: 13\r\n\r\n"
    )

    deadline = time.monotonic() + max(float(config.NETWORK_TIMEOUT_SEC) * 2.0, 0.5)
    with socket.create_connection((host, port), timeout=config.NETWORK_TIMEOUT_SEC) as sock:
        _apply_deadline(sock, deadline)
        sock.sendall(handshake.encode("ascii"))

        # Read HTTP 101 response header while preserving any trailing WS frame bytes
        resp_buf = bytearray()
        while b"\r\n\r\n" not in resp_buf:
            _apply_deadline(sock, deadline)
            chunk = sock.recv(1024)
            if not chunk:
                raise ConnectionError("CDP WebSocket handshake failed.")
            resp_buf.extend(chunk)
            if len(resp_buf) > _MAX_HTTP_HEADER_BYTES:
                raise ConnectionError("CDP WebSocket handshake header too large.")

        header_end = resp_buf.index(b"\r\n\r\n")
        header_bytes = bytes(resp_buf[:header_end])
        leftover = bytearray(resp_buf[header_end + 4 :])

        header_lines = header_bytes.decode("iso-8859-1", errors="replace").split("\r\n")
        status_line = header_lines[0] if header_lines else ""
        status_parts = status_line.split(" ", 2)
        if len(status_parts) < 2 or not status_parts[0].upper().startswith("HTTP/") or status_parts[1] != "101":
            raise ConnectionError("CDP WebSocket did not return 101 Switching Protocols.")

        headers: dict[str, str] = {}
        for line in header_lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        if headers.get("sec-websocket-accept") != expected_accept:
            raise ConnectionError("CDP WebSocket Sec-WebSocket-Accept mismatch.")

        req_id = 1
        message = {
            "id": req_id,
            "method": "Runtime.evaluate",
            "params": {
                "expression": expression,
                "awaitPromise": await_promise,
                "returnByValue": return_by_value,
            },
        }
        _send_ws_text_frame(sock, json.dumps(message))

        try:
            while True:
                _apply_deadline(sock, deadline)
                raw_msg = _recv_ws_text_frame(sock, leftover, deadline=deadline)
                data = json.loads(raw_msg)
                if isinstance(data, dict) and data.get("id") == req_id:
                    return data
        finally:
            try:
                sock.settimeout(0.5)
                _send_ws_control_frame(sock, 0x08, struct.pack("!H", 1000))
            except Exception:
                pass
