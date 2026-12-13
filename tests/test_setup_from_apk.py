#!/usr/bin/env python3
"""Unit tests for scripts/setup_from_apk.py using synthetic temporary APKs."""

from __future__ import annotations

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
  <initialWindow><content>game.swf</content></initialWindow>
  <extensions>
    <extensionID>com.example.android.ane</extensionID>
  </extensions>
</application>
"""


def _make_apk(path: Path, entries: dict[str, bytes | str]) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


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
                "assets/game.swf": b"FWS",
                "assets/xml.pkg": b"pkg",
                "assets/xml.cfg": b"cfg",
            })

            res = setup_from_apk.extract_apk(apk, out_dir=out)

            self.assertEqual(res["missing"], [])
            self.assertEqual(res["extensions_preserved"], 1)
            self.assertFalse(res["stripped_extensions"])
            self.assertTrue((out / ".gitkeep").is_file())
            self.assertTrue((out / "game.swf").is_file())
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
            self.assertIn("<extensions>", (out / "META-INF/AIR/application.xml").read_text(encoding="utf-8"))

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
            self.assertIn("<content>game.swf</content>", app_xml)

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
