@echo off
cd /d "%~dp0"
C:\Python312\python.exe -m PyInstaller --noconfirm --onefile --windowed --name IndexViewer ^
 --distpath . --workpath build --specpath build ^
 --exclude-module numpy --exclude-module lxml --exclude-module html5lib ^
 --exclude-module chardet --exclude-module charset_normalizer --exclude-module cchardet ^
 --exclude-module transformers --exclude-module torch --exclude-module tensorflow --exclude-module pandas --exclude-module scipy --exclude-module sklearn --exclude-module IPython --exclude-module matplotlib --exclude-module pytest --exclude-module rich --exclude-module grpc --exclude-module cryptography --exclude-module pyarrow --exclude-module onnxruntime --exclude-module tokenizers --exclude-module chromadb --exclude-module huggingface_hub --exclude-module sympy --exclude-module opentelemetry --exclude-module orjson --exclude-module uvloop viewer.py
if errorlevel 1 if not "%1"=="nopause" pause
