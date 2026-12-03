# 扫描仪 WIA 枚举不到 · wiasane 兜底

适用：一体机/平板扫描仪装过驱动但「复印机扫描」页、NAPS2 或 Windows 传真均枚举不到设备；PnP 里看得到图像设备但 WIA 设备管理器为空，或驱动包只提供 TWAIN 数据源没有 WIA。目标：用 wiasane 做一个 WIA 兜底通道，让扫描功能先恢复，再回头补原厂驱动。

## 一、WIA 枚举不到

| 错误代码 | 故障类别 | 原因 | 修复方案 | 风险/备注 |
| --- | --- | --- | --- | --- |
| wiasane缺失 / WIA枚举不到设备 | 扫描 | 扫描驱动没装、驱动包只带 TWAIN 无 WIA、或 WIA 驱动损坏；Windows 传真与自带扫描功能均依赖 WIA | 先确认 stisvc 与 WiaRpc 服务运行；再按机型补原厂扫描驱动（Scanner Driver）；仍枚举不到时部署 wiasane 兜底（见详细步骤），用 NAPS2 验证 | 中 |
| PnP有设备但WIA为空 | 扫描 | PnP 层设备在，但 WIA 驱动/服务没起来；常见于驱动装了一半、或 64 位系统装了 32 位 WIA 驱动 | 检查 stisvc / WiaRpc 状态与依赖；设备管理器看是否有黄色感叹号；卸载重装原厂扫描驱动，或 wiasane 兜底 | 中 |
| 老机型驱动只有TWAIN | 扫描 | 老机型/停产机型原厂只提供 TWAIN 数据源，Windows 原生扫描与传真走 WIA 时看不到设备 | 优先找带 WIA 的新版驱动；找不到时装 wiasane（支持 SANE 后端接管）+ NAPS2（同时支持 TWAIN/WIA），扫描功能可恢复 | 中 |
| stisvc服务停止 | 扫描 | 影像服务（stisvc）被第三方优化禁用，或依赖的 WiaRpc 未运行 | 启动 stisvc 与 WiaRpc（本项目工具箱可操作）；若被组策略/优化软件禁用，恢复为自动；服务起来后重新枚举 | 低 |

### 详细步骤（wiasane 兜底部署）

1. **先走只读诊断**：本项目「复印机扫描」页会同时列出 WIA 设备与 PnP 图像设备。若 PnP 有设备而 WIA 为空，说明「驱动装了但 WIA 没起来」，进入下一步。
2. **确认服务**：`stisvc`（Still Image Acquisition / 影像获取）与 `WiaRpc` 均为运行状态；被禁用先恢复。
3. **先试原厂驱动**：到厂商官网按机型装 Scanner Driver / ImageWare 扫描组件，很多"枚举不到"是扫描驱动没装而不是没有。装完用 NAPS2（tools/ 目录已内置）验证 WIA/TWAIN 能枚举。
4. **原厂驱动也解决不了时部署 wiasane**：
   - 下载 wiasane 发行版（GitHub `mback2k/wiasane`，WIA Driver，GPL/NOASSERTION 许可，2017 后停更，仅作兜底）；
   - 以管理员安装；安装过程会注册一个 wiasane WIA 设备（可绑定 SANE 后端）；
   - 装完重启 stisvc 让 WIA 重新枚举。
5. **验证**：NAPS2 或本项目「复印机扫描」页能看到 wiasane 设备，完成一次"扫描到文件"（PNG 或 PDF）。
6. **收尾**：wiasane 是救急通道；确认原厂扫描驱动能装后应卸掉 wiasane，避免两套扫描通道并存导致设备名混乱。

### 部署前检查清单

- [ ] stisvc / WiaRpc 运行
- [ ] 原厂扫描驱动已尝试安装或确认该机型没有 WIA 驱动
- [ ] NAPS2 基线：TWAIN 能枚举（说明设备本身正常，只是 WIA 通道缺失）
- [ ] wiasane 版本与系统位数一致（x64 系统装 x64 版）
- [ ] 装完后 NAPS2 能看到设备并完成一次扫描
- [ ] 有原厂驱动可替代时已卸载 wiasane

### 边界与不做什么

- 只登记/引导，不在本项目内核内置 wiasane 安装包（来源与版本不可校验，第三方驱动入包有稳定性与合规风险）；
- 不建议对批量机器静默推 wiasane；逐台验证后再复制；
- wiasane 停更多年，新型号扫描仪的 SANE 后端兼容性不保证，优先原厂驱动永远排在前面。
