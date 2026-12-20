@echo off
rem Start the LED rotation hidden in the background (restarts it if already running).
call "%~dp0stop-display.cmd"
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0rotation.py"
echo LED rotation started. Log: %~dp0rotation.log
