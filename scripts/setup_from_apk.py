#!/usr/bin/env python3
"""Prepare ./client_assets/ from a user-supplied Battlefront Heroes .apk."""

from __future__ import annotations

import argparse
import re
import shutil
import struct
import sys
import zipfile
import zlib
from pathlib import Path

DEFAULT_URL = "http://127.0.0.1:8080"
LOCAL_DEVICE_ID = "local_player_device"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = PROJECT_ROOT / "client_assets"

_URL_REWRITES: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"^https?://[^/]+(/g/(?:fb|google|local|ok|vk)/(?:android|ios)(?:\?.*)?)$"),
        r"\1",
    ),
    (re.compile(r"^https?://[^/]+/android-version/version\.xml$"), "/version.xml"),
    (re.compile(r"^https?://[^/]+\.s3\.amazonaws\.com/$"), "/s3/"),
    (re.compile(r"^https?://cdn-android\.[^/]+/v1/$"), "/v1/"),
]


def _safe_target(out_root: Path, rel_path: str) -> Path:
    target = (out_root / rel_path).resolve()
    if target != out_root and out_root not in target.parents:
        raise ValueError(f"Unsafe zip entry path: {rel_path}")
    return target


def _strip_extensions_block(app_xml: Path) -> bool:
    text = app_xml.read_text(encoding="utf-8")
    updated, count = re.subn(
        r"\s*<extensions\b[^>]*>.*?</extensions>\s*",
        "\n",
        text,
        flags=re.DOTALL,
    )
    if count:
        app_xml.write_text(updated, encoding="utf-8")
        return True
    return False


def _read_u30(buf: bytes, pos: int) -> tuple[int, int]:
    val = 0
    shift = 0
    for _ in range(5):
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7
    raise ValueError("Invalid ABC u30 encoding")


def _write_u30(val: int) -> bytes:
    if val < 0:
        raise ValueError(f"u30 cannot be negative: {val}")
    out = bytearray()
    while True:
        b = val & 0x7F
        val >>= 7
        if val:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _rewrite_url_string(value: str, base_url: str) -> str:
    for pattern, repl in _URL_REWRITES:
        m = pattern.match(value)
        if m:
            suffix = m.expand(repl) if "\\" in repl else repl
            return f"{base_url}{suffix}"
    return value


def _skip_traits(
    buf: bytes,
    pos: int,
    multinames: list[str],
    owner: str,
    method_owner: dict[int, str],
) -> int:
    count, pos = _read_u30(buf, pos)
    for _ in range(count):
        name_idx, pos = _read_u30(buf, pos)
        tname = multinames[name_idx] if name_idx < len(multinames) else ""
        kind_byte = buf[pos]
        pos += 1
        kind = kind_byte & 0x0F
        if kind in (0, 6):  # Slot, Const
            _, pos = _read_u30(buf, pos)
            _, pos = _read_u30(buf, pos)
            vidx, pos = _read_u30(buf, pos)
            if vidx:
                pos += 1
        elif kind in (1, 2, 3, 5):  # Method, Getter, Setter, Function
            _, pos = _read_u30(buf, pos)
            midx, pos = _read_u30(buf, pos)
            method_owner[midx] = f"{owner}.{tname}"
        elif kind == 4:  # Class
            _, pos = _read_u30(buf, pos)
            _, pos = _read_u30(buf, pos)
        else:
            raise ValueError(f"Unsupported ABC trait kind: {kind}")
        if kind_byte & 0x40:  # ATTR_Metadata
            mcount, pos = _read_u30(buf, pos)
            for _ in range(mcount):
                _, pos = _read_u30(buf, pos)
    return pos


