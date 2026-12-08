# -*- coding: utf-8 -*-
"""
AI 引擎：云端 OpenAI 兼容 API + 本地 Ollama
密钥只从 config 读取，绝不硬编码
"""
import json
import os
import tempfile
import subprocess
import urllib.request
import urllib.error
from typing import Dict, Any, List, Optional, Tuple

from config import get_ai_config


class AIEngine:
    def __init__(self, config: Dict[str, Any] | None = None):
        self.config = config or get_ai_config()

    def analyze(self, diagnosis_data: Any, error_code: str = "") -> str:
        """只读顾问模式：输入诊断数据，输出纯文本建议。"""
        prompt = self._build_prompt(diagnosis_data, error_code)
        messages = [{"role": "user", "content": prompt}]
        result = self.chat(messages)
        return result.get("content") or "（模型未返回内容）"

    def chat(self, messages: List[Dict[str, Any]],
             tools: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """Agent 模式：多轮对话 + tool calling。

        返回：{"content": str, "tool_calls": [...]} （tool_calls 可能为空列表）
        """
        if self.config.get("mode") == "cloud":
            return self._call_cloud_chat(messages, tools)
        return self._call_ollama_chat(messages, tools)

    def _build_prompt(self, data: Any, error_code: str = "") -> str:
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

        return f"""你是一位资深 Windows 打印排障工程师。请根据以下诊断证据，分析问题根因并给出建议。

## 诊断证据
```json
{json.dumps(key_evidence, ensure_ascii=False, indent=2)}
```

## 用户报告的错误码
{error_code if error_code else "（用户未提供）"}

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

    # ---------------------------------------------------------------- HTTP 基础
    def _post_json(self, body: Dict[str, Any], timeout: int = 120) -> Tuple[Optional[Dict[str, Any]], str]:
        """向 OpenAI 兼容接口 POST，返回 (json, error_text)。不依赖 PowerShell 子进程。"""
        url = self.config.get("base_url", "").rstrip("/") + "/chat/completions"
        api_key = self.config.get("api_key", "")
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Authorization": "Bearer " + api_key,
                "Content-Type": "application/json; charset=utf-8",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
            return json.loads(raw), ""
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", "replace")
            except Exception:
                detail = ""
            return None, "HTTP {} {} {}".format(exc.code, exc.reason, detail[:500]).strip()
        except urllib.error.URLError as exc:
            return None, "网络连接失败：{}".format(getattr(exc, "reason", exc))
        except Exception as exc:
            return None, "{}: {}".format(type(exc).__name__, exc)

    def _call_cloud_api(self, prompt: str) -> str:
        if not self.config.get("api_key"):
            return "错误：未配置 API Key，请先在「AI 设置」中填写。"

        body = {
            "model": self.config.get("model", "agnes-2.5-flash"),
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
        }
        data, err = self._post_json(body, timeout=90)
        if err:
            return f"API 调用失败：{err}"
        try:
            return (data.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
        except Exception as exc:
            return f"解析响应失败：{exc}"

    def _call_ollama(self, prompt: str) -> str:
        url = self.config.get("ollama_url", "http://localhost:11434").rstrip("/") + "/api/generate"
        body = {
            "model": self.config.get("ollama_model", "llama3.2"),
            "prompt": prompt,
            "stream": False
        }
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                return result.get("response", "（无返回内容）")
        except urllib.error.URLError:
            return "本地 Ollama 未运行。请先启动 Ollama（ollama serve），或切换到云端 API 模式。"
        except Exception as e:
            return f"Ollama 调用失败：{e}"

    def test_connection(self) -> Tuple[bool, str]:
        mode = self.config.get("mode", "offline")
        if mode == "cloud":
            if not self.config.get("api_key"):
                return False, "未配置 API Key"
            url = self.config.get("base_url", "").rstrip("/") + "/models"
            req = urllib.request.Request(
                url,
                headers={"Authorization": "Bearer " + self.config["api_key"],
                         "Accept": "application/json"},
                method="GET",
            )
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    raw = resp.read().decode("utf-8", "replace")
                try:
                    data = json.loads(raw)
                    models = [m.get("id", "") for m in data.get("data", []) if isinstance(m, dict)]
                except Exception:
                    models = []
                suffix = "，可用模型：" + ", ".join(models[:5]) if models else ""
                return True, "云端 API 连接成功" + suffix
            except urllib.error.HTTPError as exc:
                return False, "HTTP {} {}（请检查 API Key / base_url）".format(exc.code, exc.reason)
            except Exception as exc:
                return False, "连接失败：{}".format(exc)
        else:
            url = self.config.get("ollama_url", "http://localhost:11434").rstrip("/") + "/api/tags"
            try:
                with urllib.request.urlopen(url, timeout=5) as resp:
                    result = json.loads(resp.read().decode("utf-8"))
                    models = [m.get("name", "") for m in result.get("models", [])]
                    return True, f"Ollama 连接正常，已安装模型：{', '.join(models) if models else '无'}"
            except Exception as e:
                return False, f"Ollama 连接失败：{e}"

    # ---------------------------------------------------------------- Agent chat（tool calling）
    def _call_cloud_chat(self, messages, tools) -> Dict[str, Any]:
        if not self.config.get("api_key"):
            return {"content": "错误：未配置 API Key。", "tool_calls": []}

        body: Dict[str, Any] = {
            "model": self.config.get("model", "agnes-2.5-flash"),
            "messages": messages,
            "temperature": 0.3,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"

        data, err = self._post_json(body, timeout=120)
        if err:
            return {"content": "云端 API 调用失败：{}".format(err), "tool_calls": []}

        try:
            choice = data.get("choices", [{}])[0].get("message", {})
            content = choice.get("content") or ""
            tool_calls = choice.get("tool_calls") or []
            return {"content": content, "tool_calls": tool_calls}
        except Exception as exc:
            return {"content": f"解析响应失败：{exc}", "tool_calls": []}

    def _call_ollama_chat(self, messages, tools) -> Dict[str, Any]:
        url = self.config.get("ollama_url", "http://localhost:11434").rstrip("/") + "/api/chat"
        body: Dict[str, Any] = {
            "model": self.config.get("ollama_model", "llama3.2"),
            "messages": messages,
            "stream": False,
        }
        if tools:
            body["tools"] = tools
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=120) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            msg = result.get("message", {})
            content = msg.get("content") or ""
            tool_calls = msg.get("tool_calls") or []
            return {"content": content, "tool_calls": tool_calls}
        except urllib.error.URLError:
            return {"content": "本地 Ollama 未运行。请先启动 ollama serve，或切换到云端 API 模式。",
                    "tool_calls": []}
        except Exception as e:
            return {"content": f"Ollama 调用失败：{e}", "tool_calls": []}
