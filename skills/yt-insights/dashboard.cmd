@echo off
rem Same as the "PMST Insights" desktop icon: restart the dashboard server (no window) and open it.
start "" "D:\pmst-services\automation\venv\Scripts\pythonw.exe" "%~dp0insights.py" open
