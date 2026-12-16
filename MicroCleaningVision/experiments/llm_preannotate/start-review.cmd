@echo off
cd /d "%~dp0"
py -3.12 -B -X utf8 launcher.py
if errorlevel 1 pause
