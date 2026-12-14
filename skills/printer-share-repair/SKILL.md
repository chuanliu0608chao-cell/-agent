---
name: printer-share-repair
description: 打印机共享报错、发现不了共享打印机
triggers: 共享, 共享打印机, 709, 0x00000709, 11b, 0x0000011b, 找不到打印机, 访问被拒绝
---

# 打印机共享故障

1. `share_printer_status` 看 Spooler、LanmanServer、LanmanWorkstation。
2. 有错误码时先 `error_code_lookup`，再 `knowledge_search`。不要打开软件库里的错误码小工具。
3. 按证据选一个动作，用 `run_action`，不要一次全做：
   - 0x0000011b：`fix_error_11b`
   - 0x00000709：`fix_error_709_rpc`
   - 网上邻居里看不到共享：`lan_share_full_fix`
   - 队列卡住、打印后台无响应：`restart_spooler`
4. 动作会弹确认。做完再读一次共享状态。
5. 用户说只看不改时，停在第 1、2 步。
