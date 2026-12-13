#!/usr/bin/env python3
"""Unit tests for scripts/setup_from_apk.py using synthetic temporary APKs."""

from __future__ import annotations

import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import setup_from_apk  # noqa: E402

SAMPLE_APP_XML = """<?xml version="1.0" encoding="utf-8"?>
<application xmlns="http://ns.adobe.com/air/application/3.8">
  <id>com.example.test</id>
  <initialWindow><content>gosucc_loader_android.swf</content></initialWindow>
  <extensions>
    <extensionID>com.example.android.ane</extensionID>
  </extensions>
</application>
"""


def _make_apk(path: Path, entries: dict[str, bytes | str]) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


def _u30(val: int) -> bytes:
    return setup_from_apk._write_u30(val)


def _build_synthetic_abc(strings: list[str], include_page_login: bool = True) -> bytes:
    """Build a minimal valid AVM2 ABC containing strings and optional Page_login.getDeviceId."""
    all_strings = list(strings)
    if include_page_login:
        # Ensure namespace and method names exist in the string pool
        for s in ("page", "Page_login", "page:Page_login", "getDeviceId"):
            if s not in all_strings:
                all_strings.append(s)

    out = bytearray(struct.pack("<HH", 16, 46))  # minor=16, major=46
    out.extend(_u30(0))  # int_count
    out.extend(_u30(0))  # uint_count
    out.extend(_u30(0))  # double_count

    # string_count (1-based)
    out.extend(_u30(len(all_strings) + 1))
    for s in all_strings:
        b = s.encode("utf-8")
        out.extend(_u30(len(b)) + b)

    if not include_page_login:
        out.extend(b"\x00" * 9)  # empty ns, ns_set, multiname, method, meta, class, script, body
        return bytes(out)

    idx = {s: i + 1 for i, s in enumerate(all_strings)}
    # namespaces: [1] PackageNamespace("page"), [2] PrivateNamespace("page:Page_login")
    out.extend(_u30(3))
    out.extend(bytes([0x16]) + _u30(idx["page"]))
    out.extend(bytes([0x05]) + _u30(idx["page:Page_login"]))
    # ns_sets: empty
    out.extend(_u30(0))
    # multinames: [1] QName(ns=1, "Page_login"), [2] QName(ns=2, "getDeviceId")
    out.extend(_u30(3))
    out.extend(bytes([0x07]) + _u30(1) + _u30(idx["Page_login"]))
    out.extend(bytes([0x07]) + _u30(2) + _u30(idx["getDeviceId"]))
    # methods: 3 methods (0=iinit, 1=cinit, 2=getDeviceId)
    out.extend(_u30(3))
    for _ in range(3):
        out.extend(_u30(0) + _u30(0) + _u30(0) + bytes([0]))
    # metadata: 0
    out.extend(_u30(0))
    # classes: 1 (page:Page_login with method trait getDeviceId -> midx=2)
    out.extend(_u30(1))
    # instance_info
    out.extend(_u30(1) + _u30(0) + bytes([0]) + _u30(0) + _u30(0))
    # 1 trait: Method (kind=1), disp_id=0, method=2
    out.extend(_u30(1) + _u30(2) + bytes([1]) + _u30(0) + _u30(2))
    # class_info: cinit=1, 0 traits
    out.extend(_u30(1) + _u30(0))
    # scripts: 0
    out.extend(_u30(0))
    # method_bodies: 1 (midx=2, original code returns null)
    orig_code = bytes([0xD0, 0x30, 0x20, 0x48])  # getlocal_0; pushscope; pushnull; returnvalue
    out.extend(_u30(1))
    out.extend(_u30(2) + _u30(4) + _u30(2) + _u30(0) + _u30(1))
    out.extend(_u30(len(orig_code)) + orig_code)
    out.extend(_u30(0) + _u30(0))  # 0 exceptions, 0 traits
    return bytes(out)


def _wrap_fws(abc: bytes, xor_key: int | None = None) -> bytes:
    """Wrap an ABC blob in an uncompressed FWS SWF (optionally 1-byte-XOR SWB)."""
    do_abc_payload = struct.pack("<I", 1) + b"merged\x00" + abc
    do_abc_tag = struct.pack("<HI", (82 << 6) | 0x3F, len(do_abc_payload)) + do_abc_payload
    end_tag = struct.pack("<H", 0)
    # Minimal RECT (nbits=0 -> 1 byte) + FrameRate(2) + FrameCount(2)
    body = b"\x00" + struct.pack("<HH", 0x1800, 1) + do_abc_tag + end_tag
    swf = b"FWS" + bytes([28]) + struct.pack("<I", 8 + len(body)) + body
    if xor_key is not None:
        return bytes([xor_key]) + bytes(b ^ xor_key for b in swf)
    return swf


