# -*- mode: python ; coding: utf-8 -*-
import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = [('frontend/dist', 'frontend/dist')]
# NAPS2 扫描工具离线安装包（MSI + OCR 词库），随包分发供首次安装使用
datas += [('naps2', 'naps2')]
# 预置配置（模型 key + 超级管理员口令哈希），由 tools/make_provision.py 生成。
# 不存在就不打包：此时程序按普通模式运行，对方照常自己填 key。
# 运行期只认打进包里的这份（exe 同级的 provision.json 不读，见 core/provision.py）。
if os.path.isfile('provision.json'):
    datas += [('provision.json', '.')]
# web_api/bridge.py 是加载层，实现取自 _bridge_impl.py（源码优先）。
# 必须一并打包 .py，否则运行期会退到字节码（版本一变就不兼容）。
# 同时保留 .pyc 作为回退通道：源码加载失败时仍能启动，只是行为可能是旧的
# （此时 system_info 的 bridge_impl 字段会显示 "bytecode"）。
datas += [('web_api/_bridge_impl.py', 'web_api')]
datas += [('web_api/_bridge_impl.pyc', 'web_api')]
datas += [('skills', 'skills')]
datas += collect_data_files('webview')
# pyzbar 自带 libzbar-64.dll / libiconv.dll，显式打包（可选依赖，缺失不影响其它功能）
try:
    import pyzbar
    _pyzbar_dir = Path(os.path.dirname(pyzbar.__file__))
    datas += [(str(p), 'pyzbar') for p in _pyzbar_dir.glob('*.dll') if p.is_file()]
except Exception:
    pass

hiddenimports = [
    'config',
    'version',
    'app_log',
    'bottle',
    'clr_loader',
    'pythonnet',
    'elevated_helper',
    'webview.platforms.edgechromium',
    'webview2_check',
]

# 桥接层 web_api/_bridge_impl.py 内部的 "from core import ..." / "from ai import ..."
# 是运行期动态导入，PyInstaller 静态分析看不见；不显式收集会在运行期抛
# "cannot import name 'machine' from 'core'" 之类错误（打包体也从 ~115MB 掉到 ~26MB，
# 症状就是诊断/修复功能全部失效）。（同一套收集对源码与字节码都有效。）
hiddenimports += collect_submodules('core')
hiddenimports += collect_submodules('ai')

hiddenimports += collect_submodules('minidump')

# 当前 Web 入口只用到 core.print_ops / restore_plan / collectors，
# 静态分析会自行跟随依赖；这里显式排除环境里与本程序无关的重依赖，
# 否则 torch（CUDA）、transformers、sklearn 会被整条链带进来（实测 2.4 GB）。
excludes = [
    'torch', 'torchvision', 'torchaudio', 'torchtext',
    'transformers', 'sentencepiece', 'sklearn', 'scipy',
    'pandas', 'matplotlib', 'numpy', 'tensorflow', 'keras',
    'onnxruntime', 'soundfile', 'av', 'lightning', 'nltk',
    'pytest', 'IPython', 'jupyter', 'notebook', 'grpc',
    'opentelemetry', 'sqlalchemy', 'cloudpickle', 'fsspec',
    'pdfplumber', 'pdfminer', 'openpyxl', 'win32com',
    'networkx', 'optuna',
]

a = Analysis(
    ['app_web.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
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
    name='PrinterAgentWeb',
    icon='assets/printer_agent.ico',
    version='version_info.txt',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
