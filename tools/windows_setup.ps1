# Shared Windows bootstrap functions. Python is not needed to run this file.
function Get-CitoPythonInfo {
    param([string]$Executable, [string[]]$PrefixArguments = @())
    try {
        $probe = "import json,sys,struct,platform; print(json.dumps({'executable':sys.executable,'major':sys.version_info[0],'minor':sys.version_info[1],'bits':struct.calcsize('P')*8,'machine':platform.machine()}))"
        $previousPreference = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        $lines = @(& $Executable @PrefixArguments -c $probe 2>$null)
        $code = $LASTEXITCODE
        $ErrorActionPreference = $previousPreference
        if ($code -ne 0 -or $lines.Count -eq 0) { return $null }
        $info = ([string]$lines[-1]) | ConvertFrom-Json
        if ($info.major -ne 3 -or $info.minor -lt 11 -or $info.minor -gt 14 -or $info.bits -ne 64) { return $null }
        if ($info.machine -notin @('AMD64', 'x86_64')) { return $null }
        if (-not (Test-Path -LiteralPath $info.executable -PathType Leaf)) { return $null }
        return $info
    } catch { return $null } finally {
        if ($null -ne $previousPreference) { $ErrorActionPreference = $previousPreference }
    }
}

function Find-CitoPython {
    param([string]$ProjectRoot)
    $existing = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $existing) {
        $info = Get-CitoPythonInfo $existing
        if ($null -ne $info) { return $info }
    }
    $launcher = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $launcher) {
        foreach ($version in @('-3.14', '-3.13', '-3.12', '-3.11')) {
            $info = Get-CitoPythonInfo $launcher.Source @($version)
            if ($null -ne $info) { return $info }
        }
    }
    foreach ($name in @('python.exe', 'python3.exe')) {
        foreach ($command in @(Get-Command $name -CommandType Application -All -ErrorAction SilentlyContinue)) {
            $info = Get-CitoPythonInfo $command.Source
            if ($null -ne $info) { return $info }
        }
    }
    $candidates = @()
    foreach ($registryRoot in @('HKCU:\Software\Python\PythonCore', 'HKLM:\Software\Python\PythonCore')) {
        foreach ($versionKey in @(Get-ChildItem -LiteralPath $registryRoot -ErrorAction SilentlyContinue)) {
            $installKey = Get-Item -LiteralPath ($versionKey.PSPath + '\InstallPath') -ErrorAction SilentlyContinue
            if ($null -ne $installKey) {
                $folder = $installKey.GetValue('')
                if ($folder) { $candidates += Join-Path $folder 'python.exe' }
            }
        }
    }
    foreach ($parent in @((Join-Path $env:LOCALAPPDATA 'Programs\Python'), (Join-Path $env:LOCALAPPDATA 'Python'))) {
        foreach ($folder in @(Get-ChildItem -LiteralPath $parent -Directory -ErrorAction SilentlyContinue)) {
            $candidates += Join-Path $folder.FullName 'python.exe'
        }
    }
    foreach ($minor in @(14, 13, 12, 11)) {
        $candidates += Join-Path $env:ProgramFiles "Python3$minor\python.exe"
        $candidates += "C:\Python3$minor\python.exe"
    }
    foreach ($candidate in @($candidates | Select-Object -Unique)) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            $info = Get-CitoPythonInfo $candidate
            if ($null -ne $info) { return $info }
        }
    }
    return $null
}

function Write-CitoSetup {
    param([string]$Text)
    Write-Host $Text
    if ($script:CitoLog) { Add-Content -LiteralPath $script:CitoLog -Value $Text -Encoding UTF8 }
}

function Invoke-CitoCommand {
    param([string]$Executable, [string[]]$Arguments)
    $savedPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        & $Executable @Arguments 2>&1 | ForEach-Object { Write-CitoSetup ([string]$_) }
        $code = $LASTEXITCODE
    } finally { $ErrorActionPreference = $savedPreference }
    if ($code -ne 0) { throw "Команда завершилась с кодом $code. Подробности: .setup\install.log" }
}

