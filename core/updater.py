# -*- coding: utf-8 -*-
"""联网自动更新：检查新版本、下载并校验运行时 exe。

设计边界：
- 设置里填了 manifest_url 时仍走该 HTTPS 清单，只更新 runtime 下的 Web/Helper；
- 没填更新源时，看公开仓库 latest 跳转到的版本号。有新版本只给出发布页，不下载页面、不下载安装包；
- 不把发布页地址写进配置。配置里的地址永远优先；
- 下载到 .part 临时文件，SHA256 + 大小校验通过后才原子改名为正式文件并写 .ready；
- 清单下载复用 core.catalog 的 _fetch / _download_to。公开版本只请求一次，超时 8 秒；
- 网络失败返回结构化 dict，不抛到调用方。

本模块不负责发布或上传。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

import config as app_config
from core import catalog
from core.paths import runtime_root

FILES = ("PrinterAgentWeb.exe", "PrinterAgentHelper.exe")
MAX_FILE_BYTES = 300 * 1024 * 1024
READY_MARK = ".ready"
_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
# 公开仓库的最新正式版。只看跳转后的版本号，不下载页面，也不下载附件。
GITHUB_LATEST = "https://github.com/chuanliu0608chao-cell/-agent/releases/latest"
GITHUB_PAGE = "https://github.com/chuanliu0608chao-cell/-agent/releases/tag/v{version}"
_TAG_URL = re.compile(
    r"^https://github\.com/chuanliu0608chao-cell/-agent/releases/tag/v(\d+\.\d+\.\d+)$"
)
_GITHUB_TIMEOUT = 8
# 网页跳转通道单独的超时：实测抖动远大于 API（1s ~ 超过 8s），8 秒会误判。
_GITHUB_WEB_TIMEOUT = 15
# API 限流冷却截止（UNIX 秒）。撞过 403 后在这之前跳过 API 通道，
# 直接走网页，避免每次启动都白交一次注定失败的请求。
_API_COOLDOWN_UNTIL = 0.0

# 同一份信息的第二个来源：GitHub REST API。
#
# 为什么要两条通道：`releases/latest` 靠 302 跳转取版本号，这条路径在企业代理 /
# DNS 污染网络下会完全不可达（实测 HTTP 000，8 秒超时）；而 api.github.com 是独立
# 域名与 CDN，同样环境下通常仍可用（实测 200，1.6 秒）。
# 两条都失败时 check_update() 返回 ok=False 并把两边错误都带上——绝不能静默
# 当成“已是最新”，那才是真正危险的失败形态。
#
# 限流：API 未认证为 60 次/小时/IP。这里有 600 秒缓存且只在启动后静默查一次，
# 远低于限流；万一撞上 403 会自动回退到网页通道。
GITHUB_API = "https://api.github.com/repos/chuanliu0608chao-cell/-agent/releases/latest"
_API_TAG = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)$")
_RELEASE_CACHE_SECONDS = 600
_release_cache: Dict[str, Any] = {"at": 0.0, "current": "", "result": None}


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


class _ReleaseRedirect(Exception):
    def __init__(self, url: str) -> None:
        super().__init__(url)
        self.url = url


class _StopRedirect(urllib.request.HTTPRedirectHandler):
    """只收下第一个跳转地址，不继续打开页面或安装包。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        location = newurl or ""
        raise _ReleaseRedirect(urllib.request.urljoin(req.full_url, location))


