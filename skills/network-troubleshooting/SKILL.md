---
name: network-troubleshooting
description: 上不了网、网络慢、IP 冲突、找不到网络打印机、WiFi 断流
triggers: 上不了网, 没网, 断网, 网络慢, 网很慢, 网络卡, IP冲突, IP冲突了, 找不到网络打印机, 网络打印机连不上, WiFi, 无线网, 网断了, 连不上网, 网络不通, DNS
---

# 网络排查

按"先本机、再链路、后服务"三层查。每层拿到证据再决定要不要往下走，不要一上来就改配置。

1. 先看本机有没有网：`network_info`（IP、网关、DNS）。要更全的（IPv6、DHCP、WiFi SSID、路由、邻居）用 `network_detail`。
2. 网卡本身：`adapter_list` 看每块网卡的状态和链路速度。禁用、感叹号、无媒体都在这里现形。
3. 链路通不通：对网关和目标 IP 分别 `ping`。网关不通是本机到路由器这一段；网关通但外网不通，是宽带或 DNS。
4. 网段里有谁：`scan_lan` 扫一个 /24。怀疑 IP 冲突、或者要找网络打印机的 IP 时用。
5. 要判断是不是真的没外网：`internet_test` 探测互联网可用性并返回安装路径；要图形化看综合结果再用 `internet_test_launch`，它会弹确认。
6. 证据指向服务层才动手，用 `run_action`，一次一个，做完复测第 3 步：
   - DHCP/DNS/NLA 服务异常：`restart_network_base_services`
   - 网络被标成公用导致发现不了设备：`set_network_private`
   - 共享和打印被防火墙拦：`enable_firewall_rules`
   - 网上邻居看不到这台电脑：`enable_discovery`
7. 要改 IP：`adapter_list` 先确认网卡名，再 `apply_static_ip`。执行期间网络会短暂中断，先把要填的 IP、掩码、网关、DNS 跟用户确认清楚。改回自动获取用 `restore_dhcp`。
8. 时间不对会连带证书和域登录异常：`system_health_check` 能看到偏差，要修走 `sync_time` 或 `restart_time_service`。

用户说只看不改时，停在第 1 到 5 步。
没验证过不要说"已经能上网了"。
