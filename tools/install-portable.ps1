$ErrorActionPreference = "Stop"
$destination = Join-Path $env:LOCALAPPDATA "ScopeDesk"
if (!(Test-Path (Join-Path $PSScriptRoot "ScopeDesk.exe"))) {
    throw "Extract the complete portable ZIP first."
}
if ([IO.Path]::GetFullPath($destination) -eq [IO.Path]::GetFullPath($PSScriptRoot)) {
    throw "ScopeDesk is already in the installation directory."
}
New-Item -ItemType Directory -Path $destination -Force | Out-Null
Copy-Item -Path (Join-Path $PSScriptRoot "*") -Destination $destination -Recurse -Force
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "ScopeDesk.lnk"))
$shortcut.TargetPath = Join-Path $destination "ScopeDesk.exe"
$shortcut.WorkingDirectory = $destination
$shortcut.Save()
Write-Output "Installed to $destination. Open the ScopeDesk desktop shortcut."
