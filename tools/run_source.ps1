$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'windows_setup.ps1')
$info=Find-CitoPython $projectRoot
if($null -eq $info){Write-Host 'Для изменения кода сначала выполните install.cmd -Source.';exit 1}
$pythonw=Join-Path (Split-Path -Parent $info.executable) 'pythonw.exe'
& $info.executable -c 'from PySide6.QtWidgets import QApplication; import pyodbc,dotenv' 2>$null
if($LASTEXITCODE -ne 0){Write-Host 'Не хватает библиотек для запуска исходников. Выполните install.cmd -Source.';exit 1}
if(-not (Test-Path -LiteralPath $pythonw)){Write-Host 'Не найден pythonw.exe. Выполните install.cmd -Source.';exit 1}
Start-Process -FilePath $pythonw -ArgumentList ('"'+(Join-Path $projectRoot 'main.py')+'"') -WorkingDirectory $projectRoot -WindowStyle Hidden
exit 0
