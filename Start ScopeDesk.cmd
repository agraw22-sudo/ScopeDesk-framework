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
    ".venv\Scripts\python.exe" -m scopedesk --tui %*
) else (
    where py >nul 2>nul
    if errorlevel 1 (
        python -m scopedesk --tui %*
    ) else (
        py -3 -m scopedesk --tui %*
    )
)
set "result=%errorlevel%"
if not "%result%"=="0" (
    echo Run install.ps1 to install the full interface, or start with --console.
    pause
)
popd
exit /b %result%
