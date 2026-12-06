@echo off
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*indian-equity-paper-trader*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
echo Stopped Indian Share Market Watcher & Server.