class TestSetupFromApk(unittest.TestCase):
    def test_extracts_assets_preserves_extensions_and_gitkeep(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            apk = tmp_path / "game.apk"
            out = tmp_path / "client_assets"
            out.mkdir()
            (out / ".gitkeep").write_text("", encoding="utf-8")

            _make_apk(apk, {
                "AndroidManifest.xml": b"binary-manifest",
                "classes.dex": b"dex",
                "assets/META-INF/AIR/application.xml": SAMPLE_APP_XML,
                "assets/META-INF/AIR/extensions/com.example.ane/META-INF/ANE/extension.xml": "<ext/>",
                "assets/xml.pkg": b"pkg",
                "assets/xml.cfg": b"cfg",
            })

            res = setup_from_apk.extract_apk(apk, out_dir=out)

            self.assertEqual(res["missing"], [])
            self.assertEqual(res["extensions_preserved"], 1)
            self.assertFalse(res["stripped_extensions"])
            self.assertTrue((out / ".gitkeep").is_file())
            self.assertTrue((out / "xml.pkg").is_file())
            self.assertTrue((out / "xml.cfg").is_file())
            self.assertTrue(
                (out / "META-INF/AIR/extensions/com.example.ane/META-INF/ANE/extension.xml").is_file()
            )
            self.assertFalse((out / "classes.dex").exists())
            self.assertEqual(
                (out / "server_url.txt").read_text(encoding="utf-8"),
                "http://127.0.0.1:8080",
            )

    def test_patches_swb_and_loader_swf_urls_and_device_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            apk = tmp_path / "game.apk"
            out = tmp_path / "client_assets"

            swb_abc = _build_synthetic_abc(
                [
                    "https://example.invalid/g/local/android",
                    "https://example.invalid/g/fb/android",
                    "https://s3.example.invalid/android-version/version.xml",
                    "http://cdn-android.example.invalid/v1/",
                    "https://play.google.com/store/apps/details?id=keep.me",
                ],
                include_page_login=True,
            )
            loader_abc = _build_synthetic_abc(
                ["https://bucket.s3.amazonaws.com/"],
                include_page_login=False,
            )

            _make_apk(apk, {
                "assets/META-INF/AIR/application.xml": SAMPLE_APP_XML,
                "assets/xml.pkg": b"pkg",
                "assets/xml.cfg": b"cfg",
                "assets/gosucc_android.swb": _wrap_fws(swb_abc, xor_key=0xF1),
                "assets/gosucc_loader_android.swf": _wrap_fws(loader_abc, xor_key=None),
            })

            res = setup_from_apk.extract_apk(apk, out_dir=out, server_url="http://127.0.0.1:9090")

            self.assertEqual(res["urls_patched"], 5)
            self.assertTrue(res["device_id_patched"])
            self.assertEqual(
                res["patched_files"],
                ["gosucc_android.swb", "gosucc_loader_android.swf"],
            )

            # Decode patched SWB and verify header length + rewritten strings + bytecode
            patched_swb = (out / "gosucc_android.swb").read_bytes()
            self.assertEqual(patched_swb[0], 0xF1)
            dec_swf = bytes(b ^ 0xF1 for b in patched_swb[1:])
            self.assertEqual(dec_swf[:3], b"FWS")
            self.assertEqual(struct.unpack("<I", dec_swf[4:8])[0], len(dec_swf))
            self.assertIn(b"http://127.0.0.1:9090/g/local/android", dec_swf)
            self.assertIn(b"http://127.0.0.1:9090/g/fb/android", dec_swf)
            self.assertIn(b"http://127.0.0.1:9090/version.xml", dec_swf)
            self.assertIn(b"http://127.0.0.1:9090/v1/", dec_swf)
            self.assertIn(b"https://play.google.com/store/apps/details?id=keep.me", dec_swf)
            self.assertIn(setup_from_apk.LOCAL_DEVICE_ID.encode("utf-8"), dec_swf)

            # Re-running patch_swf_file on already-patched SWB must parse cleanly with 0 URL changes
            r2 = setup_from_apk.patch_swf_file(
                out / "gosucc_android.swb", "http://127.0.0.1:9090", is_swb=True, patch_device_id=False
            )
            self.assertEqual(r2["urls_patched"], 0)

            # Loader SWF S3 URL rewritten
            patched_loader = (out / "gosucc_loader_android.swf").read_bytes()
            self.assertEqual(struct.unpack("<I", patched_loader[4:8])[0], len(patched_loader))
            self.assertIn(b"http://127.0.0.1:9090/s3/", patched_loader)

    def test_no_patch_flag_leaves_swb_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            apk = tmp_path / "game.apk"
            out = tmp_path / "client_assets"
            orig_swb = _wrap_fws(
                _build_synthetic_abc(["https://example.invalid/g/local/android"]),
                xor_key=0xF1,
            )
            _make_apk(apk, {
                "assets/META-INF/AIR/application.xml": SAMPLE_APP_XML,
                "assets/xml.pkg": b"pkg",
                "assets/xml.cfg": b"cfg",
                "assets/gosucc_android.swb": orig_swb,
            })

            res = setup_from_apk.extract_apk(apk, out_dir=out, patch_client=False)
            self.assertEqual(res["urls_patched"], 0)
            self.assertFalse(res["device_id_patched"])
            self.assertEqual((out / "gosucc_android.swb").read_bytes(), orig_swb)

    def test_strip_extensions_flag_removes_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            apk = tmp_path / "game.apk"
            out = tmp_path / "client_assets"

            _make_apk(apk, {
                "assets/META-INF/AIR/application.xml": SAMPLE_APP_XML,
                "assets/xml/xml.pkg": b"pkg",
                "assets/xml/xml.cfg": b"cfg",
            })

            res = setup_from_apk.extract_apk(apk, out_dir=out, strip_extensions=True)

            self.assertEqual(res["missing"], [])
            self.assertTrue(res["stripped_extensions"])
            app_xml = (out / "META-INF/AIR/application.xml").read_text(encoding="utf-8")
            self.assertNotIn("<extensions>", app_xml)
            self.assertIn("<content>gosucc_loader_android.swf</content>", app_xml)

    def test_rejects_zip_slip_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            apk = tmp_path / "evil.apk"
            out = tmp_path / "client_assets"

            _make_apk(apk, {"assets/../../escape.txt": "nope"})

            with self.assertRaises(ValueError):
                setup_from_apk.extract_apk(apk, out_dir=out)


if __name__ == "__main__":
    unittest.main()
