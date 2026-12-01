@echo off
chcp 65001 >nul
title Painel do robo
cd /d "%~dp0"
start "" http://localhost:8050
python abrir_painel.py
echo.
pause
