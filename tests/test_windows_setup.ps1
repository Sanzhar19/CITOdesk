param([Parameter(Mandatory=$true)][string]$PythonExe)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
. (Join-Path $root 'tools\windows_setup.ps1')
$script:CitoLog=$null
$script:passed=0
function Assert-Cito($Condition,$Message) {
    if (-not $Condition) { throw $Message }
    $script:passed++
}
$workspace=Join-Path ([IO.Path]::GetTempPath()) ('citodesk-setup-test-'+[Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $workspace | Out-Null
try {
    $info=Get-CitoPythonInfo $PythonExe
    Assert-Cito ($null -ne $info -and $info.bits -eq 64) 'Compatible Python was rejected'
    $stub=Join-Path $workspace 'python-store-stub.cmd'
    Set-Content -LiteralPath $stub -Value "@echo off`r`nexit /b 9009" -Encoding ASCII
    Assert-Cito ($null -eq (Get-CitoPythonInfo $stub)) 'A missing-Python stub was accepted'
    $wrong=Join-Path $workspace 'python-wrong-version.cmd'
    Set-Content -LiteralPath $wrong -Value '@echo off', 'echo {"executable":"C:\\Windows\\System32\\cmd.exe","major":3,"minor":15,"bits":64,"machine":"AMD64"}' -Encoding ASCII
    Assert-Cito ($null -eq (Get-CitoPythonInfo $wrong)) 'An unsupported Python version was accepted'

    $script:installs=0
    function Find-CitoPython { param($ProjectRoot) return $null }
    function Install-CitoPython { param($CacheDirectory) $script:installs++; return [pscustomobject]@{executable='downloaded-python.exe'} }
    $selected=Ensure-CitoPython $root $workspace
    Assert-Cito ($script:installs -eq 1 -and $selected.executable -eq 'downloaded-python.exe') 'Missing Python did not trigger installation'
    function Find-CitoPython { param($ProjectRoot) return [pscustomobject]@{executable='existing-python.exe'} }
    $selected=Ensure-CitoPython $root $workspace
    Assert-Cito ($script:installs -eq 1 -and $selected.executable -eq 'existing-python.exe') 'Existing Python was unnecessarily replaced'

    . (Join-Path $root 'tools\windows_setup.ps1')
    $script:processArguments=''
    function Get-CitoSignedDownload { param($Url,$Destination,$Publisher) return $Destination }
    function Start-Process {
        param($FilePath,$ArgumentList,$WindowStyle,[switch]$Wait,[switch]$PassThru,$Verb)
        $script:processArguments=$ArgumentList
        return [pscustomobject]@{ExitCode=0}
    }
    Install-CitoMicrosoftComponent 'https://example.test/test.msi' $workspace 'test.msi' 'IACCEPTSQLLOCALDBLICENSETERMS=YES'
    Assert-Cito ($script:processArguments -like '*/quiet*' -and $script:processArguments -like '*IACCEPTSQLLOCALDBLICENSETERMS=YES*') 'MSI command is incorrect'

    . (Join-Path $root 'tools\windows_setup.ps1')
    $script:lookups=0
    $script:components=0
    $script:commands=@()
    function Find-CitoLocalDb { $script:lookups++; if ($script:lookups -gt 1) { return $stub }; return $null }
    function Get-ItemProperty { param($LiteralPath,$ErrorAction) return [pscustomobject]@{Installed=1} }
    function Install-CitoMicrosoftComponent { param($Url,$CacheDirectory,$FileName,$Properties) $script:components++ }
    function Invoke-CitoCommand { param($Executable,$Arguments) $script:commands += ($Arguments -join ' ') }
    Ensure-CitoLocalDb $workspace $PythonExe
    Assert-Cito ($script:components -eq 1) 'Missing LocalDB was not installed'
    Assert-Cito (($script:commands | Where-Object { $_ -like '*tools.localdb_setup*--executable*' }).Count -eq 1) 'LocalDB verification helper was not called'
    Assert-Cito (-not ($script:commands | Where-Object {$_ -match 'delete|stop'})) 'Setup attempted to remove an instance'
    $script:components=0
    function Get-ItemProperty { param($LiteralPath,$ErrorAction) return $null }
    Ensure-CitoRuntime $workspace
    Assert-Cito ($script:components -eq 1) 'Missing Visual C++ Runtime was not installed before Qt imports'
    function Get-ItemProperty { param($LiteralPath,$ErrorAction) return [pscustomobject]@{Installed=1} }
    Ensure-CitoRuntime $workspace
    Assert-Cito ($script:components -eq 1) 'Installed Visual C++ Runtime was unnecessarily replaced'

    $script:commands=@()
    $script:localdbCalls=0
    function Ensure-CitoLocalDb { param($CacheDirectory,$PythonExe) $script:localdbCalls++ }
    function Get-CitoDatabaseProbe { param($PythonExe) return [pscustomobject]@{status='localdb_needed'} }
    Initialize-CitoDatabase $PythonExe $workspace
    Assert-Cito ($script:localdbCalls -eq 1 -and ($script:commands -contains '-m tools.setup_database --initialize --use-localdb')) 'Missing SQL Server did not trigger LocalDB preparation'
    Assert-Cito ($script:commands[-1] -eq '-m tools.check_database') 'Setup did not validate the actual database'

    $script:commands=@()
    function Get-CitoDatabaseProbe { param($PythonExe) return [pscustomobject]@{status='ready'} }
    Initialize-CitoDatabase $PythonExe $workspace
    Assert-Cito ($script:localdbCalls -eq 1 -and ($script:commands -contains '-m tools.setup_database --initialize')) 'Existing SQL Server was replaced'
    $script:commands=@()
    function Get-CitoDatabaseProbe { param($PythonExe) return [pscustomobject]@{status='remote_error';message='remote unavailable'} }
    $failed=$false
    try { Initialize-CitoDatabase $PythonExe $workspace } catch { $failed=$true }
    Assert-Cito ($failed -and $script:commands.Count -eq 0) 'Remote server failure was ignored'
    Write-Host "Windows bootstrap checks passed: $script:passed"
} finally {
    # Удаляем только собственные тестовые файлы в проверенной временной папке.
    $resolved=[IO.Path]::GetFullPath($workspace)
    $allowed=[IO.Path]::GetFullPath([IO.Path]::GetTempPath())
    if ($resolved.StartsWith($allowed,[StringComparison]::OrdinalIgnoreCase) -and ([IO.Path]::GetFileName($resolved)).StartsWith('citodesk-setup-test-')) {
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}
