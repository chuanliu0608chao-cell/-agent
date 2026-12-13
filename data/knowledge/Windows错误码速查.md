# Windows 错误码速查（吸收自 Windows Error Lookup Tool）

## Windows 通用错误码速查

| 错误代码 | 故障类别 | 原因 | 修复方案 | 风险/备注 |
|---|---|---|---|---|
| 0x00000005 | 权限 | ERROR_ACCESS_DENIED：拒绝访问（管理员权限不足、ACL 限制或被安全软件拦截） | 以管理员身份重试；检查文件/注册表/打印机 ACL；临时关闭安全软件后重试 | 低 |
| 0x00000002 | 文件 | ERROR_FILE_NOT_FOUND：找不到指定的文件 | 核对路径与文件名；检查驱动文件、spool 目录、依赖 DLL 是否缺失 | 低 |
| 0x00000003 | 文件 | ERROR_PATH_NOT_FOUND：找不到指定的路径 | 确认目录存在、盘符/UNC 路径可达；网络路径检查凭据与共享权限 | 低 |
| 0x00000020 | 文件 | ERROR_SHARING_VIOLATION：文件被另一进程占用 | 关闭占用程序；重启相关服务或资源管理器；排查杀软扫描占用 | 低 |
| 0x00000021 | 文件 | ERROR_LOCK_VIOLATION：文件区域被锁定 | 关闭占用进程后重试；必要时重启系统 | 低 |
| 0x00000057 | 参数 | ERROR_INVALID_PARAMETER：添加/连接打印机参数非法，常伴随 Spooler 未运行(0x6d9)、驱动架构不匹配或端口参数损坏 | 先重启 Print Spooler → 清驱动残留并按系统位数重装匹配驱动 → 检查/重建端口 → 仍失败用 DISM /RestoreHealth + sfc /scannow 修系统文件 | 低 |
| 0x0000011b | 共享 | CVE-2021-1678 后 RPC 认证等级提升，客户机无法连接共享打印机 | 调整 RpcAuthnLevelPrivacyEnabled（先备份注册表）→ 核对补丁版本与主机/客户机差异 | 高 |
| 0x00000709 | 共享 | 设置默认打印机/连接共享失败：RPC 走 TCP 冲突、Point-and-Print 提权拦截、ghost 连接残留 | 强制 RPC 走命名管道（RpcUseNamedPipeProtocol=1，先备份）→ 清 ghost 连接 → 校验 135/445 可达 | 中 |
| 0x000003e3 | 共享 | ERROR_OPERATION_ABORTED(995)：添加共享打印机时驱动下发/连接被中止 | 清打印暂存 + 重启 Spooler → 两端型号架构对齐后重新添加 → 仍被拦再评估 PnP 策略 | 低 |
| 0x00000bcb | 共享 | ERROR_UNKNOWN_PRINTER_DRIVER(3019)：客户机缺该型号驱动，且 PnP 驱动自动下发被拦 | 客户机先本地装同型号驱动再连共享；辅助清暂存重启 Spooler；仍被拦再评估放宽 Point-and-Print（需备份） | 中 |
| 0x00000075 | 文件 | ERROR_FILE_EXISTS(117)：安装驱动/复制文件时目标已存在（旧驱动残留、重复安装） | 清打印暂存 + 重启 Spooler → 卸载同型号旧驱动后重装 → 打印服务器属性里深度删驱动包 | 低 |
| 0x00000033 | 网络 | ERROR_REM_NOT_LIST：远程计算机不可用 | 检查网络连通性、目标主机是否开机、防火墙是否放行 | 低 |
| 0x00000035 | 网络 | ERROR_BAD_NETPATH：找不到网络路径 | 核对 UNC 路径 \\主机\共享名；检查共享权限与 SMB 服务 | 低 |
| 0x00000040 | 网络 | ERROR_NETNAME_DELETED：指定的网络名不再可用（网络打印常见） | 删除并重新连接网络打印机；检查主机名解析与 SMB 凭据 | 中 |
| 0x00000043 | 网络 | ERROR_BAD_NET_NAME：找不到网络名 | 核对共享名与主机名；检查网络发现与 Computer Browser | 低 |
| 0x000004c3 | 网络 | ERROR_SESSION_CREDENTIAL_CONFLICT：与共享资源已有连接使用不同凭据 | 断开已有连接（net use /delete）后用正确凭据重连 | 中 |
| 0x0000052e | 网络 | ERROR_LOGON_FAILURE：用户名或密码错误 | 核对共享/域凭据；确认账户未锁定、时间与域控一致 | 低 |
| 0x000006ba | 服务 | RPC 服务器不可用（1722） | 启动 RPC 与打印服务；检查网络与防火墙；重启 spooler | 中 |
| 0x0000041d | 服务 | ERROR_SERVICE_REQUEST_TIMEOUT：服务启动请求超时 | 检查服务依赖与系统日志；重启服务或系统 | 中 |
| 0x00000424 | 服务 | ERROR_SERVICE_DOES_NOT_EXIST：服务不存在 | 确认服务名；安装或修复对应组件 | 低 |
| 0x0000045a | 系统 | ERROR_DLL_INIT_FAILED：动态链接库初始化例程失败 | 检查依赖 DLL 与运行库；排查驱动/软件冲突 | 中 |