def _fetch_release_api() -> str:
    """走 GitHub REST API 取最新正式版的 tag（如 ``v5.2.3``）。

    失败一律抛异常，由 ``_check_github`` 回退到网页通道，
    这样两条通道各自的错误都能被收集后根给调用方。
    """
    request = urllib.request.Request(
        GITHUB_API,
        headers={
            "User-Agent": "PrinterAgent-Updater",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_GITHUB_TIMEOUT) as response:
            raw = response.read(256 * 1024).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            # 未认证额度是 60 次/小时/IP，而且是**出口 IP 级共享**的 ——
            # 同一公司的几十台机器、同一栋楼的公共网络很容易一起撞满。
            # 撞上后继续每 10 分钟重试一次毫无意义，所以记一个冷却窗口。
            _api_cool_down(exc)
            raise RuntimeError("接口通道被限流（403）") from exc
        raise
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise RuntimeError("GitHub API 返回的不是对象")
    tag = str(payload.get("tag_name") or "").strip()
    if not tag:
        # 私有 / 不存在的仓库会返回 {"message": "Not Found"}
        raise RuntimeError("GitHub API 未返回 tag_name")
    return tag


def _api_cool_down(exc: Exception) -> None:
    """记下 API 通道的冷却截止时间（读 X-RateLimit-Reset，读不到就用 10 分钟）。"""
    global _API_COOLDOWN_UNTIL
    until = time.time() + 600
    headers = getattr(exc, "headers", None)
    try:
        reset = headers.get("X-RateLimit-Reset") if headers else None
        if reset:
            # reset 是 UNIX 秒；只接受合理范围（未来 1 小时以内）
            value = float(reset)
            now = time.time()
            if now < value < now + 3600:
                until = value + 30  # 加 30 秒余量，避免刚好卡在边界
    except Exception:
        pass
    _API_COOLDOWN_UNTIL = until


def _parse_api_tag(current: str, tag: str) -> Dict[str, Any]:
    """把 API 的 tag 转成与网页通道同构的结果。"""
    match = _API_TAG.match(str(tag or "").strip())
    if not match:
        raise RuntimeError("公开版本号无法识别：{}".format(tag))
    latest = "{}.{}.{}".format(*match.groups())
    newer = _version_tuple(latest) > _version_tuple(current)
    result: Dict[str, Any] = {
        "ok": True,
        "current": current,
        "latest": latest,
        "update_available": newer,
        "notes": "",
        "source": "github",
        # api / web：告诉调用方这次是哪条通道取到的，便于现场判断网络状况
        "channel": "api",
    }
    if newer:
        # 发布页始终用 github.com 拼：即使这里网页不通，用户手动打开也能看说明。
        result["page_url"] = GITHUB_PAGE.format(version=latest)
    return result


def _fetch_release_url() -> str:
    """请求公开仓库的 latest，只取跳转到的版本页地址。

    单独给更长超时 + 一次重试：这条路径实测速度抖动很大（1 秒 ~ 超过 8 秒），
    沿用 API 通道的 8 秒会把“慢”误判成“不可达”。
    """
    last: Optional[Exception] = None
    for attempt in range(2):
        request = urllib.request.Request(
            GITHUB_LATEST,
            headers={"User-Agent": "PrinterAgent-Updater"},
        )
        opener = urllib.request.build_opener(_StopRedirect)
        try:
            with opener.open(request, timeout=_GITHUB_WEB_TIMEOUT) as response:
                return str(response.geturl() or "")
        except _ReleaseRedirect as found:
            return found.url
        except Exception as exc:  # noqa: BLE001 - 抖一次不算失败
            last = exc
            if attempt == 0:
                time.sleep(1.0)
    raise RuntimeError("网页通道请求失败：{}".format(last))


def _parse_release_url(current: str, url: str) -> Dict[str, Any]:
    match = _TAG_URL.match(str(url or "").strip())
    if not match:
        raise RuntimeError("公开版本号无法识别")
    latest = match.group(1)
    newer = _version_tuple(latest) > _version_tuple(current)
    result: Dict[str, Any] = {
        "ok": True,
        "current": current,
        "latest": latest,
        "update_available": newer,
        "notes": "",
        "source": "github",
        "channel": "web",
    }
    # 发布页按版本号拼出。跳转地址对不上这个格式就整次作废。
    if newer:
        result["page_url"] = GITHUB_PAGE.format(version=latest)
    return result


def _remember_release(current: str, result: Dict[str, Any]) -> Dict[str, Any]:
    """成功结果写缓存（按 current + 时间窗），避免启动时反复请求。"""
    if result.get("ok"):
        _release_cache["at"] = time.time()
        _release_cache["current"] = current
        _release_cache["result"] = dict(result)
    return result


def _check_github(current: str) -> Dict[str, Any]:
    """双通道取公开仓库版本：**REST API 优先，网页跳转兜底**。

    两条通道都失败时把各自错误合并抛出，由 check_update() 转成 ok=False。
    这比原来的「单通道失败就整次作废」有用：现场能直接看出是 API 被限流
    还是网页被墙，而不是笼统的“更新检查失败”。
    """
    now = time.time()
    cached = _release_cache.get("result")
    if (
        isinstance(cached, dict)
        and _release_cache.get("current") == current
        and now - float(_release_cache.get("at") or 0) < _RELEASE_CACHE_SECONDS
    ):
        return dict(cached)

    errors: List[str] = []
    # 通道 1：REST API（不依赖 github.com 可达）
    # 冷却期内跳过：撞过 403 后重试只会再吃一次 403，白白拖慢启动。
    if time.time() >= _API_COOLDOWN_UNTIL:
        try:
            return _remember_release(current, _parse_api_tag(current, _fetch_release_api()))
        except Exception as exc:  # noqa: BLE001 - 任何失败都该回退，不该中断检查
            errors.append("接口通道: {}".format(exc))
    else:
        errors.append("接口通道: 限流冷却中，已跳过")

    # 通道 2：网页跳转（原实现；API 不可用时仍有救）
    try:
        return _remember_release(current, _parse_release_url(current, _fetch_release_url()))
    except Exception as exc:  # noqa: BLE001
        errors.append("网页通道: {}".format(exc))

    raise RuntimeError("获取公开版本失败（{}）".format("；".join(errors)))


def _check_manifest(current: str, url: str) -> Dict[str, Any]:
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
        "source": "manifest",
        "manifest": manifest,
    }


# ------------------------------------------------------------------ 公开 API
def check_update() -> Dict[str, Any]:
    """检查是否有新版本。返回结构化结果，永不抛异常到调用方。"""
    try:
        import version as app_version
        current = str(app_version.APP_VERSION)
        url = _manifest_url()
        if url:
            return _check_manifest(current, url)
        return _check_github(current)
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
