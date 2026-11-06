@echo off
REM Cross-platform Python launcher for AI log hooks (Windows cmd.exe).
REM Tries working launchers, then the bundled Codex Python runtime.
REM Windows App Execution Aliases may exist without an installed Python.
REM Exits 0 silently if no Python is found - hooks must never block the AI tool.

py -3 -c "import sys" >nul 2>nul
if %ERRORLEVEL%==0 (
  py -3 %*
  exit /b
)

python -c "import sys" >nul 2>nul
if %ERRORLEVEL%==0 (
  python %*
  exit /b
)

python3 -c "import sys" >nul 2>nul
if %ERRORLEVEL%==0 (
  python3 %*
  exit /b
)

for /d %%D in ("%USERPROFILE%\.cache\codex-runtimes\*") do (
  if exist "%%~fD\dependencies\python\python.exe" (
    "%%~fD\dependencies\python\python.exe" %*
    exit /b
  )
)

exit /b 0
