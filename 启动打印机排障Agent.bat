@echo off
chcp 936 >nul
cd /d "%~dp0"
title 打印机排障 Agent

rem 优先使用打包版（客户现场无 Python 也可运行）；缺失时回退到源码模式
if exist "dist\PrinterAgent.exe" (
    start "" "dist\PrinterAgent.exe"
    exit /b 0
)

if not exist "C:\Python312\python.exe" (
    echo [错误] 未找到 dist\PrinterAgent.exe，且本机没有 C:\Python312\python.exe
    echo 请把 dist 目录下的 PrinterAgent.exe 与 PrinterAgentHelper.exe 与本文件放在一起。
    pause
    exit /b 1
)

echo 正在以源码模式启动（未找到 dist\PrinterAgent.exe）...
"C:\Python312\python.exe" main.py
if errorlevel 1 (
    echo.
    echo 程序异常退出。按任意键关闭...
    pause >nul
)
