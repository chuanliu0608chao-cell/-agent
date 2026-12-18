# -*- mode: python ; coding: utf-8 -*-
import re
from pathlib import Path

_version_text = Path("version.py").read_text(encoding="utf-8")
_version_match = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', _version_text, re.M)
if not _version_match:
    raise SystemExit("launcher.spec: 无法从 version.py 读取 APP_VERSION")
APP_VERSION = _version_match.group(1)

a = Analysis(
    ['launcher.py'],
    pathex=[],
    binaries=[],
    datas=[('release/payload.zip', '.'), ('assets/splash_bg.png', 'assets'), ('assets/splash_icon.png', 'assets')],
    hiddenimports=['version', 'tkinter'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'torch', 'torchvision', 'torchaudio', 'torchtext',
        'transformers', 'sentencepiece', 'sklearn', 'scipy',
        'pandas', 'matplotlib', 'numpy', 'tensorflow', 'keras',
        'onnxruntime', 'soundfile', 'av', 'lightning', 'nltk',
        'pytest', 'IPython', 'jupyter', 'notebook', 'grpc',
        'opentelemetry', 'sqlalchemy', 'cloudpickle', 'fsspec',
        'PIL', 'webview', 'pythonnet', 'clr_loader',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='PrinterAgent_Portable_v' + APP_VERSION,
    icon='assets/printer_agent.ico',
    version='version_info.txt',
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
)