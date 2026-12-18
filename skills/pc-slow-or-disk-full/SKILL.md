---
name: pc-slow-or-disk-full
description: 电脑卡、C 盘满、开机慢
triggers: 卡, 很慢, C盘满, 磁盘满, 空间不足, 开机慢, 清理
---

# 卡顿和磁盘空间

1. 先取证：`system_checkup`。用户说蓝屏或自动重启时加 `bsod_scan`。
2. `optimization_advice` 只采纳和这次现象对得上的项，不要把整份优化清单念完。
3. 用户要清理垃圾，或 C 盘被临时文件占满：先 `disk_space` 看占用，再 `system_cleanup_scan`，说明能清掉多少。用户同意后再 `system_cleanup_apply`。只删临时文件、缩略图、Edge/Chrome 缓存和传递优化缓存。不清回收站，不改注册表，不关启动项。全面系统优化清理工具的这项已经收进智能体，不要 `software_launch`。不要调用 `optim_cleanup_sensor_store`。
4. 要看每块盘还剩多少、磁盘健康：用 `disk_layout`。读不到健康数据时不要说硬盘坏了。深度缓存、大文件、重复文件不在对话里删。用户明确说打开 MangoDisk 时，再 `software_search` 后 `software_launch`。打开后先扫描，扫描不改磁盘，清理要用户自己勾选并确认。不格式化，不调整分区，不克隆整盘。
5. 用户要的是把桌面和下载挪走：改走 `relocate-user-folders`，那不是清理垃圾。
6. 暂停更新用 `pause_windows_update`。不要打开软件库里的更新暂停器。
7. 没做完的动作不要说已经清理或已经变快。
