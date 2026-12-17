@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
if not exist "%~dp0魔力脚本.exe" (
    echo 请将此脚本与魔力脚本.exe 放在同一发布目录。
    pause
    exit /b 1
)
start "" /D "%~dp0." "%~dp0魔力脚本.exe" --bounty
