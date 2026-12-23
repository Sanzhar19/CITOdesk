[CmdletBinding()]
param([switch]$CheckOnly, [switch]$SkipDatabase, [switch]$DatabaseOnly, [switch]$CheckDisk, [switch]$Demo)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding($false)
$OutputEncoding = New-Object Text.UTF8Encoding($false)
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $ProjectRoot
. (Join-Path $PSScriptRoot 'windows_setup.ps1')
$script:CitoLog = $null
try {
    if (-not [Environment]::Is64BitOperatingSystem -or [Environment]::OSVersion.Version.Major -lt 10) { throw 'Нужна 64-разрядная Windows 10 или Windows 11.' }
    if ($CheckDisk) {
        Write-Host 'Проверка размера сектора диска LocalDB. Параметры Windows не изменяются.'
        $volume = [IO.Path]::GetPathRoot($env:LOCALAPPDATA).TrimEnd('\')
        & (Join-Path $env:SystemRoot 'System32\fsutil.exe') fsinfo sectorinfo $volume
        if ($LASTEXITCODE -ne 0) { Write-Host 'Откройте CMD от имени администратора в папке проекта и повторите: install.cmd -CheckDisk'; exit 1 }
        Write-Host 'Нужны PhysicalBytesPerSectorForAtomicity и PhysicalBytesPerSectorForPerformance. Значение больше 4096 несовместимо с SQL Server.'
        exit 0
    }
    if ($CheckOnly) {
        $info = Find-CitoPython $ProjectRoot
        if ($null -eq $info) { Write-Host 'Совместимый Python не найден. Обычный запуск install.cmd установит его автоматически.'; exit 2 }
        Write-Host "Python найден: $($info.executable) (3.$($info.minor), 64-bit)"
        exit 0
    }
    $cache = Join-Path $ProjectRoot '.setup'
    New-Item -ItemType Directory -Path $cache -Force | Out-Null
    $script:CitoLog = Join-Path $cache 'install.log'
    Add-Content -LiteralPath $script:CitoLog -Value "`r`nCITOdesk setup $(Get-Date -Format s) DatabaseOnly=$DatabaseOnly" -Encoding UTF8
    Write-CitoSetup 'CITOdesk: установка Python, библиотек и локальной базы SQL Server.'
    Write-CitoSetup 'Перед установкой распакуйте ZIP целиком. Для загрузки компонентов нужен интернет.'
    $venvDirectory = Join-Path $ProjectRoot '.venv'
    $venvPython = Join-Path $venvDirectory 'Scripts\python.exe'
    if ($DatabaseOnly) {
        if ($null -eq (Get-CitoPythonInfo $venvPython)) { throw 'Python проекта не работает. Запустите install.cmd без параметров.' }
        Invoke-CitoCommand $venvPython @('-c', 'import pyodbc,dotenv')
        Write-CitoSetup 'Восстановление базы: повторная установка Python и библиотек не требуется.'
    } else {
        $info = Ensure-CitoPython $ProjectRoot $cache
        Write-CitoSetup "Python: $($info.executable)"
        if ($null -eq (Get-CitoPythonInfo $venvPython)) {
            if (Test-Path -LiteralPath $venvDirectory) {
                # Сохраняем перенесённое или повреждённое окружение, не удаляя его.
                Rename-Item -LiteralPath $venvDirectory -NewName ('.venv.backup.' + [Guid]::NewGuid().ToString('N').Substring(0,8))
            }
            Write-CitoSetup 'Создание локального окружения .venv...'
            Invoke-CitoCommand $info.executable @('-m', 'venv', $venvDirectory)
        }
        Invoke-CitoCommand $venvPython @('-m', 'ensurepip', '--upgrade')
        Write-CitoSetup 'Проверка и установка библиотек. Подробности сохраняются в .setup\pip.log...'
        Invoke-CitoCommand $venvPython @('-m', 'pip', '--disable-pip-version-check', '--no-input', '--quiet', '--log', (Join-Path $cache 'pip.log'), 'install', '-r', (Join-Path $ProjectRoot 'requirements.txt'))
        Ensure-CitoRuntime $cache
        Invoke-CitoCommand $venvPython @('-c', "from PySide6.QtWidgets import QApplication; import pyodbc,dotenv; import citodesk.app; print('Application imports: OK')")
    }
    $envPath = Join-Path $ProjectRoot '.env'
    if (-not (Test-Path -LiteralPath $envPath)) {
        Copy-Item -LiteralPath (Join-Path $ProjectRoot '.env.example') -Destination $envPath
        Write-CitoSetup 'Создан .env из шаблона. Почту и ключ ИИ заполните по README.md.'
    } else { Write-CitoSetup 'Существующий .env сохранён; почта, пароли и ключ ИИ не заменяются.' }
    if (-not $SkipDatabase) {
        Initialize-CitoDatabase $venvPython $cache
    } else { Write-CitoSetup 'Настройка SQL Server пропущена по параметру -SkipDatabase.' }
    if ($Demo) {
        Write-CitoSetup 'Подготавливается отдельная учебная база с вымышленными данными. Рабочая база сохраняется.'
        Invoke-CitoCommand $venvPython @('-m', 'tools.demo_database')
        Write-CitoSetup 'Учебный вход: admin@demo.test; пароль DemoClinic123.'
    }
    Write-CitoSetup ''
    Write-CitoSetup 'Готово. Для запуска приложения откройте run.cmd.'
    Write-CitoSetup 'SSMS для работы приложения не обязателен. Данные нового компьютера хранятся в его собственной базе.'
    exit 0
} catch {
    Write-Host ''
    Write-CitoSetup ('Установка не завершена: ' + $_.Exception.Message)
    Write-CitoSetup 'Распакуйте архив полностью, проверьте интернет и разрешения Windows, затем повторите install.cmd.'
    Write-CitoSetup 'Если ошибка повторяется, передайте файл .setup\install.log.'
    exit 1
}
