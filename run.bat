@echo off
cd /d "%~dp0"
C:\Python312\python.exe gui.py
if errorlevel 1 pause
