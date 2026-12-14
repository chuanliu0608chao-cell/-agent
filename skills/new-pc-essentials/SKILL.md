---
name: new-pc-essentials
description: 新电脑安装常用软件
triggers: 新电脑, 新机, 必装, 装软件, 常用软件, 开荒
---

# 新电脑装常用软件

1. 调用 `essential_software`。只使用它返回的路径和 https 链接。
2. 某一项 `local` 为真：向用户说明将打开该安装包，再 `software_launch`。窗口会要求确认。
3. `local` 为假：只打开返回的官网链接，不编造下载地址，不从别的盘猜安装包。
4. 用户点名要装清单以外的软件时，改走 `find-and-install-software`。
5. 没装完不要说已经装好。安装向导由用户自己点。