def patch_abc(
    abc: bytes,
    server_url: str,
    patch_device_id: bool = True,
) -> tuple[bytes, int, bool]:
    """Rewrite server URLs in the ABC string pool and optionally patch Page_login.getDeviceId."""
    base_url = server_url.rstrip("/")
    pos = 4  # skip minor_version(2), major_version(2)

    # ints & uints
    for _ in range(2):
        cnt, pos = _read_u30(abc, pos)
        for _ in range(max(0, cnt - 1)):
            _, pos = _read_u30(abc, pos)
    # doubles
    cnt, pos = _read_u30(abc, pos)
    pos += max(0, cnt - 1) * 8

    # strings
    str_pool_start = pos
    str_cnt, pos = _read_u30(abc, pos)
    strings: list[str] = [""]
    urls_patched = 0
    for _ in range(1, str_cnt):
        slen, pos = _read_u30(abc, pos)
        raw_s = abc[pos : pos + slen].decode("utf-8", errors="surrogateescape")
        pos += slen
        new_s = _rewrite_url_string(raw_s, base_url)
        if new_s != raw_s:
            urls_patched += 1
        strings.append(new_s)
    str_pool_end = pos

    code_span: tuple[int, int] | None = None
    if patch_device_id:
        # namespaces
        cnt, pos = _read_u30(abc, pos)
        namespaces: list[str] = [""]
        for _ in range(1, cnt):
            pos += 1  # kind
            nidx, pos = _read_u30(abc, pos)
            namespaces.append(strings[nidx] if nidx < len(strings) else "")
        # ns_sets
        cnt, pos = _read_u30(abc, pos)
        for _ in range(1, cnt):
            nsc, pos = _read_u30(abc, pos)
            for _ in range(nsc):
                _, pos = _read_u30(abc, pos)
        # multinames
        cnt, pos = _read_u30(abc, pos)
        multinames: list[str] = [""]
        for _ in range(1, cnt):
            kind = abc[pos]
            pos += 1
            if kind in (0x07, 0x0D):  # QName, QNameA
                ns, pos = _read_u30(abc, pos)
                nm, pos = _read_u30(abc, pos)
                ns_s = namespaces[ns] if ns < len(namespaces) else ""
                nm_s = strings[nm] if nm < len(strings) else ""
                multinames.append(f"{ns_s}:{nm_s}" if ns_s else nm_s)
            elif kind in (0x0F, 0x10):  # RTQName, RTQNameA
                nm, pos = _read_u30(abc, pos)
                multinames.append(strings[nm] if nm < len(strings) else "")
            elif kind in (0x11, 0x12):  # RTQNameL, RTQNameLA
                multinames.append("")
            elif kind in (0x09, 0x0E):  # Multiname, MultinameA
                nm, pos = _read_u30(abc, pos)
                _, pos = _read_u30(abc, pos)
                multinames.append(strings[nm] if nm < len(strings) else "")
            elif kind in (0x1B, 0x1C):  # MultinameL, MultinameLA
                _, pos = _read_u30(abc, pos)
                multinames.append("")
            elif kind == 0x1D:  # TypeName
                _, pos = _read_u30(abc, pos)
                pc, pos = _read_u30(abc, pos)
                for _ in range(pc):
                    _, pos = _read_u30(abc, pos)
                multinames.append("")
            else:
                raise ValueError(f"Unsupported ABC multiname kind: {hex(kind)}")

        # methods
        mcnt, pos = _read_u30(abc, pos)
        for _ in range(mcnt):
            pc, pos = _read_u30(abc, pos)
            _, pos = _read_u30(abc, pos)  # return_type
            for _ in range(pc):
                _, pos = _read_u30(abc, pos)
            _, pos = _read_u30(abc, pos)  # name
            flags = abc[pos]
            pos += 1
            if flags & 0x08:  # HAS_OPTIONAL
                oc, pos = _read_u30(abc, pos)
                for _ in range(oc):
                    _, pos = _read_u30(abc, pos)
                    pos += 1
            if flags & 0x80:  # HAS_PARAM_NAMES
                for _ in range(pc):
                    _, pos = _read_u30(abc, pos)

        # metadata
        meta_cnt, pos = _read_u30(abc, pos)
        for _ in range(meta_cnt):
            _, pos = _read_u30(abc, pos)
            ic, pos = _read_u30(abc, pos)
            for _ in range(ic):
                _, pos = _read_u30(abc, pos)
                _, pos = _read_u30(abc, pos)

        # instances & classes
        ccnt, pos = _read_u30(abc, pos)
        method_owner: dict[int, str] = {}
        class_names: list[str] = []
        for _ in range(ccnt):
            cname_idx, pos = _read_u30(abc, pos)
            cname = multinames[cname_idx] if cname_idx < len(multinames) else ""
            class_names.append(cname)
            _, pos = _read_u30(abc, pos)  # super
            flags = abc[pos]
            pos += 1
            if flags & 0x08:
                _, pos = _read_u30(abc, pos)
            ic, pos = _read_u30(abc, pos)
            for _ in range(ic):
                _, pos = _read_u30(abc, pos)
            _, pos = _read_u30(abc, pos)  # iinit
            pos = _skip_traits(abc, pos, multinames, cname, method_owner)
        for i in range(ccnt):
            _, pos = _read_u30(abc, pos)  # cinit
            pos = _skip_traits(abc, pos, multinames, class_names[i], method_owner)
        # scripts
        scnt, pos = _read_u30(abc, pos)
        for i in range(scnt):
            _, pos = _read_u30(abc, pos)  # sinit
            pos = _skip_traits(abc, pos, multinames, f"script_{i}", method_owner)

        # method bodies
        bcnt, pos = _read_u30(abc, pos)
        for _ in range(bcnt):
            midx, pos = _read_u30(abc, pos)
            for _ in range(4):  # max_stack, local_count, init_scope, max_scope
                _, pos = _read_u30(abc, pos)
            code_len_start = pos
            code_len, pos = _read_u30(abc, pos)
            pos += code_len
            code_end = pos
            exc_cnt, pos = _read_u30(abc, pos)
            for _ in range(exc_cnt):
                for _ in range(5):
                    _, pos = _read_u30(abc, pos)
            pos = _skip_traits(abc, pos, multinames, "", {})

            owner = method_owner.get(midx, "")
            if owner.startswith("page:Page_login.") and (
                owner.endswith(":getDeviceId") or owner.endswith(".getDeviceId")
            ):
                if exc_cnt == 0:
                    code_span = (code_len_start, code_end)
                    break

    device_id_patched = code_span is not None
    if not urls_patched and not device_id_patched:
        return abc, 0, False

    dev_str_idx = 0
    if device_id_patched:
        dev_str_idx = len(strings)
        strings.append(LOCAL_DEVICE_ID)

    # Rebuild string constant pool
    pool = bytearray()
    pool.extend(_write_u30(len(strings) if len(strings) > 1 else 0))
    for s in strings[1:]:
        raw_b = s.encode("utf-8", errors="surrogateescape")
        pool.extend(_write_u30(len(raw_b)))
        pool.extend(raw_b)

    if code_span is not None:
        code_len_start, code_end = code_span
        # getlocal_0; pushscope; pushstring <LOCAL_DEVICE_ID>; returnvalue
        new_code = bytes([0xD0, 0x30, 0x2C]) + _write_u30(dev_str_idx) + bytes([0x48])
        new_code_chunk = _write_u30(len(new_code)) + new_code
        patched = (
            abc[:str_pool_start]
            + bytes(pool)
            + abc[str_pool_end:code_len_start]
            + new_code_chunk
            + abc[code_end:]
        )
    else:
        patched = abc[:str_pool_start] + bytes(pool) + abc[str_pool_end:]

    return patched, urls_patched, device_id_patched