function Get-CitoSignedDownload {
    param([string]$Url, [string]$Destination, [string]$Publisher)
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = 'SilentlyContinue'
    if (Test-Path -LiteralPath $Destination) {
        $cachedSignature=Get-AuthenticodeSignature -LiteralPath $Destination
        if($cachedSignature.Status -eq 'Valid' -and $null -ne $cachedSignature.SignerCertificate -and $cachedSignature.SignerCertificate.Subject -like "*$Publisher*") {
            Write-CitoSetup "Используется уже скачанный установщик: $([IO.Path]::GetFileName($Destination))"
            return $Destination
        }
    }
    Write-CitoSetup "Скачивание: $([IO.Path]::GetFileName($Destination))"
    Invoke-WebRequest -Uri $Url -OutFile $Destination -UseBasicParsing -TimeoutSec 300
    $signature = Get-AuthenticodeSignature -LiteralPath $Destination
    if ($signature.Status -ne 'Valid' -or $null -eq $signature.SignerCertificate -or $signature.SignerCertificate.Subject -notlike "*$Publisher*") {
        throw 'Не удалось подтвердить цифровую подпись установщика. Файл не будет запущен. Проверьте интернет и дату Windows.'
    }
    return $Destination
}

function Install-CitoPython {
    param([string]$CacheDirectory)
    $version = '3.13.17'
    $destination = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313'
    $installer = Get-CitoSignedDownload "https://www.python.org/ftp/python/$version/python-$version-amd64.exe" (Join-Path $CacheDirectory "python-$version-amd64.exe") 'Python Software Foundation'
    Write-CitoSetup 'Устанавливается Python для текущего пользователя. Дождитесь завершения.'
    $arguments = "/quiet InstallAllUsers=0 TargetDir=`"$destination`" Include_pip=1 Include_launcher=0 Include_test=0 Include_doc=0 Include_tcltk=0 PrependPath=0 Shortcuts=0 /log `"$(Join-Path $CacheDirectory 'python-install.log')`""
    $process = Start-Process -FilePath $installer -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
    if ($process.ExitCode -notin @(0, 3010)) { throw "Установка Python не завершена: код $($process.ExitCode). См. .setup\python-install.log" }
    $info = Get-CitoPythonInfo (Join-Path $destination 'python.exe')
    if ($null -eq $info) { throw 'После установки Python не запускается. Перезапустите Windows и повторите install.cmd.' }
    return $info
}

function Ensure-CitoPython {
    param([string]$ProjectRoot, [string]$CacheDirectory)
    $info = Find-CitoPython $ProjectRoot
    if ($null -eq $info) { $info = Install-CitoPython $CacheDirectory }
    return $info
}

