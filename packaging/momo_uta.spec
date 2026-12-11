# -*- mode: python ; coding: utf-8 -*-
"""Build one of three macOS apps:

  MOMO_VARIANT=thin  no bundled demucs; external demucs, optional external FFmpeg
  MOMO_VARIANT=full  bundles demucs + torch; no bundled FFmpeg
"""
import os
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
VERSION = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"),
                    re.M).group(1)
VARIANT = os.environ.get("MOMO_VARIANT", "thin")
TARGET_ARCH = os.environ.get("MOMO_TARGET_ARCH", "arm64")
IDENTITY = os.environ.get("MOMO_CODESIGN_IDENTITY") or ""
assert VARIANT in ("thin", "full"), VARIANT
assert TARGET_ARCH in ("arm64", "x86_64"), TARGET_ARCH
NAME = f"momo-uta-{VARIANT}"

datas = [
    (str(ROOT / "config" / "defaults.json"), "config"),
    (str(ROOT / "data" / "tables"), "data/tables"),
    (str(ROOT / "data" / "curated" / "lyrics_exclude.json"), "data/curated"),
    (str(ROOT / "data" / "curated" / "qq_lyrics_aliases.json"), "data/curated"),
    (str(ROOT / "data" / "curated" / "glossary_lyrics.json"), "data/curated"),
    (str(ROOT / "data" / "curated" / "counters.json"), "data/curated"),
    (str(ROOT / "data" / "corpus" / "ndl_reading_stats.json"), "data/corpus"),
    (str(ROOT / "src" / "momo_player" / "static"), "momo_player/static"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "THIRD_PARTY_NOTICES.md"), "."),
]
datas += collect_data_files("sudachidict_core")
datas += collect_data_files("sudachipy")

excludes = ["tkinter", "pytest", "IPython"]
if VARIANT == "thin":
    excludes += ["demucs", "torch", "torchaudio", "torchvision", "torchgen",
                 "functorch", "triton"]

hiddenimports = [
    "webview.platforms.cocoa",
    "AppKit",
    "Foundation",
    "PyObjCTools",
    "mutagen",
    "sudachipy",
    "sudachidict_core",
    "momo_yomi.annotate",
    "momo_player.core.vocals",
]

if VARIANT == "full":
    datas += collect_data_files("demucs")
    hiddenimports += collect_submodules("demucs")
    hiddenimports += ["torch"]

a = Analysis(
    [str(ROOT / "src" / "momo_uta_app" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    argv_emulation=False,
    target_arch=TARGET_ARCH,
    codesign_identity=IDENTITY or None,
    entitlements_file=(str(ROOT / "packaging" / "entitlements.plist")
                       if IDENTITY else None),
    icon=str(ROOT / "assets" / "momo-uta-logo.icns"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=NAME,
)

app = BUNDLE(
    coll,
    name=f"{NAME}.app",
    icon=str(ROOT / "assets" / "momo-uta-logo.icns"),
    bundle_identifier=f"local.momo.uta.{VARIANT}",
    info_plist={
        "CFBundleName": "桃歌",
        "CFBundleDisplayName": "桃歌",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "12.0",
    },
)
