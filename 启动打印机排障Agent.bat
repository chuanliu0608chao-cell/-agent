@echo off
chcp 936 >nul
cd /d "%~dp0"
title 打印机排障 Agent

rem 优先使用打包产物，没有则回退源码模式（需要 Python 与前端构建产物）
if exist "dist\PrinterAgentWeb.exe" (
    start "" "dist\PrinterAgentWeb.exe"
    exit /b 0
)

if not exist "C:\Python312\python.exe" (
    echo [错误] 未找到 dist\PrinterAgentWeb.exe，且本机没有 C:\Python312\python.exe
    echo 请把 dist 目录下的 PrinterAgentWeb.exe 与 PrinterAgentHelper.exe 与本文件放在一起
    pause
    exit /b 1
)

echo 正在以源码模式启动（未找到 dist\PrinterAgentWeb.exe）...
"C:\Python312\python.exe" app_web.py
if errorlevel 1 (
    echo.
    echo 程序异常退出，按任意键关闭...
    pause >nul
)
