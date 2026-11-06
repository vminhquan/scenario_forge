@echo off
pushd "%~dp0"
call scripts\_pyrun.cmd scripts\sync_ai_log.py %*
set "ailog_result=%ERRORLEVEL%"
popd
exit /b %ailog_result%