def patch_swf_file(
    path: Path,
    server_url: str,
    is_swb: bool = False,
    patch_device_id: bool = True,
) -> dict[str, int | bool]:
    """Patch DoABC tag(s) in an uncompressed/zlib SWF or 1-byte-XOR SWB file."""
    raw = path.read_bytes()
    xor_key: int | None = None
    if is_swb:
        if len(raw) < 9:
            raise ValueError(f"SWB file too small: {path}")
        xor_key = raw[0]
        swf = bytes(b ^ xor_key for b in raw[1:])
    else:
        swf = raw

    sig = swf[:3]
    if sig not in (b"FWS", b"CWS"):
        raise ValueError(f"Unsupported SWF signature {sig!r} in {path.name}")
    version = swf[3]
    body = zlib.decompress(swf[8:]) if sig == b"CWS" else swf[8:]

    nbits = body[0] >> 3
    header_end = (5 + 4 * nbits + 7) // 8 + 4  # RECT + FrameRate(2) + FrameCount(2)

    out_body = bytearray(body[:header_end])
    pos = header_end
    total_urls = 0
    dev_patched = False

    while pos + 2 <= len(body):
        tag_start = pos
        tc_len = struct.unpack("<H", body[pos : pos + 2])[0]
        pos += 2
        tag_type = tc_len >> 6
        tag_len = tc_len & 0x3F
        if tag_len == 0x3F:
            tag_len = struct.unpack("<I", body[pos : pos + 4])[0]
            pos += 4
        payload = body[pos : pos + tag_len]
        pos += tag_len

        if tag_type == 82:  # DoABC
            nul = payload.index(b"\x00", 4)
            abc_prefix = payload[: nul + 1]
            abc_bytes = payload[nul + 1 :]
            new_abc, u_cnt, d_ok = patch_abc(
                abc_bytes, server_url=server_url, patch_device_id=patch_device_id
            )
            total_urls += u_cnt
            dev_patched = dev_patched or d_ok
            if u_cnt or d_ok:
                new_payload = abc_prefix + new_abc
                out_body.extend(struct.pack("<HI", (82 << 6) | 0x3F, len(new_payload)))
                out_body.extend(new_payload)
            else:
                out_body.extend(body[tag_start:pos])
        else:
            out_body.extend(body[tag_start:pos])

        if tag_type == 0:
            break

    if total_urls or dev_patched:
        new_body = bytes(out_body)
        new_header = sig + bytes([version]) + struct.pack("<I", 8 + len(new_body))
        new_swf = new_header + (zlib.compress(new_body) if sig == b"CWS" else new_body)
        if xor_key is not None:
            final_bytes = bytes([xor_key]) + bytes(b ^ xor_key for b in new_swf)
        else:
            final_bytes = new_swf
        path.write_bytes(final_bytes)

    return {"urls_patched": total_urls, "device_id_patched": dev_patched}


