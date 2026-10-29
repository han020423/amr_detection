@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
    echo Project Python not found: .venv\Scripts\python.exe
    pause
    popd
    exit /b 1
)
".venv\Scripts\python.exe" -X utf8 "scripts\predict_har.py" %*
set "HAR_EXIT=%ERRORLEVEL%"
if not "%HAR_EXIT%"=="0" pause
popd
exit /b %HAR_EXIT%
