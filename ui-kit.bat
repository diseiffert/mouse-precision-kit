@echo off
rem Alexa UI Kit - atalho para rodar comandos sem digitar o caminho do Python do .venv
rem Exemplos:  ui-kit self-test     ui-kit grid-shot     ui-kit grid-click G5.55
setlocal
set "KIT=%~dp0"
if not exist "%KIT%.venv\Scripts\python.exe" (
  echo [ERRO] O kit ainda nao foi instalado. De dois cliques em instalar.bat primeiro.
  exit /b 1
)
"%KIT%.venv\Scripts\python.exe" "%KIT%ui_kit.py" %*
exit /b %ERRORLEVEL%
