@echo off
cd /d "%~dp0"
C:\Python312\python.exe -m PyInstaller --noconfirm --onefile --windowed --name IndexViewer ^
 --distpath . --workpath build --specpath build ^
 --exclude-module numpy --exclude-module lxml --exclude-module html5lib ^
 --exclude-module chardet --exclude-module charset_normalizer --exclude-module cchardet viewer.py
if errorlevel 1 if not "%1"=="nopause" pause
