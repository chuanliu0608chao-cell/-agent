# -*- coding: utf-8 -*-
"""文件查找（只读）：按名称搜索文件 + 定位常见软件数据目录。

- search_files：优先用 Everything(ES) 快速全盘搜；不可用时回退到限定范围的 os.walk。
- locate_app_data：查注册表安装/存储路径 + 常见盘目录浅扫，定位微信/QQ 等数据目录。
仅只读，不修改任何文件。
"""
import os
import string
import time
from typing import Any, Dict, List

try:
    import winreg
except Exception:
    winreg = None


def _common_roots() -> List[str]:
    roots: List[str] = []
    up = os.environ.get('USERPROFILE', '')
    for p in [os.path.join(up, 'Documents'), os.path.join(up, 'Desktop'), up]:
        if p and os.path.isdir(p):
            roots.append(p)
    for d in string.ascii_uppercase:
        r = d + ':\\'
        if os.path.isdir(r):
            roots.append(r)
    return roots


def _walk_search(query: str, roots: List[str], limit: int,
                 max_depth: int, timeout_s: int) -> List[str]:
    q = query.lower()
    hits: List[str] = []
    t0 = time.time()
    for root in roots:
        base_depth = root.rstrip('\\').count('\\')
        for cur, dirs, files in os.walk(root):
            if time.time() - t0 > timeout_s or len(hits) >= limit:
                return hits
            depth = cur.count('\\') - base_depth
            if depth >= max_depth:
                dirs[:] = []
            for name in files + dirs:
                if q in name.lower():
                    hits.append(os.path.join(cur, name))
                    if len(hits) >= limit:
                        return hits
    return hits


def search_files(query: str, root: str = '', limit: int = 50,
                 max_depth: int = 4, timeout_s: int = 15) -> Dict[str, Any]:
    """按文件名关键词查找文件/目录。root 为空时搜常见位置。"""
    q = str(query or '').strip()
    if not q:
        return {"ok": False, "error": "请输入要查找的文件名关键词"}
    limit = max(1, min(200, int(limit or 50)))
    try:
        from core import bundled_tools
        if bundled_tools.everything_running():
            r = bundled_tools.everything_query(q, limit)
            if isinstance(r, dict) and r.get("ok"):
                return {"ok": True, "engine": "everything",
                        "count": r.get("count", 0), "items": (r.get("items") or [])[:limit]}
    except Exception:
        pass
    roots = [root] if root and os.path.isdir(root) else _common_roots()
    items = _walk_search(q, roots, limit, max(1, int(max_depth or 4)), max(3, int(timeout_s or 15)))
    return {"ok": True, "engine": "walk", "count": len(items), "items": items}


def locate_app_data(app: str = 'wechat') -> Dict[str, Any]:
    """定位常见软件的数据目录（只读）。app 支持 wechat/weixin/qq。"""
    app = str(app or '').lower()
    keyword_map = {
        'wechat': ['xwechat_files', 'wechat files', 'wechat_files', 'weixin', '微信'],
        'weixin': ['xwechat_files', 'wechat files', 'wechat_files', 'weixin', '微信'],
        'qq': ['qq files', 'tencent files', 'tencent'],
    }
    kws = keyword_map.get(app, [app] if app else ['wechat'])
    hits: List[str] = []
    if winreg is not None:
        for sub in (r'Software\Tencent\Weixin', r'Software\Tencent\WeChat', r'Software\Tencent\QQ'):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub) as k:
                    for name in ('InstallPath', 'FileSavePath'):
                        try:
                            v = str(winreg.QueryValueEx(k, name)[0])
                            if v and os.path.isdir(v):
                                hits.append(v)
                        except Exception:
                            pass
            except Exception:
                pass
    bases: List[str] = []
    for d in string.ascii_uppercase:
        r = d + ':\\'
        if os.path.isdir(r):
            bases.append(r)
    for b in (r'D:\常用软件', r'D:\Software', r'C:\Program Files', r'C:\Program Files (x86)'):
        if os.path.isdir(b):
            bases.append(b)
    for base in bases:
        try:
            names = os.listdir(base)
        except Exception:
            continue
        for n in names:
            p = os.path.join(base, n)
            if not os.path.isdir(p):
                continue
            ln = n.lower()
            if any(k in ln for k in kws):
                hits.append(p)
    hits = sorted(set(hits))
    data_dirs: List[str] = []
    for h in hits:
        sub = os.path.join(h, 'xwechat_files')
        if os.path.isdir(sub):
            data_dirs.append(sub)
        try:
            children = os.listdir(h)
        except Exception:
            children = []
        for n in children:
            if 'wechat_files' in n.lower() or 'weixin' in n.lower():
                data_dirs.append(os.path.join(h, n))
    return {"ok": True, "app": app, "candidates": hits, "data_dirs": sorted(set(data_dirs))}
