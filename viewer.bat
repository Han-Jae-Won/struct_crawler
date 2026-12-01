@echo off
cd /d "%~dp0"
C:\Python312\python.exe viewer.py
if errorlevel 1 pause
