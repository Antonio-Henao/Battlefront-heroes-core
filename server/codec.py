"""Pure binary RPC codec (uintvar, intvar, bool, string, uid, request/batch framing)."""

from __future__ import annotations

from typing import Any


def encode_uintvar(value: int) -> bytes:
    value = int(value)
    if value < 0:
        value = 0
    chunks = []
    while True:
        byte = value & 0x7F
        value >>= 7
        chunks.append(byte)
        if value == 0:
            break
    chunks.reverse()
    out = bytearray()
    for i, b in enumerate(chunks):
        if i < len(chunks) - 1:
            out.append(b | 0x80)
        else:
            out.append(b)
    return bytes(out)


def decode_uintvar(buf: bytes, offset: int = 0) -> tuple[int, int]:
    acc = 0
    while True:
        if offset >= len(buf):
            raise EOFError("Fin inesperado leyendo uintvar")
        b = buf[offset]
        offset += 1
        acc = (acc << 7) | (b & 0x7F)
        if (b & 0x80) == 0:
            return acc, offset


def encode_intvar(value: int) -> bytes:
    value = int(value)
    zigzag = ((~value << 1) | 1) & 0xFFFFFFFF if value < 0 else (value << 1) & 0xFFFFFFFF
    return encode_uintvar(zigzag)


def decode_intvar(buf: bytes, offset: int = 0) -> tuple[int, int]:
    u, offset = decode_uintvar(buf, offset)
    val = ~(u >> 1) if (u & 1) != 0 else (u >> 1)
    return val, offset


def encode_bool(flag: bool) -> bytes:
    return b"\x01" if flag else b"\x00"


def decode_bool(buf: bytes, offset: int = 0) -> tuple[bool, int]:
    if offset >= len(buf):
        raise EOFError("Fin inesperado leyendo bool")
    return buf[offset] != 0, offset + 1


def encode_string(text: str) -> bytes:
    """Codifica un string exactamente como OutputData.writeString / InputData.readString.

    The protocol writes the number of CHARACTERS (BMP codepoints <= U+FFFF),
    followed by UTF-8 bytes (1, 2, or 3 bytes per character).
    """
    s = "".join(ch for ch in str(text) if ord(ch) <= 0xFFFF)
    return encode_uintvar(len(s)) + s.encode("utf-8")


def decode_string(buf: bytes, offset: int = 0) -> tuple[str, int]:
    """Decodifica un string exactamente como InputData.readString (longitud en caracteres UTF-8)."""
    char_count, offset = decode_uintvar(buf, offset)
    chars: list[str] = []
    for _ in range(char_count):
        if offset >= len(buf):
            raise EOFError("Fin inesperado leyendo string UTF-8")
        b0 = buf[offset]
        offset += 1
        hi = b0 >> 4
        if hi <= 7:
            cp = b0
        elif hi in (12, 13):
            if offset >= len(buf):
                raise EOFError("Unexpected EOF in UTF-8 extension (2 bytes)")
            b1 = buf[offset]
            offset += 1
            if (b1 & 0xC0) != 0x80:
                raise ValueError(f"Malformed UTF-8 extension byte {b1}")
            cp = ((b0 & 0x1F) << 6) | (b1 & 0x3F)
        elif hi == 14:
            if offset + 1 >= len(buf):
                raise EOFError("Unexpected EOF in UTF-8 extension (3 bytes)")
            b1 = buf[offset]
            b2 = buf[offset + 1]
            offset += 2
            if (b1 & 0xC0) != 0x80 or (b2 & 0xC0) != 0x80:
                raise ValueError(f"Malformed UTF-8 extension bytes {b1}, {b2}")
            cp = ((b0 & 0x0F) << 12) | ((b1 & 0x3F) << 6) | (b2 & 0x3F)
        else:
            raise ValueError(f"Malformed UTF-8 leading byte {b0}")
        chars.append(chr(cp))
    return "".join(chars), offset


def encode_uid(network_id: int, uid_str: str) -> bytes:
    return encode_uintvar(network_id) + encode_string(uid_str)


def decode_uid(buf: bytes, offset: int = 0) -> tuple[tuple[int, str], int]:
    net_id, offset = decode_uintvar(buf, offset)
    uid_str, offset = decode_string(buf, offset)
    return (net_id, uid_str), offset


def parse_request(data: bytes) -> dict[str, Any]:
    offset = 0
    proto_ver, offset = decode_uintvar(data, offset)
    msg_type, offset = decode_uintvar(data, offset)
    session_id, offset = decode_string(data, offset)
    save_ver, offset = decode_intvar(data, offset)
    payload = data[offset:]
    return {
        "proto_ver": proto_ver,
        "msg_type": msg_type,
        "session_id": session_id,
        "save_ver": save_ver,
        "payload_hex": payload.hex(" "),
        "payload_len": len(payload),
        "payload_bytes": payload,
    }


def parse_batch_payload(payload: bytes) -> dict[str, Any]:
    offset = 0
    batch_mode, offset = decode_uintvar(payload, offset)
    count, offset = decode_uintvar(payload, offset)
    items = []
    for _ in range(count):
        sub_type, offset = decode_uintvar(payload, offset)
        sub_len, offset = decode_uintvar(payload, offset)
        sub_data = payload[offset : offset + sub_len]
        offset += sub_len
        items.append({
            "sub_msg_type": sub_type,
            "sub_len": sub_len,
            "sub_payload_hex": sub_data.hex(" "),
            "sub_payload_bytes": sub_data,
        })
    return {
        "batch_mode": batch_mode,
        "count": count,
        "items": items,
        "trailing_bytes": len(payload) - offset,
    }


def build_response(msg_type: int, body: bytes, flag_byte: int = 0) -> bytes:
    return bytes([flag_byte & 0xFF, msg_type & 0xFF]) + body
