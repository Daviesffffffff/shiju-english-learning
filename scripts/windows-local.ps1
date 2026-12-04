param(
    [ValidateSet('Start', 'Stop', 'Status', 'Restart')]
    [string] $Action = 'Start',
    [switch] $SeedExample
)

$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$runner = Join-Path $project '.venv\Scripts\python.exe'
$runtime = Join-Path $project '.local\windows'
$stateFile = Join-Path $runtime 'services.json'
$sessionKeyFile = Join-Path $runtime 'session-key'
$webUrl = 'http://127.0.0.1:8000'
$inboxUrl = 'http://127.0.0.1:8025'

if ($Action -eq 'Restart') {
    & $PSCommandPath -Action Stop
    $Action = 'Start'
}

$registry = @{}
if (Test-Path -LiteralPath $stateFile) {
    foreach ($entry in (Get-Content -Raw -LiteralPath $stateFile | ConvertFrom-Json)) {
        $instance = Get-Process -Id $entry.ProcessId -ErrorAction SilentlyContinue
        if ($instance -and $instance.StartTime.ToUniversalTime().Ticks.ToString() -eq $entry.StartedUtcTicks) {
            $registry[$entry.Name] = $entry
        }
    }
}

function Save-State {
    ConvertTo-Json -InputObject @($registry.Values) | Set-Content -LiteralPath $stateFile -Encoding UTF8
}

if ($Action -eq 'Status') {
    foreach ($name in @('inbox', 'web', 'scheduler')) {
        if ($registry.ContainsKey($name)) {
            '{0}: running (PID {1})' -f $name, $registry[$name].ProcessId
        } else {
            '{0}: stopped' -f $name
        }
    }
    return
}

if ($Action -eq 'Stop') {
    foreach ($name in @('scheduler', 'web', 'inbox')) {
        if ($registry.ContainsKey($name)) {
            & taskkill.exe /PID $registry[$name].ProcessId /T /F | Out-Null
            if ($LASTEXITCODE -ne 0 -and (Get-Process -Id $registry[$name].ProcessId -ErrorAction SilentlyContinue)) {
                throw "Unable to stop $name."
            }
            $registry.Remove($name)
            Save-State
        }
    }
    'Shiju local services stopped.'
    return
}

if (-not (Test-Path -LiteralPath $runner -PathType Leaf)) {
    throw 'Create .venv and install requirements.lock before starting Shiju.'
}

$null = New-Item -ItemType Directory -Path $runtime -Force
$configFile = Join-Path $runtime 'local.env'
if (-not (Test-Path -LiteralPath $configFile)) {
    Copy-Item -LiteralPath (Join-Path $project 'deploy\windows.local.env.example') -Destination $configFile
}
if (-not (Test-Path -LiteralPath $sessionKeyFile)) {
    $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $bytes = New-Object byte[] 48
        $generator.GetBytes($bytes)
        [System.IO.File]::WriteAllText($sessionKeyFile, [Convert]::ToBase64String($bytes))
    } finally {
        $generator.Dispose()
    }
}

$isolatedVariables = @(
    'POSTGRES_HOST', 'MAIL_PROFILE', 'SMTP_HOST', 'SMTP_MODE', 'SMTP_PORT', 'SMTP_USER', 'SMTP_PASSWORD',
    'SMTP_PASSWORD_FILE', 'MAIL_FROM', 'DEEPSEEK_API_KEY', 'DEEPSEEK_API_KEY_FILE', 'DEEPSEEK_MODEL',
    'KIMI_API_KEY', 'KIMI_API_KEY_FILE', 'KIMI_MODEL', 'KIMI_API_REGION', 'OPENAI_API_KEY', 'OPENAI_API_KEY_FILE',
    'OPENAI_MODEL', 'AI_ENDPOINT', 'AI_KEY', 'AI_KEY_FILE', 'AI_MODEL', 'AI_TIMEOUT'
)
$serviceEnvironment = @{
    SHIJU_DOTENV = $configFile
    SHIJU_WINDOWS_LOCAL = '1'
    APP_MODE = 'development'
    SECRET_KEY_FILE = $sessionKeyFile
    PUBLIC_BASE_URL = $webUrl
    LOCAL_DATA_ROOT = Join-Path $project '.local'
    PRIVATE_MEDIA_ROOT = Join-Path $project '.local\private'
    REDIS_URL = 'memory://'
    PYTHONUTF8 = '1'
    PYTHONUNBUFFERED = '1'
}
$previousEnvironment = @{}
foreach ($name in ($isolatedVariables + @($serviceEnvironment.Keys))) {
    $previousEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}

function Start-ServiceProcess([string] $Name, [string[]] $Arguments) {
    if ($registry.ContainsKey($Name)) {
        return
    }
    $process = Start-Process -FilePath $runner -WorkingDirectory $project -ArgumentList $Arguments `
        -RedirectStandardOutput (Join-Path $runtime "$Name.out.log") `
        -RedirectStandardError (Join-Path $runtime "$Name.err.log") -WindowStyle Hidden -PassThru
    $registry[$Name] = [pscustomobject]@{
        Name = $Name
        ProcessId = $process.Id
        StartedUtcTicks = $process.StartTime.ToUniversalTime().Ticks.ToString()
    }
    Save-State
}

function Wait-ForEndpoint([string] $Name, [string] $Url) {
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        try {
            $result = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
            if ($result.StatusCode -eq 200) {
                return
            }
        } catch {
            if (-not (Get-Process -Id $registry[$Name].ProcessId -ErrorAction SilentlyContinue)) {
                $log = Get-Content -LiteralPath (Join-Path $runtime "$Name.err.log") -Tail 12
                throw ($Name + ' exited: ' + ($log -join ' '))
            }
            Start-Sleep -Milliseconds 400
        }
    }
    throw "$Name is running but $Url did not become ready. See $runtime."
}

Push-Location -LiteralPath $project
try {
    foreach ($name in $isolatedVariables) {
        Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue
    }
    foreach ($setting in $serviceEnvironment.GetEnumerator()) {
        [Environment]::SetEnvironmentVariable($setting.Key, $setting.Value, 'Process')
    }
    if (-not $registry.ContainsKey('web')) {
        & $runner manage.py migrate --noinput
        if ($LASTEXITCODE -ne 0) { throw 'Database migration failed.' }
    }
    Start-ServiceProcess 'inbox' @('manage.py', 'dev_inbox')
    Wait-ForEndpoint 'inbox' "$inboxUrl/"
    Start-ServiceProcess 'web' @('manage.py', 'runserver', '127.0.0.1:8000', '--noreload')
    Wait-ForEndpoint 'web' "$webUrl/health/"
    Start-ServiceProcess 'scheduler' @('manage.py', 'run_scheduler')

    if ($SeedExample) {
        & $runner scripts/windows_preview_seed.py
        if ($LASTEXITCODE -ne 0) { throw 'The site started but example setup failed.' }
    }
    "Shiju: $webUrl/"
    "Local inbox: $inboxUrl/"
} finally {
    foreach ($setting in $previousEnvironment.GetEnumerator()) {
        if ($null -eq $setting.Value) {
            Remove-Item -LiteralPath ("Env:" + $setting.Key) -ErrorAction SilentlyContinue
        } else {
            [Environment]::SetEnvironmentVariable($setting.Key, $setting.Value, 'Process')
        }
    }
    Pop-Location
}
