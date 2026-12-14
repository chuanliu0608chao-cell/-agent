---
name: find-and-install-software
description: 在软件库里找软件并安装，或打开官网
triggers: 软件库, 有没有, 安装包, 解压, 7-Zip, 微信, WPS, 输入法
---

# 从软件库安装

1. 具体诉求先 `software_capability`。目录写了已收进智能体的，调用它给的工具，不要 `software_launch`。
2. 其余用 `software_search` 拿真实路径。开发机一般是 F 盘收藏软件库；U 盘版扫程序旁边的软件库。
3. 搜到安装包：说明路径，用户要装再 `software_launch`。
4. 库不存在或没搜到：`essential_software` 里有同名项就用官网链接；没有就说明库里没有，不编地址。
5. 搜索时可以带名字。浅层目录找不到时，按名字的搜索会再往打印驱动目录深处找。
6. 置顶和次数由软件库自己记，对话里不用改排序。
