---
name: desk-maintenance
description: 卸载软件、看磁盘占用、调亮度、右键菜单、暂停更新
triggers: 卸载软件, 卸载这个, 屏幕太暗, 显示器亮度, 经典右键, 右键菜单, 暂停更新, 永久关闭更新, 驱动总裁, 驱动大师, 激活windows, 激活office, 磁盘分析, C盘清理
---

# 系统目录里的常用维护

`F:\05-软件工具\软件仓库\01-系统与驱动` 里的很多包做的是同一件事。用下面的工具，不要再打开那些压缩包。

1. 看哪里占空间：`disk_space`。它只汇总临时文件、桌面、下载和更新缓存的大小，不列出文件名。要删临时文件时再走 `pc-slow-or-disk-full` 的 `system_cleanup_scan`。不要打开 Glary、PrivaZer、Wise、C 盘清理包。
2. 暂停更新：`pause_windows_update`。不要永久关闭更新，也不要打开「永久禁止更新」或更新暂停压缩包。
3. Win11 右键改回经典：`set_classic_context_menu`，mode 填 classic。不要运行右键 bat 或 reg。
4. 卸载软件：先 `installed_apps`。对得上的 MSI 用 `uninstall_app`，会弹确认。不是 MSI 就 `open_system_tool`，tool 填 programs。不要打开 Geek、卸载神器去做强制清残留。
5. 显示器亮度：先 `monitor_brightness`。用户说了具体数字再用 `monitor_set_brightness`。
6. 缺驱动、网卡没有：`device_problems`，再按型号在软件库或厂家页面找驱动。不要打开 360 驱动大师、驱动总裁免扫码版、Driver Booster。
7. Windows 激活、Office 激活脚本、系统激活工具、系统故障模拟器：不打开，不讲解怎么绕过授权。
8. 数据恢复和制作启动盘：用户没明确要求就不要做。要做启动 U 盘时先说明会清空那张盘，再 `software_search` 找 Rufus。不要改已经在用的维护 U 盘。
9. 没做完的步骤不要说已经卸载、已经变快或已经激活。