def extract_apk(
    apk_path: Path,
    out_dir: Path = DEFAULT_OUT,
    server_url: str = DEFAULT_URL,
    strip_extensions: bool = False,
    patch_client: bool = True,
) -> dict[str, object]:
    if not apk_path.is_file():
        raise FileNotFoundError(f"APK file not found: {apk_path}")

    out_dir.mkdir(parents=True, exist_ok=True)
    out_root = out_dir.resolve()

    extracted = 0
    extensions_preserved = 0

    with zipfile.ZipFile(apk_path, "r") as zf:
        names = zf.namelist()
        has_assets_prefix = any(n.startswith("assets/") for n in names)

        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename
            rel: str | None = None

            if has_assets_prefix:
                if name.startswith("assets/"):
                    rel = name[len("assets/"):]
                elif name.startswith("META-INF/AIR/"):
                    # Preserve AIR descriptor/extensions if packaged outside assets/
                    rel = name
            else:
                if name.startswith("META-INF/AIR/") or not name.startswith("META-INF/"):
                    rel = name

            if not rel or rel == ".gitkeep":
                continue

            target = _safe_target(out_root, rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            extracted += 1
            if rel.startswith("META-INF/AIR/extensions/"):
                extensions_preserved += 1

    clean_url = server_url.strip()
    (out_root / "server_url.txt").write_text(clean_url, encoding="utf-8")

    app_xml = out_root / "META-INF" / "AIR" / "application.xml"
    stripped = False
    if strip_extensions and app_xml.is_file():
        stripped = _strip_extensions_block(app_xml)

    urls_patched = 0
    device_id_patched = False
    patched_files: list[str] = []
    if patch_client:
        swb_path = out_root / "gosucc_android.swb"
        if swb_path.is_file():
            r = patch_swf_file(swb_path, clean_url, is_swb=True, patch_device_id=True)
            urls_patched += int(r["urls_patched"])
            device_id_patched = bool(r["device_id_patched"])
            if r["urls_patched"] or r["device_id_patched"]:
                patched_files.append(swb_path.name)

        loader_swf = out_root / "gosucc_loader_android.swf"
        if loader_swf.is_file():
            r = patch_swf_file(loader_swf, clean_url, is_swb=False, patch_device_id=False)
            urls_patched += int(r["urls_patched"])
            if r["urls_patched"]:
                patched_files.append(loader_swf.name)

    missing = []
    if not app_xml.is_file():
        missing.append("META-INF/AIR/application.xml")
    for fname in ("xml.pkg", "xml.cfg"):
        if not (out_root / fname).is_file() and not (out_root / "xml" / fname).is_file():
            missing.append(fname)

    return {
        "extracted": extracted,
        "extensions_preserved": extensions_preserved,
        "stripped_extensions": stripped,
        "urls_patched": urls_patched,
        "device_id_patched": device_id_patched,
        "patched_files": patched_files,
        "missing": missing,
        "out_dir": out_root,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract and locally patch Battlefront Heroes client files from your own .apk."
    )
    parser.add_argument("apk", type=Path, help="Path to your legally obtained .apk file")
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"Destination directory (default: {DEFAULT_OUT})",
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help=f"Local RPC server URL (default: {DEFAULT_URL})",
    )
    parser.add_argument(
        "--strip-extensions",
        action="store_true",
        help="Remove <extensions>...</extensions> from META-INF/AIR/application.xml for desktop adl.exe",
    )
    parser.add_argument(
        "--no-patch",
        action="store_true",
        help="Extract only, without patching server URLs or local device-ID login in the client SWF/SWB",
    )
    args = parser.parse_args(argv)

    try:
        res = extract_apk(
            args.apk,
            out_dir=args.out,
            server_url=args.url,
            strip_extensions=args.strip_extensions,
            patch_client=not args.no_patch,
        )
    except (FileNotFoundError, zipfile.BadZipFile, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    print(f"[OK] Extracted {res['extracted']} files into {res['out_dir']}")
    if res["extensions_preserved"]:
        print(f"[OK] Preserved {res['extensions_preserved']} file(s) under META-INF/AIR/extensions/")
    if res["stripped_extensions"]:
        print("[OK] Stripped <extensions> block from META-INF/AIR/application.xml")
    print(f"[OK] Wrote server_url.txt -> {args.url.strip()}")

    if not args.no_patch:
        files_str = ", ".join(res["patched_files"]) if res["patched_files"] else "none"
        print(
            f"[OK] Local client patch ({files_str}): "
            f"{res['urls_patched']} endpoint URL(s) redirected -> {args.url.strip()}, "
            f"auto-login deviceId={'OK' if res['device_id_patched'] else 'not found'}"
        )

    if res["missing"]:
        print(
            "[WARN] Expected file(s) not found after extraction: "
            + ", ".join(res["missing"]),
            file=sys.stderr,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
