@echo off
title PMST Insights dashboard
cd /d "%~dp0"
start "" http://127.0.0.1:8765
"D:\pmst-services\automation\venv\Scripts\python.exe" insights.py serve
