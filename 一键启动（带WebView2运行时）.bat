@echo off
REM ============================================================
REM  打印机排障 Agent - 带 WebView2 运行时的一键启动脚本
REM  用法：把这个 .bat 和 PrinterAgent_Portable_v5.0.0.exe、
REM        Microsoft.WebView2.FixedVersionRuntime.* 放同一个目录，双击即可。
REM
REM  Windows 10 / 11：用下面的 159.x 运行时，无需改动。
REM  Windows 7 / 8.1：微软 WebView2 只支持到 109，
REM        请把 109.x 固定版运行时解压到本目录，并把下面路径
REM        里的文件夹名改成对应的 109.x 目录名后再双击。
REM ============================================================
set "PRINTER_AGENT_WEBVIEW2_RUNTIME=%~dp0Microsoft.WebView2.FixedVersionRuntime.159.0.4402.55.x64"
start "" "%~dp0PrinterAgent_Portable_v5.0.0.exe"
