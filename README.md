# 打印机排障 Agent

上门维护打印机、扫描仪和办公电脑时用的 Windows 桌面工具。直接说现象，程序按现场说法调用本机工具。诊断只读取，改系统之前会再问一次。

当前公开版本是 **5.2.5**。Windows 10 / 11 双击即可用，不需要先安装 Python。

**[下载 PrinterAgent_Portable_v5.2.5.exe](https://github.com/chuanliu0608chao-cell/-agent/releases/download/v5.2.5/PrinterAgent_Portable_v5.2.5.exe)**

上一版安装包仍在：[v5.2.3](https://github.com/chuanliu0608chao-cell/-agent/releases/tag/v5.2.3)。

## 能用来干什么

- 没填 API Key、也没装 Ollama，也能切到「本机单机」，按问题清单做只读诊断。
- 对话能认现场说法：共享报错 `0x0000011b`、队列卡住、新打印机装不上、复合机扫描到电脑、C 盘满了。
- 共享诊断只报告 WPP、老系统兼容、纸张是 Letter 还是 A4、端口是不是 WSD。不改策略，不把 RPC 认证写成 0。
- 扫描到电脑时准备 SMB 目录说明。柯尼卡触摸屏另走通讯录：只准备本机目录和要填的字段，不猜管理密码，不向打印机提交表单。
- 软件库按目录找安装包。打开前再确认一次。激活、破解一类不会打开。
- 清理磁盘、创建扫描共享、打开外部程序，都要再点一次确认。需要管理员时由 Windows 弹出 UAC。

修完请自己打一张测试页。程序不会自行宣布已经修好。

## 界面

对话页。快捷指令点一下就发出去，变更动作会先确认。

![对话页：直接说要办的事](docs/screenshots/chat.png)

本机单机。左边勾选问题，右边看结果。这一步不改系统。

![本机单机：按问题清单诊断](docs/screenshots/desk.png)

设置。公开安装包里没有预置的 API Key。要用云端模型，在这里自己填写。

![设置：AI 引擎、角色和外观](docs/screenshots/settings.png)

## 怎么用安装包

1. 下载 `PrinterAgent_Portable_v5.2.5.exe`，双击。
2. Windows 10 / 11 使用系统自带的 WebView2。Windows 7 / 8 不能用这一版。
3. 第一次运行会解压到 `%LOCALAPPDATA%\PrinterAgent\runtime\5.2.5`。
4. 修复、装驱动、改共享时会弹出 UAC，点「是」。
5. 希望配置跟着程序走时，在 exe 旁边放一个空文件 `portable.flag`。配置、日志和快照写到同级的 `PortableData`。

SHA256：`f1db4aed6f1c76fae0d5174d5d231f22e4b45b5dddb40bf83eebf44a1cafdcbf`（143,251,981 字节）。[发布说明](https://github.com/chuanliu0608chao-cell/-agent/releases/tag/v5.2.5) 里是同一行。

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
| `core/` | 诊断、白名单动作、驱动、扫描、共享 |
| `web_api/` | 前端调用的桥接接口 |
| `frontend-react/` | React 界面 |
| `ai/` | 对话和本机单机 |
| `launcher.py` | 单文件启动器 |
| `data/knowledge/` | 错误码和维修说明 |
| `tests/` | 测试 |

构建结果、每台电脑自己的配置，以及带模型 Key 的 `provision.json` 不进 git。公开发布的安装包不含预置 Key。
