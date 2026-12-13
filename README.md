# 桌面运维智能体

Windows 桌面运维工具。当前发布版本是 **打印机排障 Agent 5.2.3**：装在客户电脑上，用来安装打印机驱动、处理共享失败、添加扫描文件夹，并查看这台机器的系统环境。

诊断只读。改系统的动作都在白名单里，执行前要确认，需要管理员时由 Windows 弹出 UAC。

## 下载

客户直接用这一份，不用克隆源码：

**[打印机排障 Agent 5.2.3](https://github.com/chuanliu0608chao-cell/-agent/releases/tag/v5.2.3)**

下载 [PrinterAgent_Portable_v5.2.3.exe](https://github.com/chuanliu0608chao-cell/-agent/releases/download/v5.2.3/PrinterAgent_Portable_v5.2.3.exe)（约 92 MB），双击运行。

- Windows 10 / 11 使用系统自带的 WebView2。
- 第一次运行会把程序解压到 `%LOCALAPPDATA%\PrinterAgent\runtime\5.2.3`。
- 修复、装驱动、改共享时会弹出 UAC，点「是」。
- 希望数据跟程序放在一起时，在 exe 旁边放一个空文件 `portable.flag`。配置、日志和快照会写到同级的 `PortableData`。

SHA256：`9a8f24687c1a295afb51ca143656d073dc12daa840e6233506f9b4ae4c345883`

## 程序里有什么

| 入口 | 做什么 |
| --- | --- |
| 概览 | 看这台电脑的环境，再进入具体工作 |
| 对话 | 用中文说明故障，智能体在白名单动作里给建议 |
| 工作台 | 本机打印机和局域网设备 |
| 系统信息 | 硬件、网络、设备和错误 |
| 软件库 | 登记离线安装包和工具，从库里启动 |
| 工具库 / 工具目录 | 维护动作和配套工具入口 |
| 能力中心 | 诊断、修复、打印、驱动、扫描、共享、远程、知识库、快照 |
| 设置 | AI 引擎、本机角色、主题、运行信息 |

能力中心里和上门维护直接相关的是：

- **驱动**：从本机驱动目录按型号匹配，再用白名单安装。微软 Update Catalog 默认关闭，打开后也只下载，不直接安装。
- **共享**：检查主机/客户机角色，处理常见共享失败（如 0x11b、0x709）。
- **扫描**：设置扫描输出目录和共享名，并带有复合机扫描说明。
- **修复**：按风险分级。清空队列这类不可逆动作会单独标明。执行前可以做快照。

修完以后请自己打一张测试页。程序不会自行宣布「已经修好」。

## 安全边界

- 诊断阶段不改系统设置。
- 修复只执行已经登记的动作，不接受界面上临时拼出来的命令。
- 清空全部打印机之前会先导出清单，可以用备份重新加回来。
- 快照覆盖一部分打印相关注册表、若干服务状态和网络类别。它不包含队列里的作业、已经装上的驱动、打印机对象本身。
- 局域网打印和文件服务不要暴露到公网。

## 从源码运行

需要 Python 3.12、Node.js，以及 Windows 10/11。

```powershell
py -3.12 -m pip install -r requirements.txt
cd frontend-react
npm install
npm run build
cd ..
py -3.12 app_web.py
```

版本号只改 `version.py`。界面源码在 `frontend-react`，构建结果供 `app_web.py` 加载。

打包：

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

产物是 `dist\PrinterAgentWeb.exe` 和 `dist\PrinterAgentHelper.exe`。客户下载的单文件启动器由 `launcher.py` 把这两份打进一个 exe，第一次运行再解压。

测试：

```powershell
py -3.12 -m pytest -q
```

## 目录

| 路径 | 内容 |
| --- | --- |
| `core/` | 诊断、白名单动作、驱动、扫描、共享、知识库 |
| `web_api/` | 前端调用的桥接接口 |
| `frontend-react/` | React 界面 |
| `ai/` | 对话智能体 |
| `launcher.py` | 单文件启动器 |
| `data/knowledge/` | 错误码和维修说明 |
| `tests/` | 测试 |
| `installer/` | Windows 安装脚本 |

构建结果、发布包和每台电脑自己的配置不进 git。发布包放在 [Releases](https://github.com/chuanliu0608chao-cell/-agent/releases)。
