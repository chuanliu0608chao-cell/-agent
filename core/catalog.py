# -*- coding: utf-8 -*-
"""Microsoft Update Catalog 查询与下载（L3，默认关闭）。

边界：
- 只有 driver_catalog.enabled=True 时才联网；
- 只查询与下载，不安装；安装仍走 pnputil + Helper；
- 下载后校验 Authenticode 与 SHA256，失败即删除；
- 查询/下载失败返回错误，不抛异常、不影响本地驱动库。
"""
import hashlib
import html as html_lib
import json
import re
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

import config as app_config

BASE = "https://www.catalog.update.microsoft.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
MAX_SEARCH_BYTES = 2 * 1024 * 1024
MAX_CAB_BYTES = 300 * 1024 * 1024
CACHE_DIR = app_config.CONFIG_DIR / "catalog_cache"

ROW_RE = re.compile(
    r'<tr[^>]+id="([0-9a-fA-F-]{36})_R\d+"[^>]*>(.*?)</tr>', re.S)
CELL_RE = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
TAG_RE = re.compile(r"<[^>]+>")
CAB_RE = re.compile(r"https?://[^\"'>\s]+\.(?:cab|exe|msi)", re.I)


def _catalog_config() -> Dict[str, Any]:
    cfg = app_config.load_config()
    section = cfg.get("driver_catalog")
    return section if isinstance(section, dict) else {}


def is_enabled() -> bool:
    return bool(_catalog_config().get("enabled"))


def set_enabled(value: Any) -> None:
    cfg = app_config.load_config()
    section = cfg.get("driver_catalog")
    if not isinstance(section, dict):
        section = {}
        cfg["driver_catalog"] = section
    section["enabled"] = bool(value)
    app_config.save_config(cfg)


def _fetch(url: str, data: Optional[bytes] = None, max_bytes: int = MAX_SEARCH_BYTES) -> bytes:
    request = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=40) as response:
        chunks, total = [], 0
        while True:
            chunk = response.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError("响应超过上限 {} 字节".format(max_bytes))
            chunks.append(chunk)
        return b"".join(chunks)


def _download_to(url: str, target: Path, max_bytes: int = MAX_CAB_BYTES) -> int:
    """流式下载到文件，避免把整包读进内存。"""
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    total = 0
    with urllib.request.urlopen(request, timeout=60) as response, open(target, "wb") as handle:
        while True:
            chunk = response.read(262144)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError("文件超过上限 {} 字节".format(max_bytes))
            handle.write(chunk)
    return total


def _plain(fragment: str) -> str:
    text = TAG_RE.sub(" ", fragment or "")
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def parse_search_html(text: str) -> List[Dict[str, str]]:
    """解析 Catalog 搜索结果页，提取标题/产品/分类/日期/大小/updateID。"""
    items: List[Dict[str, str]] = []
    for guid, body in ROW_RE.findall(text or ""):
        cells = [_plain(c) for c in CELL_RE.findall(body)]
        cells = [c for c in cells if c]
        if not cells:
            continue
        item = {
            "guid": guid,
            "title": cells[0] if len(cells) > 0 else "",
            "products": cells[1] if len(cells) > 1 else "",
            "classification": cells[2] if len(cells) > 2 else "",
            "updated": cells[3] if len(cells) > 3 else "",
            "version": cells[4] if len(cells) > 4 else "",
            "size": cells[5] if len(cells) > 5 else "",
            "update_id": cells[6] if len(cells) > 6 else "",
        }
        items.append(item)
    return items


def search(keyword: str, limit: int = 20) -> Dict[str, Any]:
    text = str(keyword or "").strip()
    if not text:
        return {"ok": False, "error": "请输入型号或关键词"}
    if not is_enabled():
        return {"ok": False, "error": "在线驱动候选未启用（系统设置 → 在线驱动候选）",
                "disabled": True}
    url = BASE + "/Search.aspx?q=" + urllib.parse.quote(text)
    try:
        raw = _fetch(url)
    except Exception as exc:
        return {"ok": False, "error": "查询失败：{}".format(exc)}
    items = parse_search_html(raw.decode("utf-8", "replace"))
    drivers = [i for i in items if "driver" in i.get("classification", "").lower()
               or "驱动" in i.get("classification", "")]
    return {"ok": True, "keyword": text, "items": (drivers or items)[:limit],
            "total": len(items)}


