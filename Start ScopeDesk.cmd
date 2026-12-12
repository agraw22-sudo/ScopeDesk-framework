@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist "scopedesk\__main__.py" (
    echo Extract the full ScopeDesk ZIP first. The scopedesk folder is missing.
    pause
    popd
    exit /b 1
)
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m scopedesk %*
) else (
    where py >nul 2>nul
    if errorlevel 1 (
        python -m scopedesk %*
    ) else (
        py -3 -m scopedesk %*
    )
)
set "result=%errorlevel%"
if not "%result%"=="0" (
    echo Check that Python 3.10 or newer is installed.
    pause
)
popd
exit /b %result%
