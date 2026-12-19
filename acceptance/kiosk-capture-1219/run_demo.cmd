@echo off
setlocal
python -B -X utf8 "%~dp0run_demo.py" %*
set "DEMO_RC=%ERRORLEVEL%"
pause
exit /b %DEMO_RC%
