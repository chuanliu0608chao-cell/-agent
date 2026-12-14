---
name: connect-office-printer
description: 连接办公室里已经有的打印机，例如惠普 1020
triggers: 连接打印机, 惠普1020, 1020, HP1020, LaserJet, 办公室打印机, 装打印机
---

# 连接办公室打印机

1. `connect_printer`。用户说惠普 1020 时，model 填 HP LaserJet 1020。这一步不安装。
2. 把计划讲清楚：本机是否已经安装、软件库里的驱动、官网链接。
3. 惠普 LaserJet 1020 没有网口。办公室里多半是另一台电脑共享出来的，不要给它填 IP。
4. 本机还没驱动、库里有安装包：用户确认后 `software_launch` 那个安装包。
5. 打印机接在别人电脑上：问到主机名或共享名后，用 `map_unc_printer`。
6. 共享过程报错：改走 `printer-share-repair`。
7. 没看到安装完成或共享已连上，不要说已经部署好。
