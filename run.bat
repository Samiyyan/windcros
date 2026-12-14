@echo off
REM Run Windcros from source (Windows). Installs nothing if deps are present.
cd /d "%~dp0"
python -m pip install -r requirements.txt
python src\main.py %*
