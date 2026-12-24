[CmdletBinding()]
param(
    [string]$WebUrl = "http://127.0.0.1:5173",
    [string]$ApiUrl = "http://127.0.0.1:8000"
)
$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$backendPath = Join-Path $repoRoot "envfix-backend"
$envPath = Join-Path $backendPath ".env"
$checks = [System.Collections.Generic.List[string]]::new()
$failures = [System.Collections.Generic.List[string]]::new()
function Pass([string]$message) {
    $checks.Add($message)
    Write-Host "[PASS] $message" -ForegroundColor Green
}
function Fail([string]$message) {
    $failures.Add($message)
    Write-Host "[FAIL] $message" -ForegroundColor Red
}
function Invoke-ComposeProbe([string[]]$Arguments, [string]$Description) {
    Push-Location $backendPath
    try {
        $output = & docker compose @Arguments 2>&1
        $exitCode = $LASTEXITCODE
    }
    finally { Pop-Location }
    if ($exitCode -ne 0) {
        Fail "$Description ($($output -join ' '))"
        return $false
    }
    Pass $Description
    return $true
}
Write-Host ""
Write-Host "EnvFix local stack verification" -ForegroundColor Cyan
Write-Host "Web: $WebUrl"
Write-Host "API: $ApiUrl"
Write-Host ""
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Fail "Docker CLI is not installed or not on PATH."
}
else {
    $null = & docker info 2>&1
    if ($LASTEXITCODE -eq 0) { Pass "Docker engine is reachable." }
    else { Fail "Docker engine is unavailable. Start Docker Desktop." }
}
if (Test-Path $envPath) {
    $envText = [System.IO.File]::ReadAllText($envPath)
    foreach ($key in @("ENVFIX_AUTH_SECRET", "ENVFIX_CREDENTIAL_ENCRYPTION_KEY", "POSTGRES_PASSWORD")) {
        $match = [regex]::Match($envText, "(?m)^$key=(.*)$")
        if ($match.Success -and $match.Groups[1].Value.Trim().Length -ge 24 -and $match.Groups[1].Value -notmatch "^replace-with") {
            Pass "Local secret $key is configured (value hidden)."
        }
        else { Fail "Local secret $key is missing or still a placeholder. Run scripts/start-local.ps1 again." }
    }
}
else { Fail "envfix-backend/.env is missing. Run scripts/start-local.ps1 first." }
if ($failures.Count -eq 0) {
    Push-Location $backendPath
    try {
        $running = @(& docker compose ps --services --filter "status=running" 2>&1)
        $composeExit = $LASTEXITCODE
    }
    finally { Pop-Location }
    if ($composeExit -eq 0) {
        foreach ($service in @("db", "cache", "api", "worker")) {
            if ($running -contains $service) { Pass "Compose service '$service' is running." }
            else { Fail "Compose service '$service' is not running." }
        }
        # A running container can still be stuck before the worker enters its poll loop.
        # Require the worker's own startup log marker, not just Docker's container state.
        $workerLogs = @(& docker compose logs --no-color --tail 100 worker 2>&1)
        $workerLogExit = $LASTEXITCODE
        if ($workerLogExit -eq 0 -and ($workerLogs -join "`n") -match "EnvFix task worker started:") {
            Pass "Durable task worker initialized and entered its polling loop."
        }
        else {
            Fail "Worker container is running but its startup marker was not found. Inspect: docker compose logs --tail 100 worker"
        }
    }
    else { Fail "Could not inspect Docker Compose services: $($running -join ' ')" }
    $null = Invoke-ComposeProbe -Arguments @("exec", "-T", "db", "pg_isready", "-U", "envfix", "-d", "envfix_analytics") -Description "PostgreSQL accepts connections."
    $null = Invoke-ComposeProbe -Arguments @("exec", "-T", "cache", "redis-cli", "ping") -Description "Redis responds to ping."
}
try {
    $health = Invoke-RestMethod -Uri ($ApiUrl.TrimEnd("/") + "/health") -TimeoutSec 8
    if ($health.status -eq "ok" -and $health.service -eq "envfix-api") { Pass "EnvFix API health endpoint responds." }
    else { Fail "API health endpoint returned an unexpected payload." }
}
catch { Fail "API health endpoint is unavailable: $($_.Exception.Message)" }
try {
    $ready = Invoke-RestMethod -Uri ($ApiUrl.TrimEnd("/") + "/ready") -TimeoutSec 8
    if ($ready.status -eq "ok" -and $ready.database -eq "ok" -and $ready.cache -eq "ok") {
        Pass "API can reach PostgreSQL and the configured Redis cache."
    }
    else { Fail "API readiness check did not confirm both PostgreSQL and Redis." }
}
catch { Fail "API readiness endpoint failed; check the Compose REDIS_URL and database connection: $($_.Exception.Message)" }
try {
    $openApi = Invoke-RestMethod -Uri ($ApiUrl.TrimEnd("/") + "/openapi.json") -TimeoutSec 10
    $routeCount = $openApi.paths.PSObject.Properties.Count
    if ($openApi.info.title -like "*EnvFix*" -and $routeCount -gt 10) { Pass "EnvFix API schema is served ($routeCount routes)." }
    else { Fail "API schema is reachable but does not look like the EnvFix API." }
}
catch { Fail "API schema endpoint is unavailable: $($_.Exception.Message)" }
try {
    $page = Invoke-WebRequest -Uri ($WebUrl.TrimEnd("/") + "/") -UseBasicParsing -TimeoutSec 8
    if ($page.StatusCode -eq 200 -and $page.Content -match "EnvFix" -and $page.Content -match "API_BASE") {
        Pass "EnvFix web app is served and includes its API configuration."
    }
    else { Fail "Web server responded, but the page does not look like the EnvFix app." }
}
catch { Fail "Web app is unavailable: $($_.Exception.Message)" }
Write-Host ""
Write-Host "Checks passed: $($checks.Count); failures: $($failures.Count)"
if ($failures.Count -gt 0) {
    Write-Host "For service logs, run from envfix-backend: docker compose logs --tail 100 api worker db cache" -ForegroundColor Yellow
    exit 1
}
Write-Host "Local stack passed its startup smoke checks." -ForegroundColor Green
