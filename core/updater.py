# -*- coding: utf-8 -*-
"""联网自动更新：检查新版本、下载并校验运行时 exe。

设计边界：
- 更新源可配置（config.update.manifest_url），强制 HTTPS（开发态 allow_insecure 例外）；
- 只更新本机 runtime 下的 Web/Helper 两个 exe，不替换 launcher 自身、不执行下载内容；
- 下载到 .part 临时文件，SHA256 + 大小校验通过后才原子改名为正式文件并写 .ready；
- 复用 core.catalog 的 _fetch / _download_to（流式、UA、超时、大小上限）；
- 网络异常做 3 次退避重试，失败清理临时文件，返回结构化 dict 给前端。

manifest 格式（schema 1）见仓库计划文件；本模块不负责发布/上传。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
from pathlib import Path
from typing import Any, Dict, List, Optional

import config as app_config
from core import catalog
from core.paths import runtime_root

FILES = ("PrinterAgentWeb.exe", "PrinterAgentHelper.exe")
MAX_FILE_BYTES = 300 * 1024 * 1024
READY_MARK = ".ready"
_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


# ------------------------------------------------------------------ 版本与配置
def _version_tuple(value: Any) -> tuple:
    """把 "5.1.0" 转成 (5,1,0)；非标准版本用字符串兜底，避免 TypeError。"""
    text = str(value or "").strip()
    match = _VERSION_RE.match(text)
    if match:
        return tuple(int(x) for x in match.groups())
    return (-1, text)


def _update_config() -> Dict[str, Any]:
    cfg = app_config.load_config() or {}
    section = cfg.get("update")
    return section if isinstance(section, dict) else {}


def _manifest_url() -> str:
    return str(_update_config().get("manifest_url") or "").strip()


def _allow_insecure() -> bool:
    return bool(_update_config().get("allow_insecure"))


def _validate_url(url: str) -> None:
    if not url:
        raise RuntimeError("未配置更新源，请先在设置里填写 manifest URL")
    low = url.lower()
    if not low.startswith("https://") and not (low.startswith("http://") and _allow_insecure()):
        raise RuntimeError("更新源必须使用 HTTPS（开发调试可临时开启 allow_insecure）")


# ------------------------------------------------------------------ 工具
def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _fetch_with_retry(url: str, max_bytes: int = 2 * 1024 * 1024) -> bytes:
    """带 3 次退避重试的 GET，复用 catalog._fetch。"""
    last = None
    for attempt in range(3):
        try:
            return catalog._fetch(url, max_bytes=max_bytes)
        except Exception as exc:  # 网络抖动 / 5xx 统一退避重试
            last = exc
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError("连接更新源失败（已重试 3 次）：{}".format(last))


def _runtime_dir(version: str) -> Path:
    return runtime_root() / version


def _dir_ready(path: Path, files: Optional[Dict[str, Any]] = None) -> bool:
    """目录有效：.ready 存在 + 两个 exe 齐全；若带 files 则再校验 sha256/size。"""
    if not (path / READY_MARK).is_file():
        return False
    for name in FILES:
        target = path / name
        if not target.is_file() or target.stat().st_size == 0:
            return False
        if files and name in files:
            meta = files[name] or {}
            expect_size = int(meta.get("size") or 0)
            if expect_size and target.stat().st_size != expect_size:
                return False
            expect_sha = str(meta.get("sha256") or "")
            if expect_sha and _sha256(target).lower() != expect_sha.lower():
                return False
    return True


# ------------------------------------------------------------------ 公开 API
def check_update() -> Dict[str, Any]:
    """检查是否有新版本。返回结构化结果，永不抛异常到调用方。"""
    try:
        import version as app_version
        current = str(app_version.APP_VERSION)
        url = _manifest_url()
        _validate_url(url)
        raw = _fetch_with_retry(url)
        try:
            manifest = json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            raise RuntimeError("更新源返回的内容不是合法 JSON")
        if not isinstance(manifest, dict):
            raise RuntimeError("更新源格式错误（顶层不是对象）")
        files = manifest.get("files")
        if not isinstance(files, dict):
            raise RuntimeError("更新源缺少 files 字段")
        for name in FILES:
            meta = files.get(name)
            if not isinstance(meta, dict) or not meta.get("url") or not meta.get("sha256"):
                raise RuntimeError("更新源缺少 {} 的 url/sha256".format(name))
            _validate_url(str(meta["url"]))
        latest = str(manifest.get("version") or "")
        if not latest:
            raise RuntimeError("更新源缺少 version 字段")
        return {
            "ok": True,
            "current": current,
            "latest": latest,
            "update_available": _version_tuple(latest) > _version_tuple(current),
            "notes": str(manifest.get("notes") or ""),
            "manifest": manifest,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def download_update(manifest: Dict[str, Any]) -> Dict[str, Any]:
    """按 manifest 下载并校验两个 exe 到 runtime/<新版本>/。"""
    try:
        if not isinstance(manifest, dict):
            raise RuntimeError("manifest 无效")
        version = str(manifest.get("version") or "").strip()
        if not version:
            raise RuntimeError("manifest 缺少 version")
        files = manifest.get("files")
        if not isinstance(files, dict):
            raise RuntimeError("manifest 缺少 files")

        target_dir = _runtime_dir(version)
        target_dir.mkdir(parents=True, exist_ok=True)

        # 已存在且校验通过则直接返回，避免重复下载
        if _dir_ready(target_dir, files):
            return {"ok": True, "version": version, "path": str(target_dir), "cached": True}

        for name in FILES:
            meta = files.get(name)
            if not isinstance(meta, dict):
                raise RuntimeError("缺少 {} 的条目".format(name))
            file_url = str(meta.get("url") or "")
            _validate_url(file_url)
            expect_size = int(meta.get("size") or 0)
            expect_sha = str(meta.get("sha256") or "").strip().lower()
            if not expect_sha or len(expect_sha) != 64:
                raise RuntimeError("{} 的 sha256 无效".format(name))
            part = target_dir / (name + ".part")
            final = target_dir / name
            try:
                size = catalog._download_to(file_url, part, max_bytes=MAX_FILE_BYTES)
                if expect_size and size != expect_size:
                    raise RuntimeError("{} 大小不符（期望 {}，实际 {}）".format(name, expect_size, size))
                actual = _sha256(part)
                if actual != expect_sha:
                    raise RuntimeError("{} 校验失败（sha256 不符）".format(name))
                os.replace(part, final)
            finally:
                if part.exists():
                    try:
                        part.unlink()
                    except OSError:
                        pass

        (target_dir / READY_MARK).write_text("ok", encoding="utf-8")
        return {"ok": True, "version": version, "path": str(target_dir), "cached": False}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def list_installed() -> List[Dict[str, Any]]:
    """列出本机 runtime 下的有效版本目录。"""
    root = runtime_root()
    out: List[Dict[str, Any]] = []
    if not root.is_dir():
        return out
    for child in root.iterdir():
        if not child.is_dir() or not _VERSION_RE.match(child.name):
            continue
        if _dir_ready(child):
            out.append({"version": child.name, "path": str(child)})
    out.sort(key=lambda x: _version_tuple(x["version"]))
    return out
