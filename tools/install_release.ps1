param([switch]$Demo,[switch]$CheckDisk)
if($CheckDisk){ & (Join-Path $PSScriptRoot 'install_windows.ps1') -CheckDisk; exit $LASTEXITCODE }
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
$cache=Join-Path $projectRoot '.setup'
New-Item -ItemType Directory -Path $cache -Force | Out-Null
$script:CitoLog=Join-Path $cache 'install.log'
. (Join-Path $PSScriptRoot 'windows_setup.ps1')

function Invoke-ReleaseCommand {
    param([string[]]$Options)
    $executable=Join-Path $projectRoot 'CITOdesk.exe'
    $parameters=@{FilePath=$executable;WorkingDirectory=$projectRoot;ArgumentList=$Options;Wait=$true;PassThru=$true;WindowStyle='Hidden'}
    $process=Start-Process @parameters
    $resultPath=Join-Path $cache 'setup-result.json'
    if(-not (Test-Path -LiteralPath $resultPath)){throw 'Нет результата настройки. Распакуйте архив полностью.'}
    $result=Get-Content -LiteralPath $resultPath -Encoding UTF8 -Raw | ConvertFrom-Json
    if($process.ExitCode -ne 0 -or $result.status -eq 'error'){throw $result.message}
    return $result
}

try {
    if(-not (Test-Path -LiteralPath (Join-Path $projectRoot 'CITOdesk.exe'))){throw 'Готовая сборка CITOdesk.exe не найдена. Для исходников используйте tools/install_windows.ps1.'}
    if(-not (Test-Path -LiteralPath (Join-Path $projectRoot '.env'))){Copy-Item -LiteralPath (Join-Path $projectRoot '.env.example') -Destination (Join-Path $projectRoot '.env')}
    Write-CitoSetup 'CITOdesk: Python и библиотеки уже включены. Проверяется только SQL Server.'
    $probe=Invoke-ReleaseCommand @('--setup-probe')
    if($probe.status -eq 'missing_driver'){
        Ensure-CitoRuntime $cache
        Install-CitoMicrosoftComponent 'https://go.microsoft.com/fwlink/?linkid=2378279&clcid=0x409' $cache 'msodbcsql18.msi' 'IACCEPTMSODBCSQLLICENSETERMS=YES ADDLOCAL=ALL'
        $probe=Invoke-ReleaseCommand @('--setup-probe')
    }
    if($probe.status -eq 'localdb_needed'){
        $command=Find-CitoLocalDb
        if($null -eq $command){
            Ensure-CitoRuntime $cache
            Install-CitoMicrosoftComponent 'https://download.microsoft.com/download/3/8/d/38de7036-2433-4207-8eae-06e247e17b25/SqlLocalDB.msi' $cache 'SqlLocalDB.msi' 'IACCEPTSQLLOCALDBLICENSETERMS=YES'
            $command=Find-CitoLocalDb
        }
        if($null -eq $command){throw 'LocalDB не найден после установки. Перезапустите Windows.'}
        Invoke-ReleaseCommand @('--setup-localdb',('"'+$command+'"')) | Out-Null
        Invoke-ReleaseCommand @('--setup-initialize','--use-localdb') | Out-Null
    } elseif($probe.status -in @('ready','create_schema')){
        Invoke-ReleaseCommand @('--setup-initialize') | Out-Null
    } else {throw $probe.message}
    if($Demo){
        Write-CitoSetup 'Подготавливается отдельная SQL-демобаза с вымышленными данными. Рабочая база сохраняется.'
        Invoke-ReleaseCommand @('--setup-demo') | Out-Null
        Write-CitoSetup 'Демоверсия: run.cmd --demo. Логин admin@demo.test; пароль DemoClinic123.'
    }
    Write-CitoSetup 'Готово. Запустите run.cmd или CITOdesk.exe. Повторная установка при каждом запуске не нужна.'
    exit 0
} catch {
    Write-CitoSetup ('Установка не завершена: '+$_.Exception.Message)
    Write-CitoSetup 'Подробности: .setup/install.log. Настройки почты и ИИ сохранены.'
    exit 1
}
