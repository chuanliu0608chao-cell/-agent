# -*- coding: utf-8 -*-
"""
AI 引擎：云端 OpenAI 兼容 API + 本地 Ollama
密钥只从 config 读取，绝不硬编码。

2026-12-07 重构：
- 云端调用改为 urllib 直连，去掉 PowerShell 子进程依赖；
- 新增 chat(messages, tools=...) 供智能体对话使用，返回统一的 assistant 消息结构；
- analyze() 保持原行为，仍只输出分析文本。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from config import get_ai_config


class AIEngine:
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or get_ai_config()
        # 可调参数（设置页 → AI 引擎 → 运行参数）。缺省值与改造前的硬编码
        # 完全一致，因此没配过 tuning 的机器行为不变。
        tuning = self.config.get("tuning")
        tuning = tuning if isinstance(tuning, dict) else {}

        def _num(key: str, default, low, high, cast=float):
            try:
                value = cast(tuning.get(key, default))
            except (TypeError, ValueError):
                return default
            return max(low, min(high, value))

        self.temperature: float = _num("temperature", 0.3, 0.0, 1.5)
        self.request_timeout: int = _num("request_timeout", 90, 10, 300, int)
        self.max_retries: int = _num("max_retries", 2, 0, 5, int)
        self.context_messages: int = _num("context_messages", 24, 4, 64, int)
        self.fallback: str = str(tuning.get("fallback") or "stop")

    # ------------------------------------------------------------------ 分析
    def analyze(self, diagnosis_data: Any, error_code: str = "",
                experience: Any = None) -> str:
        prompt = self._build_prompt(diagnosis_data, error_code, experience)
        if self.config.get("mode") == "desk":
            return "当前是本机单机，不调用模型。请在对话里说明现象，程序会直接查本机。"
        if self.config.get("mode") == "cloud":
            return self._call_cloud_api(prompt)
        return self._call_ollama(prompt)

    def _build_prompt(self, data: Any, error_code: str = "",
                      experience: Any = None) -> str:
        # 兼容 DiagnosisData 对象或 dict
        if hasattr(data, "to_dict"):
            raw = data.to_dict()
        elif isinstance(data, dict):
            raw = data
        else:
            raw = {}

        key_evidence = {
            "system": raw.get("system", {}),
            "spooler": raw.get("spooler", {}),
            "printers_count": len(raw.get("printers", [])),
            "network": raw.get("network", {}),
            "firewall": raw.get("firewall", {}),
            "registry": raw.get("registry", {}),
            "smb": raw.get("smb", {}),
            "layers": [
                {"name": getattr(l, "name", l.get("name") if isinstance(l, dict) else str(l)),
                 "verdict": getattr(l, "verdict", l.get("verdict") if isinstance(l, dict) else ""),
                 "detail": getattr(l, "detail", l.get("detail") if isinstance(l, dict) else "")}
                for l in raw.get("layers", [])
            ],
        }

        experience_rows = []
        if isinstance(experience, (list, tuple)):
            for case in experience[:5]:
                if not isinstance(case, dict):
                    continue
                actions = []
                for action in case.get("actions") or []:
                    if isinstance(action, dict):
                        actions.append({
                            "id": action.get("id"),
                            "name": action.get("name"),
                            "ok": action.get("ok"),
                            "state": action.get("state"),
                        })
                experience_rows.append({
                    "symptom": case.get("symptom"),
                    "error_code": case.get("error_code"),
                    "printer": case.get("printer"),
                    "root_cause": case.get("root_cause"),
                    "resolution_note": case.get("resolution_note"),
                    "status": case.get("status"),
                    "actions": actions,
                    "helpful": case.get("helpful"),
                    "confidence": case.get("confidence"),
                })
        experience_block = ""
        if experience_rows:
            experience_block = (
                "\n## 本机历史相似案例（自学习经验，仅供参考）\n"
                "```json\n{}\n```\n"
                "请优先验证历史案例中的低风险处置；若与当前证据冲突，以当前诊断证据为准。\n"
            ).format(json.dumps(experience_rows, ensure_ascii=False, indent=2))

        return f"""你是一位资深 Windows 打印排障工程师。请根据以下诊断证据，分析问题根因并给出建议。

## 诊断证据
```json
{json.dumps(key_evidence, ensure_ascii=False, indent=2)}
```

## 用户报告的错误码
{error_code if error_code else "（用户未提供）"}
{experience_block}
## 请输出以下内容（用中文）：
1. **最可能的根因**（按可能性排序，列出 2-3 个假设）
2. **关键证据支撑**（每个假设引用上面的证据）
3. **建议修复步骤**（按风险从低到高排序，标注风险级别）
4. **需要进一步确认的信息**

