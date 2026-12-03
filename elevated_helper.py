# -*- coding: utf-8 -*-
"""提权助手：只接受动作 ID 或 UNC 映射参数"""
import sys
import json
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.actions import get_action_by_id
from core.collectors import run_ps
from core.snapshot import create_snapshot


def execute_action(action_id: str) -> dict:
    action = get_action_by_id(action_id)
    if not action:
        return {"ok": False, "error": f"未知动作 ID: {action_id}"}
    if not str(action.get("command") or "").strip():
        return {"ok": False, "error": f"动作 {action_id} 需要参数，请从打印工作台执行"}

    sid = None
    if action.get("risk") in ("medium", "high"):
        try:
            sid, _ = create_snapshot(f"Helper执行: {action['name']}")
        except Exception:
            sid = None

    result = run_ps(action["command"])

    verify_status = "未验证"
    verify_cmd = action.get("verify")
    if verify_cmd:
        actual = run_ps(verify_cmd).strip()
        expected = action.get("verify_expected")
        expected_min = action.get("verify_expected_min")
        if expected is not None and actual == str(expected):
            verify_status = f"✅ 验证通过: {actual}"
        elif expected_min is not None:
            try:
                if int(actual) >= int(expected_min):
                    verify_status = f"✅ 验证通过: {actual} (≥{expected_min})"
                else:
                    verify_status = f"⚠️ 验证未达预期: 期望≥{expected_min}, 实际={actual}"
            except Exception:
                verify_status = f"⚠️ 验证结果: {actual}"
        else:
            verify_status = f"验证结果: {actual}"

    return {
        "ok": True,
        "action_id": action_id,
        "name": action["name"],
        "result": (result or "")[:300],
        "verify": verify_status,
        "snapshot_id": sid,
    }


def execute_payload(payload: dict, nonce: str = "") -> dict:
    """执行参数化动作：命令由 core.toolbox 重新生成，绝不执行 payload 内的 command。"""
    if nonce and str(payload.get("nonce") or "") != nonce:
        return {"ok": False, "error": "payload 校验失败（nonce 不匹配）"}

    from core.toolbox import build_tool_payload
    tool_id = str(payload.get("id") or "")
    params = payload.get("params")
    if not isinstance(params, dict):
        plan = payload.get("plan")
        params = plan if isinstance(plan, dict) else {}

    built = build_tool_payload(tool_id, params)
    if not built:
        return {"ok": False, "error": f"不允许的 payload 动作: {tool_id}"}

    cmd = str(built.get("command") or "")
    if not cmd:
        return {"ok": False, "error": "payload 动作未生成命令"}

    sid = None
    try:
        sid, _ = create_snapshot(f"Helper执行: {tool_id}")
    except Exception:
        sid = None

    result = run_ps(cmd, timeout=120)

    verify_status = "未验证"
    verify_cmd = built.get("verify")
    if verify_cmd:
        actual = run_ps(verify_cmd, timeout=60).strip()
        expect = built.get("expect")
        if expect is not None and actual == str(expect):
            verify_status = f"✅ 验证通过: {actual}"
        elif expect is not None:
            verify_status = f"验证结果: {actual}（期望 {expect}）"
        else:
            verify_status = f"验证结果: {actual}"

    return {
        "ok": True,
        "action_id": tool_id,
        "result": (result or "")[:4000],
        "verify": verify_status,
        "snapshot_id": sid,
    }


def execute_unc(host: str, share: str, driver: str, printer_name: str) -> dict:
    from core.unc import map_unc
    return map_unc(host, share, driver, printer_name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--action", default="")
    parser.add_argument("--mode", default="action")   # action / unc / payload
    parser.add_argument("--host", default="")
    parser.add_argument("--share", default="")
    parser.add_argument("--driver", default="")
    parser.add_argument("--name", default="")
    parser.add_argument("--payload-file", default="")
    parser.add_argument("--nonce", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    try:
        if args.mode == "unc":
            out = execute_unc(args.host, args.share, args.driver, args.name)
        elif args.mode == "payload":
            if not args.payload_file:
                out = {"ok": False, "error": "缺少 --payload-file"}
            else:
                with open(args.payload_file, "r", encoding="utf-8") as f:
                    out = execute_payload(json.load(f), args.nonce)
        else:
            if not args.action:
                out = {"ok": False, "error": "缺少 --action 或 --mode unc"}
            else:
                out = execute_action(args.action)
    except Exception as e:
        out = {"ok": False, "error": str(e)}

    text = json.dumps(out, ensure_ascii=False)
    if args.out:
        try:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(text)
        except Exception as e:
            print(text)
            print(f"[warn] {e}", file=sys.stderr)
            sys.exit(1)
    else:
        print(text)
    sys.exit(0 if out.get("ok") else 1)


if __name__ == "__main__":
    main()
