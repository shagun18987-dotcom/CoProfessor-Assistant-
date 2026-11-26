@echo off
cd /d "%~dp0"
call demo.bat --no-run
if exist "runtime\python.exe" ( set "PYTHONHOME=%~dp0runtime" & set "PATH=%~dp0runtime;%~dp0runtime\Library\bin;%PATH%" & "runtime\python.exe" scripts\eval_rag.py --k 5 ) else ( ".venv\Scripts\python.exe" scripts\eval_rag.py --k 5 )
pause
