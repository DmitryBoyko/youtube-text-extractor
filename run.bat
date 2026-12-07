@echo off
setlocal
set "PYTHONPATH=%~dp0src"
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=py"
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
  "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m yte %*
) else (
  py -3.12 -m yte %*
)
