#!/usr/bin/env python3
"""Prepare ./client_assets/ from a user-supplied Battlefront Heroes .apk."""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import zipfile
from pathlib import Path

DEFAULT_URL = "http://127.0.0.1:8080"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = PROJECT_ROOT / "client_assets"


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


def extract_apk(
    apk_path: Path,
    out_dir: Path = DEFAULT_OUT,
    server_url: str = DEFAULT_URL,
    strip_extensions: bool = False,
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

    (out_root / "server_url.txt").write_text(server_url.strip(), encoding="utf-8")

    app_xml = out_root / "META-INF" / "AIR" / "application.xml"
    stripped = False
    if strip_extensions and app_xml.is_file():
        stripped = _strip_extensions_block(app_xml)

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
        "missing": missing,
        "out_dir": out_root,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract Battlefront Heroes client files from your own .apk into client_assets/."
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
        help=f"Local RPC server URL written to server_url.txt (default: {DEFAULT_URL})",
    )
    parser.add_argument(
        "--strip-extensions",
        action="store_true",
        help="Remove <extensions>...</extensions> from META-INF/AIR/application.xml for desktop adl.exe",
    )
    args = parser.parse_args(argv)

    try:
        res = extract_apk(
            args.apk,
            out_dir=args.out,
            server_url=args.url,
            strip_extensions=args.strip_extensions,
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

    if res["missing"]:
        print(
            "[WARN] Expected file(s) not found after extraction: "
            + ", ".join(res["missing"]),
            file=sys.stderr,
        )

    print(
        "[NOTE] Base APK structure and server_url.txt are ready. "
        "An untouched original APK may still require redirecting the server endpoint "
        "in xml.cfg or the .swf (to be verified against a clean APK)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