注意：
- 不要给出具体的注册表修改命令，只说方向
- 高风险动作（RPC降级、SMB签名放宽等）要明确标注
- 优先建议低风险的排查和修复动作
"""

    # ------------------------------------------------------------------ 对话
    def chat(self, messages: List[Dict[str, Any]],
             tools: Optional[List[Dict[str, Any]]] = None,
             temperature: Optional[float] = None) -> Dict[str, Any]:
        """多轮对话入口。

        返回：{"content": str, "tool_calls": list}
        云端与 Ollama 都使用 OpenAI 风格的 messages。
        temperature 缺省时用设置页里配的值（默认 0.3，与改造前一致）。
        """
        temp = self.temperature if temperature is None else temperature
        if self.config.get("mode") == "desk":
            raise RuntimeError("本机单机不调用模型")
        if self.config.get("mode") == "cloud":
            return self._chat_cloud(messages, tools, temp)
        return self._chat_ollama(messages, tools, temp)

    def _chat_cloud(self, messages, tools, temperature) -> Dict[str, Any]:
        if not self.config.get("api_key"):
            raise RuntimeError("云端模式未配置 API Key，请先在「系统设置」中填写")
        base = str(self.config.get("base_url") or "").rstrip("/")
        if not base:
            raise RuntimeError("云端 Base URL 未配置")
        payload: Dict[str, Any] = {
            "model": self.config.get("model") or "agnes-2.5-flash",
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        data = self._post_json(
            base + "/chat/completions",
            payload,
            {"Authorization": "Bearer " + str(self.config["api_key"])},
            timeout=self.request_timeout,
            retries=self.max_retries,
        )
        choices = data.get("choices") or []
        msg = (choices[0] or {}).get("message") if choices else {}
        msg = msg or {}
        return {
            "content": msg.get("content") or "",
            "tool_calls": msg.get("tool_calls") or [],
        }

    def _chat_ollama(self, messages, tools, temperature) -> Dict[str, Any]:
        url = str(self.config.get("ollama_url") or "http://localhost:11434").rstrip("/")
        payload: Dict[str, Any] = {
            "model": self.config.get("ollama_model") or "llama3.2",
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if tools:
            payload["tools"] = tools
        try:
            data = self._post_json(url + "/api/chat", payload, {},
                                   timeout=self.request_timeout,
                                   retries=self.max_retries)
        except urllib.error.URLError as exc:
            raise RuntimeError(
                "本地 Ollama 未运行或地址不可达（{}）。请先执行 ollama serve，"
                "或在系统设置切换到云端 API。".format(exc))
        msg = data.get("message") or {}
        return {
            "content": msg.get("content") or "",
            "tool_calls": msg.get("tool_calls") or [],
        }

    # ------------------------------------------------------------------ 兼容旧接口
    def _call_cloud_api(self, prompt: str) -> str:
        if not self.config.get("api_key"):
            return "错误：未配置 API Key，请先在「AI 设置」中填写。"
        try:
            reply = self._chat_cloud(
                [{"role": "user", "content": prompt}], None, 0.3)
            text = (reply.get("content") or "").strip()
            return text or "API 调用失败：无返回内容"
        except Exception as exc:
            return "API 调用失败：{}".format(exc)

    def _call_ollama(self, prompt: str) -> str:
        url = str(self.config.get("ollama_url") or "http://localhost:11434").rstrip("/")
        body = {
            "model": self.config.get("ollama_model", "llama3.2"),
            "prompt": prompt,
            "stream": False,
        }
        try:
            data = self._post_json(url + "/api/generate", body, {}, timeout=90)
            return data.get("response", "（无返回内容）")
        except urllib.error.URLError:
            return "本地 Ollama 未运行。请先启动 Ollama（ollama serve），或切换到云端 API 模式。"
        except Exception as e:
            return "Ollama 调用失败：{}".format(e)

    # ------------------------------------------------------------------ 连接测试
    @staticmethod
    def list_models(base_url: str, api_key: str, timeout: int = 15) -> List[str]:
        """列出服务端可用模型 id。注意：部分网关的 /models 只校验请求头是否存在，
        任何非空密钥都返回 200，因此不能用它判断密钥是否有效。"""
        req = urllib.request.Request(
            base_url.rstrip("/") + "/models",
            headers={"Authorization": "Bearer " + api_key},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [str(m.get("id") or "") for m in (data.get("data") or []) if m.get("id")]

    def test_connection(self) -> Tuple[bool, str]:
        mode = self.config.get("mode", "offline")
        if mode == "desk":
            return True, "本机单机可用，不需要 API Key，也不需要 Ollama"
        if mode == "cloud":
            key = str(self.config.get("api_key") or "").strip()
            if not key:
                return False, "未配置 API Key"
            base = str(self.config.get("base_url") or "").rstrip("/")
            model = str(self.config.get("model") or "agnes-2.5-flash").strip()
            if not base:
                return False, "云端 Base URL 未配置"

            # 1) 先看模型清单：模型名写错时给出可用列表，比直接对话报错更好排查
            try:
                models = self.list_models(base, key)
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 403):
                    return False, "云端 API 鉴权失败（HTTP {}）：API Key 无效或已过期".format(exc.code)
                return False, "云端 API 连接失败（HTTP {}）：{}".format(exc.code, exc.reason)
            except Exception as exc:
                reason = getattr(exc, "reason", exc)
                return False, "云端 API 连接失败（网络/TLS）：{}".format(reason)
            if models and model not in models:
                return False, "模型名不存在：{}。该账号可用模型：{}".format(
                    model, "、".join(models[:12]))

            # 2) 真实发一次最小对话。密钥错误时 /models 仍会返回 200，
            #    只有真正对话才会暴露 401，因此这一步不能省。
            try:
                data = self._post_json(
                    base + "/chat/completions",
                    {
                        "model": model,
                        "messages": [{"role": "user", "content": "ping"}],
                        "max_tokens": 8,
                        "temperature": 0,
                    },
                    {"Authorization": "Bearer " + key},
                    timeout=30,
                )
            except RuntimeError as exc:
                text = str(exc)
                if "401" in text or "403" in text:
                    return False, "API Key 无效或已过期（{}）".format(text[:160])
                return False, "云端 API 调用失败：{}".format(text[:160])
            except Exception as exc:
                return False, "云端 API 调用失败：{}".format(str(exc)[:160])

            choices = data.get("choices") or []
            msg = (choices[0] or {}).get("message") if choices else {}
            content = str((msg or {}).get("content") or "")
            if not choices:
                return False, "云端返回结构异常：{}".format(
                    json.dumps(data, ensure_ascii=False)[:160])
            return True, "云端 API 连接成功（模型 {}，回复 {} 字）".format(model, len(content))
        url = str(self.config.get("ollama_url") or "http://localhost:11434").rstrip("/")
        try:
            with urllib.request.urlopen(url + "/api/tags", timeout=5) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name", "") for m in result.get("models", [])]
            return True, "Ollama 连接正常，已安装模型：{}".format(
                ", ".join(models) if models else "无")
        except Exception as e:
            return False, "Ollama 连接失败：{}".format(e)

    # ------------------------------------------------------------------ HTTP
    @staticmethod
    def _post_json(url: str, payload: Dict[str, Any],
                   headers: Optional[Dict[str, str]] = None,
                   timeout: int = 60,
                   retries: int = 2) -> Dict[str, Any]:
        """POST 并解析 JSON。

        retries 是“重试次数”（不含首次），由设置页的 max_retries 传入；
        改造前这里写死 2，因此不传时行为不变。
        """
        attempt_count = max(0, int(retries))
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        head = {"Content-Type": "application/json; charset=utf-8"}
        if headers:
            head.update(headers)

        import ssl as _ssl
        import time as _time

        raw = ""
        for attempt in range(attempt_count + 1):
            req = urllib.request.Request(url, data=body, headers=head, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                break
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", errors="replace")[:400]
                except Exception:
                    pass
                # 4xx 多为配置/鉴权问题不重试；429/5xx 属临时问题可重试
                if exc.code in (429, 500, 502, 503, 504) and attempt < attempt_count:
                    _time.sleep(1.5 * (attempt + 1))
                    continue
                raise RuntimeError("HTTP {}：{}".format(exc.code, detail or exc.reason))
            except (urllib.error.URLError, _ssl.SSLError, ConnectionError, TimeoutError) as exc:
                # SSL UNEXPECTED_EOF / 连接重置等网络抖动：短暂退避后重试
                if attempt < attempt_count:
                    _time.sleep(1.5 * (attempt + 1))
                    continue
                reason = getattr(exc, "reason", exc)
                raise RuntimeError(
                    "网络/TLS 连接失败（已重试 {} 次，请检查网络/代理或稍后重试）：{}"
                    .format(attempt_count, reason))
        try:
            return json.loads(raw)
        except Exception:
            raise RuntimeError("返回内容不是 JSON：{}".format(raw[:300]))
