@echo off
chcp 65001 >nul
title 纸上谈兵
cd /d "%~dp0"
python play.py %*
if errorlevel 9009 py -3 play.py %*
echo.
pause
