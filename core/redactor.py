# -*- coding: utf-8 -*-
"""云端模式下的出网脱敏：把本机标识换成稳定占位符，且可逆。

为什么需要：云端模式下，智能体每一步的工具结果都会原样回灌给模型
（ai/agent.py 的 ReAct 循环）。这些结果里含打印机名、端口名里的 IP、
共享名、主机名——等于把客户网络拓扑持续发给第三方 API。

设计要点（每一条都是踩过的坑）：
1. 只作用于"发给模型的那份"。界面看到的必须仍是原文，否则用户看到一屏
   PRINTER_1 会以为程序坏了。
2. 必须可逆。模型看到 PRINTER_1 后，下一步要调用工具就得把占位符还原成
   真名，否则脱敏直接弄坏功能。
3. 同一会话内占位符稳定：同一个打印机每次都是 PRINTER_1，否则模型无法
   判断"还是不是同一台"。
4. 只在云端模式生效。本地 Ollama 数据不出机器，脱敏只会白白降低可读性。
5. 只脱敏标识类字段。状态、错误码、驱动型号、通道路径这些是模型做判断的
   依据，原样保留——脱敏不能削弱排障能力。

不做的事：不脱敏驱动名（是产品型号，如 HP Universal Printing PCL 6）、
不脱敏 action_id、不脱敏注册表键名——这些既不敏感又是判断依据。
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

# 占位符前缀：加固定前缀是为了让模型一眼认出这是脱敏占位符，
# 不要当成真实值去猜测或编造。
KIND_PREFIX = {
    "ip": "IP",
    "host": "HOST",
    "printer": "PRINTER",
    "share": "SHARE",
    "mac": "MAC",
    "unc": "UNC",
    "name": "NAME",
}

# 结果里属于"本机标识"的字段名（小写比较）。只认这些键，
# 避免把 "status"、"driver" 这类判断依据也脱掉。
SENSITIVE_KEYS = {
    "name": "printer",
    "printername": "printer",
    "printer_name": "printer",
    "sharename": "share",
    "share_name": "share",
    "host": "host",
    "hostname": "host",
    "computer_name": "host",
    "computername": "host",
    "domain": "host",
    "ip": "ip",
    "ipv4": "ip",
    "address": "ip",
    "mac": "mac",
    "macaddress": "mac",
    "unc_path": "unc",
    "path": "unc",
}

# 太短或太泛的词不脱敏：脱了会污染正文，而且本身不含身份信息。
_STOPLIST = {
    "hp", "usb", "tcp", "ip", "lpt", "com", "nul", "any", "none", "null",
    "yes", "no", "true", "false", "ok", "running", "stopped", "disabled",
    "manual", "auto", "normal", "offline", "online", "error", "unknown",
    "spooler", "print", "printer", "port", "driver", "share", "host",
}

# 通用驱动名不脱敏：它们是产品名（如 HP Universal Printing PCL 6），
# 不含本机身份，而且模型要靠驱动名判断兼容性问题。这是判断依据，不是隐私。
_DRIVER_KEYWORDS = (
    "universal printing", "universal print", "pcl", "ps", "postscript",
    "generic", "microsoft", "windows", "driver", "series",
)

_MIN_NAME_LEN = 3

# 不用 \b 做边界：真实数据里 IP 常紧跟在 "IP_" 这类前缀后面（端口名
# 形如 IP_192.168.1.55），\b 在下划线处不成立，会整段漏脱敏。
# 边界只排除数字和点——字母和下划线允许出现在 IP 前面。
_IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
_MAC = re.compile(r"(?<![\w:-])[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}(?![\w:-])")
# UNC 整体匹配：主机段和共享段各自不允许含反斜杠，贪婪到路径结束。
_UNC = re.compile(r"\\\\[^\s\\/:*?\"<>|]+\\[^\s\\/:*?\"<>|]+")
_PLACEHOLDER = re.compile(r"(?:IP|HOST|PRINTER|SHARE|MAC|UNC|NAME)_\d+")

# 自由文本里的本机标识（高置信模式，宁可漏也不误伤）。
# 主机名：必须全大写且含连字符，如 OFFICE-PC01、DESKTOP-A1B2C3。
# 只认"全大写 + 带连字符"，否则会把型号尾段（M427）误判成主机名。
_HOSTNAME_TEXT = re.compile(
    r"(?<![A-Za-z0-9-])[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+(?![A-Za-z0-9-])")
# 型号：品牌 + 型号串，如 "HP LaserJet M427"、"Canon iR-ADV C3525"。
_MODEL_TEXT = re.compile(
    r"(?<![\w-])(?:HP|Canon|Epson|Brother|Xerox|Ricoh|Kyocera|Sharp|Lexmark|Dell|Samsung"
    r"|Konica|柯美|佳能|爱普生|兄弟|联想|奔图|得力)"
    r"(?:\s+[A-Za-z][A-Za-z0-9-]*){0,4}(?:\s+[A-Za-z]*\d[A-Za-z0-9-]*)?(?![A-Za-z0-9-])")


class Redactor:
    """会话级脱敏器：维护占位符 <-> 真值的双向映射。"""

    def __init__(self) -> None:
        self._to_token: Dict[Tuple[str, str], str] = {}
        self._to_value: Dict[str, str] = {}
        self._counter: Dict[str, int] = {}
        # 已登记的字面量：(真值, kind)，按长度倒序，保证 "前台打印机"
        # 不会被 "前台" 抢先替换。
        self._literals: List[Tuple[str, str]] = []

    # ------------------------------------------------------------ 映射维护
    def _token(self, kind: str, value: str) -> str:
        key = (kind, value)
        token = self._to_token.get(key)
        if token is None:
            index = self._counter.get(kind, 0) + 1
            self._counter[kind] = index
            token = "{}_{}".format(KIND_PREFIX.get(kind, "NAME"), index)
            self._to_token[key] = token
            self._to_value[token] = value
            if kind in ("printer", "share", "host", "name") and _worth_masking(value):
                self._literals.append((value, kind))
                self._literals.sort(key=lambda item: len(item[0]), reverse=True)
        return token

    def register(self, kind: str, value: Any) -> None:
        text = str(value or "").strip()
        if text:
            self._token(kind, text)

    def register_from_text(self, text: Any) -> None:
        """从自由文本（用户原话）里提取本机标识。

        结构化结果有键名可认，自由文本没有。这里只认两类高置信模式：
        - 主机名样式：全大写/含连字符的短词，或形如 XXX-PC01 / XXX-PC；
        - 型号样式：品牌名 + 型号串（如 HP LaserJet M427、Canon iR-ADV）。
        宁可漏脱敏，也不做全文猜测——把普通中文词脱成占位符会毁掉排障。
        """
        body = str(text or "")
        if not body:
            return
        # 先收型号再收主机名：型号串更长，先登记它，短片段才不会把长串拆碎。
        for pattern, kind in (
            (_MODEL_TEXT, "printer"),
            (_HOSTNAME_TEXT, "host"),
        ):
            for match in pattern.finditer(body):
                candidate = match.group().strip()
                if not _worth_masking(candidate) or _looks_like_driver(candidate):
                    continue
                # 已被更长的标识包含的片段不再单独登记，
                # 否则 "前台 HP LaserJet M427" 和 "HP LaserJet M427" 会各占一个
                # 占位符，替换时把前者切碎。
                if any(candidate != other and candidate in other
                       for other, _ in self._literals):
                    continue
                self._token(kind, candidate)

    def register_from_result(self, result: Any, _depth: int = 0) -> None:
        """遍历工具结果，按键名收集本机标识。

        只看 SENSITIVE_KEYS 里的键，不做全文猜测——宁可漏脱敏，
        也不能把 "status":"Running" 这种判断依据误伤。
        """
        if _depth > 6:
            return
        if isinstance(result, dict):
            for key, value in result.items():
                kind = SENSITIVE_KEYS.get(str(key).lower())
                if kind and isinstance(value, str):
                    self.register(kind, value)
                else:
                    self.register_from_result(value, _depth + 1)
        elif isinstance(result, (list, tuple)):
            for item in result:
                self.register_from_result(item, _depth + 1)

    # ------------------------------------------------------------ 脱敏 / 还原
    def mask(self, text: Any) -> str:
        """把真名换成占位符。发给模型前调用。"""
        out = str(text or "")
        if not out:
            return out
        # 单趟扫描：已产生的占位符不再二次处理，避免把 IP_1 里的 1 再当数字脱掉
        pieces: List[str] = []
        pos = 0
        for match in _scan(out, self._literals):
            pieces.append(out[pos:match.start])
            pieces.append(self._token(match.kind, match.value))
            pos = match.end
        pieces.append(out[pos:])
        return "".join(pieces)

    def unmask(self, text: Any) -> str:
        """把占位符还原成真值。模型回传的工具参数调用前调用。"""
        out = str(text or "")
        if not out:
            return out

        def _replace(match: "re.Match") -> str:
            return self._to_value.get(match.group(0), match.group(0))

        return _PLACEHOLDER.sub(_replace, out)

    def unmask_args(self, args: Any) -> Any:
        """递归还原工具参数里的占位符。"""
        if isinstance(args, dict):
            return {k: self.unmask_args(v) for k, v in args.items()}
        if isinstance(args, list):
            return [self.unmask_args(v) for v in args]
        if isinstance(args, str):
            return self.unmask(args)
        return args

    def unmask_obj(self, obj: Any) -> Any:
        """还原任意结构（用于展示给用户的模型回复）。"""
        return self.unmask_args(obj)

    def reset(self) -> None:
        """清空映射。换会话时调用，避免旧占位符指向上一段会话的打印机。"""
        self._to_token.clear()
        self._to_value.clear()
        self._counter.clear()
        self._literals = []

    @property
    def size(self) -> int:
        return len(self._to_value)


def _looks_like_driver(value: str) -> bool:
    """通用驱动名不脱敏：模型要靠它判断兼容性，这是判断依据不是隐私。"""
    low = value.lower()
    return any(keyword in low for keyword in _DRIVER_KEYWORDS)


class _Hit:
    __slots__ = ("start", "end", "kind", "value")

    def __init__(self, start: int, end: int, kind: str, value: str) -> None:
        self.start = start
        self.end = end
        self.kind = kind
        self.value = value


def _worth_masking(value: str) -> bool:
    """短词、纯数字、通用技术词不脱敏。"""
    text = value.strip()
    if len(text) < _MIN_NAME_LEN:
        return False
    if text.lower() in _STOPLIST:
        return False
    if text.isdigit():
        return False
    return True


def _scan(text: str, literals: Iterable[Tuple[str, str]]) -> List[_Hit]:
    """找出所有需要脱敏的片段，按位置排序、互不重叠。

    优先级：UNC > MAC > IP > 已登记的字面量。UNC 整体替换，
    否则 host 和 share 会被拆成两个占位符，丢掉"这是一个路径"的结构。
    """
    hits: List[_Hit] = []
    occupied = [False] * (len(text) + 1)

    def _claim(start: int, end: int) -> bool:
        if any(occupied[start:end]):
            return False
        for i in range(start, end):
            occupied[i] = True
        return True

    for pattern, kind in ((_UNC, "unc"), (_MAC, "mac"), (_IPV4, "ip")):
        for match in pattern.finditer(text):
            if _claim(match.start(), match.end()):
                hits.append(_Hit(match.start(), match.end(), kind, match.group()))

    for value, kind in literals:
        start = text.find(value)
        while start != -1:
            end = start + len(value)
            if _claim(start, end):
                hits.append(_Hit(start, end, kind, value))
            start = text.find(value, start + 1)

    hits.sort(key=lambda hit: hit.start)
    return hits


def make(mode: str) -> Optional[Redactor]:
    """云端模式返回脱敏器，其余返回 None（本地模式不需要脱敏）。"""
    if str(mode or "").strip().lower() == "cloud":
        return Redactor()
    return None
