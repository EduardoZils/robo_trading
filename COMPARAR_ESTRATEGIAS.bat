@echo off
chcp 65001 >nul
title Comparacao de estrategias
cd /d "%~dp0"
python iniciar_comparacao.py
echo.
pause
