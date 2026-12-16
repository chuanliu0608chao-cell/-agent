---
name: windows-update-stuck
description: Windows 更新卡住、装不上更新、更新后出问题、更新服务报错
triggers: 更新卡住, 更新失败, 装不上更新, windows更新, 系统更新, 更新不了, 一直检查更新, 更新错误, 更新后, 补丁, 更新服务, 卡在更新
---

# Windows 更新故障

更新卡住多数是服务或缓存损坏，不是网络问题。先分清是"下载慢"还是"真的卡死"。

1. 先看系统版本：`detect_windows_version`。更新故障的处理路径和版本强相关，Win7 和 Win11 的组件不一样。
2. 看错误历史：`error_reports` 读最近 N 天的系统/应用错误事件。更新失败通常在事件里有明确错误码，有码先 `error_code_lookup`，再 `knowledge_search`。
3. 联网是否正常：`network_info` 看 IP、网关、DNS。更新拉不下来先排除网络，不要一上来就重置组件。
4. 磁盘空间：`disk_space`。空间不足时更新会一直失败而不报错，这个最容易被漏掉。
5. 用户只是想先停掉更新：`pause_windows_update`，不要永久关闭更新，也不要打开软件库里的更新暂停器。
6. 证据指向服务或缓存损坏，用 `run_action`，一次一个：
   - 更新服务状态异常：`restart_update_services`，会打断进行中的更新，先跟用户确认
   - 反复卡死、错误码指向缓存损坏：`reset_windows_update_components`，medium 风险且**不可回滚**，会清空 SoftwareDistribution 和 Catroot2，重置后要重新下载全部更新
7. 做完回到第 2 步复测，确认错误事件不再新增。

`reset_windows_update_components` 不可回滚，执行前必须说明会清空更新缓存。
只读排查时停在第 1 到 4 步。
不要凭"重置一下就好了"直接动手。
