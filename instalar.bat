@echo off
chcp 65001 >nul
title Alexa UI Kit - Instalador
cd /d "%~dp0"
echo.
echo  ============================================
echo   Alexa UI Kit - instalacao em 1 clique
echo  ============================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1"
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" (
  echo  Instalacao concluida com sucesso.
) else (
  echo  A instalacao terminou com erro ^(codigo %RC%^). Veja as mensagens acima.
)
echo.
pause
exit /b %RC%
