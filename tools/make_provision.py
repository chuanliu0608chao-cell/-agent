# -*- coding: utf-8 -*-
"""生成随包分发的预置配置 provision.json（模型配置 + 超级管理员口令）。

用法（在仓库根目录执行）：

    # 交互式，key 与口令都不回显、不进命令行历史
    python tools/make_provision.py

    # 或从环境变量读（CI / 自动化）
    set PRINTER_AGENT_API_KEY=...
    set PRINTER_AGENT_ADMIN_PW=...
    python tools/make_provision.py --non-interactive

API 地址 / 模型默认取你本机 config.json 里已经配好的值，不写死任何地址；
也可以用 --base-url / --model 显式指定。

生成后 build.ps1 会自动把 provision.json 打进 exe（app_web.spec 已声明）。

安全提醒（务必读完）：
1. 预置 key 只是混淆，不是加密。拿到 exe 的人花时间一定能还原出来。
   请用可随时吊销、有额度上限的 key，不要用主账号 key。
2. provision.json 含可还原的 key，**不要提交到 git**（.gitignore 已忽略）。
3. 想换 key：重新跑本脚本 + 重新打包。对方机器上的旧 key 不会被带过去，
   因为预置 key 不写进对方的 config.json。
4. 口令只存 PBKDF2 哈希；忘了只能重新生成 provision.json 并重新打包。
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import provision  # noqa: E402

OUTPUT = ROOT / provision.PROVISION_NAME


def _ask(prompt: str, default: str = "", secret: bool = False) -> str:
    if secret:
        value = getpass.getpass(prompt)
    else:
        value = input(prompt).strip()
    return value or default


def _local_ai_defaults():
    """取本机已配置好的地址/模型/模式作为默认值，不内置任何端点。"""
    try:
        import config as app_config
        ai = app_config.load_config().get("ai") or {}
        return {
            "base_url": str(ai.get("base_url") or "").strip(),
            "model": str(ai.get("model") or "").strip(),
            "mode": str(ai.get("mode") or "").strip(),
        }
    except Exception:
        return {"base_url": "", "model": "", "mode": ""}


def main() -> int:
    parser = argparse.ArgumentParser(description="生成预置配置 provision.json")
    parser.add_argument("--non-interactive", action="store_true",
                        help="全部从环境变量读取，不提示")
    parser.add_argument("--base-url", default="", help="API 地址；留空取本机已配置值")
    parser.add_argument("--model", default="", help="模型名；留空取本机已配置值")
    parser.add_argument("--mode", default="", choices=["", "cloud", "offline"])
    parser.add_argument("--out", default=str(OUTPUT))
    ns = parser.parse_args()

    local = _local_ai_defaults()
    base_url = ns.base_url.strip() or local["base_url"]
    model = ns.model.strip() or local["model"]
    mode = ns.mode or local["mode"] or "cloud"

    if ns.non_interactive:
        api_key = os.environ.get("PRINTER_AGENT_API_KEY", "")
        admin_pw = os.environ.get("PRINTER_AGENT_ADMIN_PW", "")
    else:
        print("预置 API Key（输入不回显，粘贴后直接回车）：")
        api_key = _ask("  API Key: ", secret=True)
        print("\n超级管理员口令（对方看不到模型配置；忘了要重新打包）：")
        admin_pw = _ask("  口令: ", secret=True)
        confirm = _ask("  再输一遍: ", secret=True)
        if admin_pw != confirm:
            print("两次口令不一致，已取消。", file=sys.stderr)
            return 2
        base_url = _ask("\nAPI 地址 [{}]: ".format(base_url or "必填"), base_url)
        model = _ask("模型 [{}]: ".format(model or "必填"), model)

    if not api_key.strip():
        print("API Key 为空，已取消。", file=sys.stderr)
        return 2
    if len(admin_pw) < 8:
        print("超级管理员口令至少 8 位，已取消。", file=sys.stderr)
        return 2
    if not base_url or not model:
        print("API 地址与模型不能为空（用 --base-url / --model 指定）。", file=sys.stderr)
        return 2

    payload = {
        "enabled": True,
        "schema": provision.SCHEMA,
        "ai": {
            "mode": mode,
            "base_url": base_url,
            "model": model,
            "api_key": provision.obfuscate(api_key.strip()),
        },
        "admin": {"pw_hash": provision.hash_admin(admin_pw)},
    }

    out = Path(ns.out)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # 自检：生成物必须能被读回来，否则打包出去才发现是坏的。
    # 只有写到默认位置（仓库根）时才能用 load() 验；--out 到别处时跳过。
    if out.resolve() == OUTPUT.resolve():
        provision.reset_cache()
        loaded = provision.load()
        if loaded is None or not provision.ai_overrides().get("api_key"):
            print("自检失败：生成的 provision.json 读不回来", file=sys.stderr)
            return 3
        if not provision.verify_admin(admin_pw):
            print("自检失败：口令哈希校验不过", file=sys.stderr)
            return 3

    print("已生成 {}".format(out))
    print("  预置 key: 已混淆写入（{} 字节）".format(len(payload["ai"]["api_key"])))
    print("  超级管理员口令: 仅 PBKDF2 哈希，未存明文")
    print("\n下一步：重新打包（build.ps1 会自动把 provision.json 打进 exe）")
    print("提醒：provision.json 不要提交到 git。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
