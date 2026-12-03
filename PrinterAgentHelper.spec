# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = []
hiddenimports += collect_submodules('core')


a = Analysis(
    ['elevated_helper.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['torch', 'torchvision', 'torchaudio', 'torchtext', 'transformers', 'sentencepiece', 'sklearn', 'scipy', 'pandas', 'matplotlib', 'numpy', 'tensorflow', 'keras', 'onnxruntime', 'soundfile', 'av', 'lightning', 'nltk', 'pytest', 'IPython', 'jupyter', 'notebook', 'grpc', 'opentelemetry', 'sqlalchemy', 'cloudpickle', 'fsspec', 'pdfplumber', 'pdfminer', 'openpyxl', 'win32com', 'networkx', 'optuna', 'huggingface_hub', 'datasets', 'narwhals', 'einops', 'sympy', 'jax', 'dask', 'cupy'],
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
    name='PrinterAgentHelper',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=True,
)
