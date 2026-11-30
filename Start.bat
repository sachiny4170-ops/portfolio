@echo off
cd /d "%~dp0"
title Sachin Yadav Portfolio Server
echo ====================================================
echo   Starting Sachin Yadav Portfolio Server...
echo ====================================================
pip install -r requirements.txt >nul 2>&1
start "" "http://127.0.0.1:5000"
python server.py
pause
