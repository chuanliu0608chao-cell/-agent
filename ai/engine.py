# -*- coding: utf-8 -*-
"""
AI 引擎：云端 OpenAI 兼容 API + 本地 Ollama
密钥只从 config 读取，绝不硬编码。

2026-12-07 重构：
- 云端调用改为 urllib 直连，去掉 PowerShell 子进程依赖；
- 新增 chat(messages, tools=...) 供智能体对话使用，返回统一的 assistant 消息结构；
- analyze() 保持原行为，仍只输出分析文本。
"""
import json
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from config import get_ai_config


class AIEngine:
    def __init__(self, config: Dict[str, Any] | None = None):
        self.config = config or get_ai_config()

    # ------------------------------------------------------------------ 分析
    def analyze(self, diagnosis_data: Any, error_code: str = "",
                experience: Any = None) -> str:
        prompt = self._build_prompt(diagnosis_data, error_code, experience)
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
             temperature: float = 0.3) -> Dict[str, Any]:
        """多轮对话入口。

        返回：{"content": str, "tool_calls": list}
        云端与 Ollama 都使用 OpenAI 风格的 messages。
        """
        if self.config.get("mode") == "cloud":
            return self._chat_cloud(messages, tools, temperature)
        return self._chat_ollama(messages, tools, temperature)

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
            timeout=90,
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
            data = self._post_json(url + "/api/chat", payload, {}, timeout=120)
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
    def test_connection(self) -> Tuple[bool, str]:
        mode = self.config.get("mode", "offline")
        if mode == "cloud":
            if not self.config.get("api_key"):
                return False, "未配置 API Key"
            base = str(self.config.get("base_url") or "").rstrip("/")
            try:
                req = urllib.request.Request(
                    base + "/models",
                    headers={"Authorization": "Bearer " + str(self.config["api_key"])},
                    method="GET",
                )
                with urllib.request.urlopen(req, timeout=15) as resp:
                    json.loads(resp.read().decode("utf-8"))
                return True, "云端 API 连接成功"
            except Exception as exc:
                return False, "云端 API 连接失败：{}".format(exc)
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
                   timeout: int = 60) -> Dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        head = {"Content-Type": "application/json; charset=utf-8"}
        if headers:
            head.update(headers)

        import ssl as _ssl
        import time as _time

        raw = ""
        for attempt in range(3):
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
                if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                    _time.sleep(1.5 * (attempt + 1))
                    continue
                raise RuntimeError("HTTP {}：{}".format(exc.code, detail or exc.reason))
            except (urllib.error.URLError, _ssl.SSLError, ConnectionError, TimeoutError) as exc:
                # SSL UNEXPECTED_EOF / 连接重置等网络抖动：短暂退避后重试
                if attempt < 2:
                    _time.sleep(1.5 * (attempt + 1))
                    continue
                reason = getattr(exc, "reason", exc)
                raise RuntimeError("网络/TLS 连接失败（已自动重试 3 次，请检查网络/代理或稍后重试）：{}".format(reason))
        try:
            return json.loads(raw)
        except Exception:
            raise RuntimeError("返回内容不是 JSON：{}".format(raw[:300]))
