# 桌面运维智能体

Windows 桌面运维工具。仓库源码是 **打印机排障 Agent 5.2.4**。客户现在能下载的安装包仍是 **5.2.3**，新的单文件包还没发布。

窗口上常驻三个入口：对话、软件库、设置。诊断、修复和系统工具由对话里的智能体调用，不铺在导航上。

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

源码 main 已到 5.2.4。这次同步的是源码，不替换上面的安装包。

## 程序里有什么

| 入口 | 做什么 |
| --- | --- |
| 对话 | 用中文说明要办的事。对得上的现场技能先加载，再调用白名单工具。变更前会确认。 |
| 软件库 | 本机和 U 盘上的安装包。没有软件库的客户电脑只给官网链接。 |
| 设置 | AI 引擎、主题、更新源。没填更新源时，启动后对照 GitHub 已发布版本；有新版本只打开发布页，不自动下载。 |

上门常用的能力：

- **新电脑和本机维护**：常用软件、用户文件夹改到其他盘、磁盘清理、已安装软件、亮度。激活和破解不打开、不讲解。
- **打印和共享**：发现网络和 USB 打印机，核对东芝、惠普、兄弟三款通用驱动。共享失败仍走 0x11b、0x709 等已有动作。
- **扫描**：复印机有 SMB 时共享扫描目录。柯美触摸屏按 FTP Utility 准备本机目录和通讯录字段，不向打印机提交表单，不猜管理密码。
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
