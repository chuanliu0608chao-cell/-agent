# 兄弟 ControlCenter4（CC4）便携部署

适用：兄弟（Brother）DCP-7180DN / MFC-7380 / DCP-7080 等同代平台，以及联想/得力等采用相同固件架构的 OEM 机型。目标：摆脱 300 MB 全套件（状态监视器、PC-Fax、PaperPort 等），只保留 CC4 的扫描界面。

## 兄弟 ControlCenter4 便携部署

| 错误代码 | 故障类别 | 原因 | 修复方案 | 风险/备注 |
| --- | --- | --- | --- | --- |
| CC4便携部署扫描仪不可用 | 兄弟 | 只复制了 CC4 文件，未装扫描驱动或没有 TWAIN/WIA 数据源 | 先安装对应机型的 Scanner Driver（或确认系统已有 WIA 设备），用 NAPS2 验证能枚举设备后再启动 CC4 | 低 |
| CC4打开后没有扫描页 | 兄弟 | 缺少 Brother MFL-Pro 注册表基线，CC4 判定未安装 | 在 WOW6432Node 写 Brother MFL-Pro（LangID=2052、InstallDir、SkeyTo*），再 regsvr32 注册 BrCc*.dll | 低 |
| CC4报OpenTwain失败 | 兄弟 | twain_32.dll 或数据源未注册 | 检查 HKLM\SOFTWARE\WOW6432Node\Twain 下的数据源；或改用 WIA / NAPS2 | 低 |
| 兄弟驱动套件解不开 | 兄弟 | InstallShield 私有 CAB，标准解压工具打不开 | 用 core.installshield 解析 dataN.hdr + dataN.cab，取出 INF 与驱动文件 | 低 |

### 详细步骤（部署 CC4 便携版）

1. **先验证扫描能力**：用 NAPS2 确认该机型能被 TWAIN 或 WIA 枚举。此步失败说明扫描驱动未就绪，CC4 一定失败，先解决驱动。
2. 把 CC4 文件复制到 `C:\Program Files (x86)\Brother\ControlCenter4\`。
3. 以管理员运行 `部署_CC4.cmd`：写注册表基线、`regsvr32` 注册 COM、建开始菜单快捷方式。
4. 启动 `BrCtrlCntr.exe`，确认界面为中文、扫描页能看到设备、能完成一次“扫描到文件”。

### 注册表基线（64 位系统实际在 WOW6432Node）

| 键 | 用途 |
| --- | --- |
| `HKLM\SOFTWARE\WOW6432Node\Brother\Brother MFL-Pro` | 主配置（LangID=2052 简体中文、InstallDir、SkeyToFile/Image/Email/Ocr） |
| `HKLM\SOFTWARE\WOW6432Node\Brother\ControlCenter\4.x` | 行为模式与遥测 |
| `HKLM\SOFTWARE\WOW6432Node\Brother\BrUtilities` | 日志（缺失只影响日志） |
| `HKLM\SOFTWARE\WOW6432Node\Brother\BrApInfo` | 扫描后“打开方式”应用列表 |

### 部署前检查清单

- [ ] NAPS2 能枚举到该机型（TWAIN 或 WIA 任一）
- [ ] 文件已复制到 `Program Files (x86)\Brother\ControlCenter4`
- [ ] 以管理员运行过 `部署_CC4.cmd`
- [ ] `BrCtrlCntr.exe` 能启动且界面为中文
- [ ] “扫描”页能看到设备名
- [ ] 能完成一次“扫描到文件”

### 替代路线（推荐用于对外交付）

- **NAPS2**：开源免费，支持 WIA / TWAIN / eSCL，内置 Tesseract OCR，有 MSI + CLI，适合批量部署。
- **Linux（UOS/麒麟/Deepin）**：兄弟 `brscan4` + `brscan-skey`，面板按键扫描走 SNMP v1 set（OID `1.3.6.1.4.1.2435.2.3.9.2.11.1.1.0`）+ UDP 54925。

### 合规提示

CC4 为 Brother 商业软件，仅可在用户自有安装介质的授权设备上使用，**不得再分发或打包进对外产品**。对外交付请走 NAPS2 / SANE。