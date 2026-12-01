@echo off
chcp 65001 >nul
title Robo de trading
cd /d "%~dp0"
python iniciar_robo.py
echo.
pause
