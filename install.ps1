$ErrorActionPreference = "Stop"
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (!(Test-Path (Join-Path $PSScriptRoot "scopedesk\__main__.py"))) {
    throw "The scopedesk folder is missing. Extract the complete project first."
}
if (!(Test-Path $python)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        py -3 -m venv (Join-Path $PSScriptRoot ".venv")
    } else {
        python -m venv (Join-Path $PSScriptRoot ".venv")
    }
    if ($LASTEXITCODE -ne 0) { throw "Could not create the Python environment." }
}
& $python -m pip install "${PSScriptRoot}[full]"
if ($LASTEXITCODE -ne 0) { throw "ScopeDesk installation failed." }
Write-Output "Start ScopeDesk with & `"$python`" -m scopedesk --tui"