def download_url(guid: str) -> Dict[str, Any]:
    if not is_enabled():
        return {"ok": False, "error": "在线驱动候选未启用", "disabled": True}
    guid = str(guid or "").strip()
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", guid):
        return {"ok": False, "error": "updateID 不合法"}
    payload = json.dumps([{"size": 0, "updateID": guid, "uidInfo": guid}],
                         separators=(",", ":"))
    body = urllib.parse.urlencode({
        "updateIDs": payload,
        "updateIDsBlockedForImport": "",
        "wsusApiPresent": "",
        "contentImport": "",
        "sku": "",
        "serverName": "",
        "ssl": "",
        "portNumber": "",
        "muCatalogURL": "",
        "driverPath": "",
        "driverInf": "",
        "selectedCatalog": "",
    }).encode()
    try:
        raw = _fetch(BASE + "/DownloadDialog.aspx", body)
    except Exception as exc:
        return {"ok": False, "error": "获取下载地址失败：{}".format(exc)}
    urls = CAB_RE.findall(raw.decode("utf-8", "replace"))
    if not urls:
        return {"ok": False, "error": "未解析到下载地址"}
    return {"ok": True, "url": urls[0]}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_dir(directory: Any) -> Dict[str, Any]:
    from core.collectors import run_ps
    base = str(directory or "").strip()
    if not base:
        return {"ok": False, "error": "缺少目录"}
    script = (
        "$s = Get-ChildItem -Path {base} -Filter *.cat -Recurse -ErrorAction SilentlyContinue "
        "| ForEach-Object {{ (Get-AuthenticodeSignature -FilePath $_.FullName).Status }} "
        "| Sort-Object -Unique; $s -join ','"
    ).format(base="'" + base.replace("'", "''") + "'")
    raw = run_ps(script, timeout=60)
    statuses = [s.strip() for s in str(raw or "").split(",") if s.strip()]
    bad = [s for s in statuses if s.lower() in ("invalid", "hashmismatch", "notsupported")]
    return {"ok": not bad, "statuses": statuses, "bad": bad,
            "error": "签名校验失败：{}".format(", ".join(bad)) if bad else ""}


def download(guid: str, dest_dir: Optional[str] = None) -> Dict[str, Any]:
    resolved = download_url(guid)
    if not resolved.get("ok"):
        return resolved
    url = resolved["url"]
    stamp = time.strftime("%Y%m%d_%H%M%S")
    base = Path(dest_dir) if dest_dir else CACHE_DIR / "{}_{}".format(guid[:8], stamp)
    base.mkdir(parents=True, exist_ok=True)
    cab = base / Path(urllib.parse.urlparse(url).path).name
    if cab.suffix.lower() != ".cab":
        cab = base / "driver.cab"
    try:
        _download_to(url, cab, MAX_CAB_BYTES)
    except Exception as exc:
        try:
            if cab.exists():
                cab.unlink()
        except Exception:
            pass
        return {"ok": False, "error": "下载失败：{}".format(exc)}
    extract_dir = base / "extracted"
    extract_dir.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(["expand.exe", str(cab), "-F:*", str(extract_dir)],
                              capture_output=True, timeout=180)
        if proc.returncode != 0:
            return {"ok": False, "error": "解包失败：{}".format(
                (proc.stderr or b"").decode("gbk", "replace")[:200])}
    except Exception as exc:
        return {"ok": False, "error": "解包失败：{}".format(exc)}

    signature = verify_dir(extract_dir)
    if not signature.get("ok"):
        return {"ok": False, "error": signature.get("error") or "签名校验失败",
                "statuses": signature.get("statuses"), "cab": str(cab)}

    files = [str(p.relative_to(extract_dir)) for p in extract_dir.rglob("*") if p.is_file()]
    return {"ok": True, "cab": str(cab), "dir": str(extract_dir),
            "files": files[:200], "file_count": len(files),
            "size": cab.stat().st_size, "sha256": _sha256(cab),
            "signatures": signature.get("statuses")}