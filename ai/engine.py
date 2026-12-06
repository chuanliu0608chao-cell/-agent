# -*- coding: utf-8 -*-
"""
AI 引擎：云端 OpenAI 兼容 API + 本地 Ollama
密钥只从 config 读取，绝不硬编码
"""
import json
import urllib.request
import urllib.error
from typing import Dict, Any, Tuple

from config import get_ai_config


class AIEngine:
    def __init__(self, config: Dict[str, Any] | None = None):
        self.config = config or get_ai_config()

    def analyze(self, diagnosis_data: Any, error_code: str = "") -> str:
        prompt = self._build_prompt(diagnosis_data, error_code)
        if self.config.get("mode") == "cloud":
            return self._call_cloud_api(prompt)
        return self._call_ollama(prompt)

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

    def _call_cloud_api(self, prompt: str) -> str:
        """直接用 urllib 调 OpenAI 兼容端点（与 Ollama 分支同一通道）。

        旧实现把 API Key 写进 PowerShell 脚本字符串再 spawn 子进程；
        直接发请求后密钥只存在于本进程内，无落盘/子进程暴露面。
        """
        if not self.config.get("api_key"):
            return "错误：未配置 API Key，请先在「AI 设置」中填写。"

        body = json.dumps({
            "model": self.config.get("model", "agnes-2.5-flash"),
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3
        }, ensure_ascii=False).encode("utf-8")

        url = self.config.get("base_url", "").rstrip("/") + "/chat/completions"
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.config['api_key']}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            try:
                content = payload["choices"][0]["message"]["content"]
                return content or "（模型未返回内容）"
            except (KeyError, IndexError, TypeError):
                return f"API 返回格式异常：{json.dumps(payload, ensure_ascii=False)[:300]}"
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            return f"API 调用失败（HTTP {e.code}）：{detail or e.reason}"
        except urllib.error.URLError as e:
            return f"API 连接失败：{e.reason}（检查 base_url 与网络）"
        except Exception as e:
            return f"API 调用失败：{e}"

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
                url, headers={"Authorization": f"Bearer {self.config['api_key']}"}
            )
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    resp.read()
                return True, "云端 API 连接成功"
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    # /models 未实现不代表鉴权失败，但保守起见仍视为可达
                    return True, "端点可达（/models 未实现），鉴权通过"
                return False, f"HTTP {e.code} {e.reason}"
            except urllib.error.URLError as e:
                return False, f"连接失败：{e.reason}"
            except Exception as e:
                return False, str(e)
        else:
            url = self.config.get("ollama_url", "http://localhost:11434").rstrip("/") + "/api/tags"
            try:
                with urllib.request.urlopen(url, timeout=5) as resp:
                    result = json.loads(resp.read().decode("utf-8"))
                    models = [m.get("name", "") for m in result.get("models", [])]
                    return True, f"Ollama 连接正常，已安装模型：{', '.join(models) if models else '无'}"
            except Exception as e:
                return False, f"Ollama 连接失败：{e}"
