@echo off
cd /d "%~dp0"
python "%~dp0..\coindcx-paper-trader\auto_start_bots.py"
echo Started Indian Share Market 15-Day Watcher & Dashboard (http://127.0.0.1:8768)
