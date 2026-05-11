@echo off
setlocal
cd /d "%~dp0"

set "PY_CMD=python"
where python >nul 2>nul
if errorlevel 1 (
  where py >nul 2>nul
  if errorlevel 1 (
    echo Python was not found in PATH.
    echo Install Python 3.10+ and try again.
    echo.
    pause
    exit /b 1
  )
  set "PY_CMD=py -3"
)

%PY_CMD% bootstrap.py --launch-web
set EXIT_CODE=%ERRORLEVEL%

if not "%EXIT_CODE%"=="0" (
  echo.
  echo Failed to start the X9 web control center.
  echo Please check the error output above.
)

echo.
pause