function Install-CitoMicrosoftComponent {
    param([string]$Url, [string]$CacheDirectory, [string]$FileName, [string]$Properties = '')
    $installer = Get-CitoSignedDownload $Url (Join-Path $CacheDirectory $FileName) 'Microsoft Corporation'
    $log = Join-Path $CacheDirectory ($FileName + '.log')
    if ($FileName.EndsWith('.msi')) {
        $executable = Join-Path $env:SystemRoot 'System32\msiexec.exe'
        $arguments = "/i `"$installer`" /quiet /norestart $Properties /L*v `"$log`""
    } else {
        $executable = $installer
        $arguments = "/install /quiet /norestart /log `"$log`""
    }
    Write-CitoSetup "Установка $FileName. Windows может запросить разрешение администратора."
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    $parameters = @{ FilePath=$executable; ArgumentList=$arguments; WindowStyle='Hidden'; Wait=$true; PassThru=$true }
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { $parameters.Verb = 'RunAs' }
    $process = Start-Process @parameters
    if ($process.ExitCode -eq 3010) { Write-CitoSetup 'Компонент установлен. Windows может потребовать перезагрузку.' }
    if ($process.ExitCode -notin @(0, 3010, 1638)) { throw "Установка $FileName не завершена: код $($process.ExitCode). Подробности: $log" }
}

function Find-CitoLocalDb {
    $command = Get-Command SqlLocalDB.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $command) { return $command.Source }
    foreach ($version in @(180, 170, 160, 150)) {
        $candidate = Join-Path $env:ProgramFiles "Microsoft SQL Server\$version\Tools\Binn\SqlLocalDB.exe"
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    return $null
}

function Ensure-CitoRuntime {
    param([string]$CacheDirectory)
    $runtime = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64' -ErrorAction SilentlyContinue
    if ($null -eq $runtime -or $runtime.Installed -ne 1) {
        Install-CitoMicrosoftComponent 'https://aka.ms/vs/17/release/vc_redist.x64.exe' $CacheDirectory 'vc_redist.x64.exe'
    }
}

function Ensure-CitoLocalDb {
    param([string]$CacheDirectory, [string]$PythonExe)
    $command = Find-CitoLocalDb
    if ($null -eq $command) {
        Ensure-CitoRuntime $CacheDirectory
        Install-CitoMicrosoftComponent 'https://download.microsoft.com/download/3/8/d/38de7036-2433-4207-8eae-06e247e17b25/SqlLocalDB.msi' $CacheDirectory 'SqlLocalDB.msi' 'IACCEPTSQLLOCALDBLICENSETERMS=YES'
        $command = Find-CitoLocalDb
    }
    if ($null -eq $command) { throw 'SQL Server LocalDB не найден после установки. Перезагрузите Windows и повторите install.cmd.' }
    # SqlLocalDB.exe может вернуть 0 при ошибке. Проверяем список экземпляров
    # и настоящее ODBC-подключение; вывод декодируется отдельно от PowerShell.
    Invoke-CitoCommand $PythonExe @('-m', 'tools.localdb_setup', '--executable', $command)
}

function Get-CitoDatabaseProbe {
    param([string]$PythonExe)
    $json = (& $PythonExe -m tools.setup_database --probe | Out-String)
    if ($LASTEXITCODE -ne 0) { throw 'Не удалось проверить настройки базы. Запустите install.cmd; подробности в .setup\install.log.' }
    $probe = $json | ConvertFrom-Json
    if ($null -eq $probe -or $probe.status -notin @('ready', 'create_schema', 'missing_driver', 'localdb_needed', 'remote_error')) {
        throw 'Проверка базы вернула неизвестный результат. Распакуйте новую версию архива полностью.'
    }
    return $probe
}

function Initialize-CitoDatabase {
    param([string]$PythonExe, [string]$CacheDirectory)
    $probe = Get-CitoDatabaseProbe $PythonExe
    if ($probe.status -eq 'missing_driver') {
        Ensure-CitoRuntime $CacheDirectory
        Install-CitoMicrosoftComponent 'https://go.microsoft.com/fwlink/?linkid=2378279&clcid=0x409' $CacheDirectory 'msodbcsql18.msi' 'IACCEPTMSODBCSQLLICENSETERMS=YES ADDLOCAL=ALL'
        $probe = Get-CitoDatabaseProbe $PythonExe
    }
    if ($probe.status -eq 'localdb_needed') {
        Write-CitoSetup 'Локальный SQL Server недоступен. Подготавливается отдельный экземпляр CITOdesk LocalDB.'
        Ensure-CitoLocalDb $CacheDirectory $PythonExe
        Invoke-CitoCommand $PythonExe @('-m', 'tools.setup_database', '--initialize', '--use-localdb')
    } elseif ($probe.status -in @('ready', 'create_schema')) {
        Invoke-CitoCommand $PythonExe @('-m', 'tools.setup_database', '--initialize')
    } else {
        throw $probe.message
    }
    Invoke-CitoCommand $PythonExe @('-m', 'tools.check_database')
}
