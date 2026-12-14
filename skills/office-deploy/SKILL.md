---
name: office-deploy
description: 发现网络和 USB 打印机，核对三款通用驱动，并把扫描目录共享出去
triggers: 网络打印机, USB打印机, 通用驱动, 东芝通用, 惠普通用, 兄弟通用, 扫描到电脑, 扫描服务, 扫描目录, 发现打印机
---

# 发现打印机、通用驱动、扫描到电脑

先发现，再核对驱动。缺驱动或复印机没有 SMB 时，才打开自带安装包。不要自己下载驱动包。

1. `office_printer_discover`。它列出本机 USB 打印机，并探测当前私网一段里的 9100 端口。不登录打印机网页，不改打印机 IP。
2. `universal_driver_status`。只认三款已经装上的名字：TOSHIBA Universal Printer、HP Universal Printing PCL、Brother Universal Printer。列表里没有，就还没装好。
3. 缺驱动时，把返回的安装包路径告诉用户。它在软件库 `02-打印扫描\打印软件\打印机复印扫描工具`。用户确认后再 `open_printer_installer`。这个窗口自己下载并安装东芝通用 PCL6、惠普通用 PCL6、兄弟通用驱动。不要传命令行参数，不要试打印机管理密码。
4. 驱动名已经出现，而且发现结果里有这台打印机的 IP：用那个全名调用 `add_raw_printer`。端口只能是 9100。IP 必须来自刚才的发现结果。
5. USB 打印机出现在发现结果里：缺驱动就按第 3 步打开安装包。驱动已在，再看 `printer_list` 有没有 USB 队列。没有就让用户在安装包窗口里选这台 USB 打印机。
6. 扫描到电脑：用发现结果里的 path 和 share，确认后 `share_scan_folder`。这是 SMB，权限是 Users 更改。不要另开防火墙，不要给 Everyone 完全控制。
7. 复印机面板选扫描到文件夹，协议用 SMB，路径用共享结果里的 UNC。复印机只有 FTP、没有 SMB：用户确认后再 `open_printer_installer`，由那个窗口安装扫描服务。柯美、柯尼卡触摸屏要写 FTP 通讯录时不走这一步，先 load_skill，按 konica-ftp-scan。
8. 窗口没打开、驱动名没出现、队列或共享没建成，不要说已经装好。
