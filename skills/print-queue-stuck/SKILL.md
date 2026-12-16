---
name: print-queue-stuck
description: 打印卡住、队列不动、文档打不出来、打印机脱机、打印报错
triggers: 打印卡住, 队列卡住, 打不出来, 打不出, 打印没反应, 打印不动, 脱机, 打印机脱机, 打印队列, 卡在正在打印, 打印失败, 打印错误, 文档打不出, 打印停了
---

# 打印队列卡住

按 Spooler、对象、驱动、队列、端口的顺序查。绝大多数"打不出来"在前三步就能定位。

1. 后台服务：`spooler_status` 看 Spooler 状态、启动类型、PID 和卡住的后台文件。服务没起来是根因，不是症状。
2. 队列里有什么：`job_list` 看当前作业、哪个打印机堵住、有没有错误状态。堵着的那一个就是用户看到的那一个。
3. 打印机对象：`printer_list` 列出全部打印机、端口、是否脱机。脱机、暂停、端口不对都在这现形。
4. 端口和驱动：`port_list` 看端口类型（Standard TCP/IP、USB、LPT、Local），`driver_list` 看驱动名、路径、版本。驱动版本对不上、端口指向了旧 IP 是常见根因。
5. 有错误码先 `error_code_lookup`，再 `knowledge_search`。不要打开软件库里的错误码小工具。
6. 按证据选一个动作，用 `run_action`，不要一次全做：
   - 队列里有卡住的作业：`clear_queue`
   - 清队列并重启服务：`clear_queue_and_restart`
   - 服务状态不对但能启动：`restart_spooler`；启不来用 `spooler_start`；要停掉再处理用 `spooler_stop`
   - 0x00000075 文件已存在、0x00000709/0x0000011b 反复报错：`repair_print_files`
   - 要连后台残留的 .SHD/.SPL 一起清：`purge_spool_files`。未完成的作业会被作废，先跟用户确认
   - 服务彻底没了、Get-Service 查不到：`recreate_spooler_service`，高风险，会弹确认
   - 缺 Microsoft Print to PDF：`enable_pdf_printer`
7. 做完回到第 1、2 步复测，确认队列真的空了、服务真的在跑。

用户说只看不改时，停在第 1 到 5 步。
清队列会丢作业，执行前说清楚会丢哪些。
没验证过不要说"已经能打了"。
