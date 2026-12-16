@echo off
setlocal
cd /d "%~dp0"
py -3.12 -B -X utf8 verify.py
if errorlevel 1 pause
