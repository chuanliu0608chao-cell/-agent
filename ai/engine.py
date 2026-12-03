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
from typing import Dict, Any, Tuple

from config import get_ai_config


class AIEngine:
    def __init__(self, config: Dict[str, Any] | None = None):
        self.config = config or get_ai_config()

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

    def _call_cloud_api(self, prompt: str) -> str:
        if not self.config.get("api_key"):
            return "错误：未配置 API Key，请先在「AI 设置」中填写。"

        body = json.dumps({
            "model": self.config.get("model", "agnes-2.5-flash"),
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3
        }, ensure_ascii=False)

        tmp_dir = tempfile.gettempdir()
        body_file = os.path.join(tmp_dir, "printer_ai_body.json")
        out_file = os.path.join(tmp_dir, "printer_ai_result.txt")
        err_file = os.path.join(tmp_dir, "printer_ai_error.txt")

        with open(body_file, "w", encoding="utf-8") as f:
            f.write(body)

        url = self.config.get("base_url", "").rstrip("/") + "/chat/completions"
        api_key = self.config["api_key"]

        ps_script = f'''
$headers = @{{ "Authorization" = "Bearer {api_key}"; "Content-Type" = "application/json; charset=utf-8" }}
$bodyBytes = [System.IO.File]::ReadAllBytes("{body_file}")
try {{
    $resp = Invoke-WebRequest -Uri "{url}" -Headers $headers -Method Post -Body $bodyBytes -TimeoutSec 60 -UseBasicParsing
    $json = [System.Text.Encoding]::UTF8.GetString($resp.RawContentStream.ToArray()) | ConvertFrom-Json
    $content = $json.choices[0].message.content
    $utf8NoBom = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::WriteAllText("{out_file}", $content, $utf8NoBom)
}} catch {{
    $utf8NoBom = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::WriteAllText("{err_file}", "ERROR: $_", $utf8NoBom)
}}
'''
        try:
            for f in (out_file, err_file):
                if os.path.exists(f):
                    os.remove(f)
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                capture_output=True, timeout=90, creationflags=0x08000000
            )
            if os.path.exists(out_file):
                with open(out_file, "r", encoding="utf-8") as f:
                    return f.read().strip()
            if os.path.exists(err_file):
                with open(err_file, "r", encoding="utf-8") as f:
                    return f"API 调用失败：{f.read().strip()[6:]}"
            return "API 调用失败：无返回结果"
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
            api_key = self.config["api_key"]
            ps = f'''
try {{
    $resp = Invoke-RestMethod -Uri "{url}" -Headers @{{ "Authorization" = "Bearer {api_key}" }} -TimeoutSec 15
    "OK"
}} catch {{
    "ERROR: $_"
}}
'''
            try:
                r = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps],
                    capture_output=True, text=True, timeout=20, creationflags=0x08000000
                )
                out = (r.stdout or "").strip()
                if out.startswith("OK"):
                    return True, "云端 API 连接成功"
                return False, out or "连接失败"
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
