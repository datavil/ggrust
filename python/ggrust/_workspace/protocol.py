"""Messages between the workspace app and its worker: a JSON header plus raw bytes.

Each message is ``<header length><payload length>`` (two big-endian u32), then the
UTF-8 JSON header, then the payload (PNG bytes, or nothing). JSON keeps the app safe
from what the worker sends (no pickle), and the payload crosses without base64.
This module does not start processes or know message kinds.
"""

import asyncio
import json
import socket
import struct

_LENGTHS = struct.Struct(">II")
MAX_HEADER = 1 << 20  # bytes
MAX_PAYLOAD = 1 << 30  # bytes

Header = dict[str, object]


class ProtocolError(ValueError):
    """A message breaks the framing (a length over the limits or bad JSON)."""


def encode(header: Header, payload: bytes = b"") -> bytes:
    """Return the bytes of one message."""
    data = json.dumps(header).encode()
    return _LENGTHS.pack(len(data), len(payload)) + data + payload


def _decode(lengths: bytes) -> tuple[int, int]:
    header_length, payload_length = _LENGTHS.unpack(lengths)
    if header_length > MAX_HEADER or payload_length > MAX_PAYLOAD:
        raise ProtocolError(f"message too large: {header_length} + {payload_length} bytes")
    return header_length, payload_length


def _header(data: bytes) -> Header:
    try:
        header = json.loads(data)
    except ValueError as error:
        raise ProtocolError(f"bad header: {error}") from None
    if not isinstance(header, dict):
        raise ProtocolError("header is not a JSON object")
    return header


def _receive_exactly(connection: socket.socket, size: int) -> bytes:
    chunks: list[bytes] = []
    while size:
        chunk = connection.recv(min(size, 1 << 20))
        if not chunk:
            raise EOFError("connection closed")
        chunks.append(chunk)
        size -= len(chunk)
    return b"".join(chunks)


def receive(connection: socket.socket) -> tuple[Header, bytes]:
    """Read one message from a blocking socket; raise ``EOFError`` when it closes."""
    header_length, payload_length = _decode(_receive_exactly(connection, _LENGTHS.size))
    header = _header(_receive_exactly(connection, header_length))
    return header, _receive_exactly(connection, payload_length)


async def read(reader: asyncio.StreamReader) -> tuple[Header, bytes]:
    """Read one message from a stream; raise ``asyncio.IncompleteReadError`` at its end."""
    header_length, payload_length = _decode(await reader.readexactly(_LENGTHS.size))
    header = _header(await reader.readexactly(header_length))
    return header, await reader.readexactly(payload_length)
