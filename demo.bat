@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title CoProfessor Assistant - demo
chcp 65001 >nul 2>&1

if exist "%~dp0runtime\python.exe" goto :portable
rem ---- locate Python 3.10+ ------------------------------------------------
set "PY="
for %%C in ("py -3" "python" "python3" "%USERPROFILE%\anaconda3\python.exe" "%USERPROFILE%\miniconda3\python.exe" "C:\ProgramData\anaconda3\python.exe" "C:\ProgramData\miniconda3\python.exe" "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" "%LOCALAPPDATA%\Programs\Python\Python310\python.exe") do (
  if not defined PY (
    %%~C -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1 && set "PY=%%~C"
  )
)
if not defined PY (
  echo.
  echo  Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/
  echo  ^(tick "Add python.exe to PATH"^), then run demo.bat again.
  echo.
  pause
  exit /b 1
)

rem ---- everything else (venv, deps, data, seed, server) is in bootstrap.py, with a live progress bar
%PY% scripts\bootstrap.py %*
set "RC=%ERRORLEVEL%"
goto :end

:portable
"%~dp0runtime\python.exe" scripts\bootstrap.py %*
set "RC=%ERRORLEVEL%"

:end
if not "%RC%"=="0" (
  echo.
  echo  Something went wrong ^(exit code %RC%^). Scroll up for details.
  pause
)
endlocal & exit /b %RC%
