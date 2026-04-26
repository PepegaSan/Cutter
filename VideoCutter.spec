# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for Video Cutter (one-file, windowed).

Commit this file to the repo so builds are reproducible and GitHub/CI can run:
  pyinstaller --noconfirm --clean VideoCutter.spec

If the EXE fails at runtime, add more packages to the collect_all list below
or extra hiddenimports (see root README).
"""
from __future__ import annotations

import os

from PyInstaller.utils.hooks import collect_all

# Directory containing this .spec (stable pathex for datas/hooks)
try:
    _SPEC_DIR = os.path.dirname(os.path.abspath(SPEC))
except NameError:  # pragma: no cover
    _SPEC_DIR = os.getcwd()

_datas: list[tuple[str, str]] = []
_binaries: list[tuple[str, str, str]] = []
_hiddenimports = [
    "cutter_i18n",
    "theme_palette",
    "davinci_api",
    "scene_formats",
]

_d, _b, _h = collect_all("customtkinter")
_datas += _d
_binaries += _b
_hiddenimports += _h

try:
    _d, _b, _h = collect_all("tkinterdnd2")
    _datas += _d
    _binaries += _b
    _hiddenimports += _h
except Exception:
    # Optional dependency — app runs without drag-and-drop
    pass

block_cipher = None

a = Analysis(
    ["cutter.py"],
    pathex=[_SPEC_DIR],
    binaries=_binaries,
    datas=_datas,
    hiddenimports=_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="VideoCutter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)
