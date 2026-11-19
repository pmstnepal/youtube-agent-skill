@echo off
rem Opens the PMST Insights dashboard. The server normally runs on its own (task "PMST insights dashboard",
rem starts at logon, restarted within 5 minutes if it stops); this starts it now if it is not up.
cd /d "%~dp0"
schtasks /run /tn "PMST insights dashboard" >nul 2>&1 || start "" "D:\pmst-services\automation\venv\Scripts\pythonw.exe" insights.py serve
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:8765
