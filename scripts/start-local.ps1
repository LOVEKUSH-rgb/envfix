[CmdletBinding()]
param([switch]$NoBrowser,[int]$HealthTimeoutSeconds=180)
$ErrorActionPreference="Stop"
$repoRoot=(Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$backendPath=Join-Path $repoRoot "envfix-backend"
$frontendPath=Join-Path $repoRoot "envfix-web"
$envPath=Join-Path $backendPath ".env"
$pidPath=Join-Path $backendPath ".envfix-web.pid"
function Get-PythonCommand {
    $launcher=Get-Command py -ErrorAction SilentlyContinue
    if($launcher){return @{File=$launcher.Source;Prefix=@("-3")}}
    $python=Get-Command python -ErrorAction SilentlyContinue
    if($python){return @{File=$python.Source;Prefix=@()}}
    throw "Python 3.10+ is required. Install Python and retry."
}
if(-not (Get-Command docker -ErrorAction SilentlyContinue)){throw "Docker was not found. Install and start Docker Desktop."}
$pythonCommand=Get-PythonCommand
$templatePath=Join-Path $backendPath ".env.example"
if(Test-Path $envPath){$envText=[System.IO.File]::ReadAllText($envPath)}else{$envText=[System.IO.File]::ReadAllText($templatePath)}
$needsAuth=$envText -notmatch "(?m)^ENVFIX_AUTH_SECRET=.+$" -or $envText -match "(?m)^ENVFIX_AUTH_SECRET=(replace-with.*)?$"
$needsEncryption=$envText -notmatch "(?m)^ENVFIX_CREDENTIAL_ENCRYPTION_KEY=.+$" -or $envText -match "(?m)^ENVFIX_CREDENTIAL_ENCRYPTION_KEY=(replace-with.*)?$"
$needsPostgres=$envText -notmatch "(?m)^POSTGRES_PASSWORD=.+$" -or $envText -match "(?m)^POSTGRES_PASSWORD=(envfix_local_only|replace-with.*)?\r?$"
if($needsAuth -or $needsEncryption -or $needsPostgres){
    Write-Host "Generating any missing local secrets..."
    $secretCode="import base64,secrets; print(secrets.token_urlsafe(48)); print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()); print(secrets.token_urlsafe(32))"
    $pythonPrefix=$pythonCommand.Prefix
    $generated=@(& $pythonCommand.File @pythonPrefix -c $secretCode)
    if($LASTEXITCODE -ne 0 -or $generated.Count -lt 3){throw "Could not generate local secrets. Check Python."}
    if($needsAuth){$envText=[regex]::Replace($envText,"(?m)^ENVFIX_AUTH_SECRET=.*$","ENVFIX_AUTH_SECRET=$($generated[0])")}
    if($needsEncryption){$envText=[regex]::Replace($envText,"(?m)^ENVFIX_CREDENTIAL_ENCRYPTION_KEY=.*$","ENVFIX_CREDENTIAL_ENCRYPTION_KEY=$($generated[1])")}
    if($needsPostgres){
        if($envText -match "(?m)^POSTGRES_PASSWORD=.*$"){$envText=[regex]::Replace($envText,"(?m)^POSTGRES_PASSWORD=.*$","POSTGRES_PASSWORD=$($generated[2])")}
        else{$envText += [Environment]::NewLine + "POSTGRES_PASSWORD=$($generated[2])" + [Environment]::NewLine}
    }
    [System.IO.File]::WriteAllText($envPath,$envText,[System.Text.UTF8Encoding]::new($false))
    Write-Host "Local environment secrets are saved in envfix-backend/.env (git-ignored)."
}
# The API runs inside Compose, so localhost would point at the API container,
# not the Redis service. Normalize older .env files as well as new ones.
if($envText -match "(?m)^REDIS_URL=.*$"){
    $envText=[regex]::Replace($envText,"(?m)^REDIS_URL=.*$","REDIS_URL=redis://cache:6379/0")
}else{
    $envText += [Environment]::NewLine + "REDIS_URL=redis://cache:6379/0" + [Environment]::NewLine
}
[System.IO.File]::WriteAllText($envPath,$envText,[System.Text.UTF8Encoding]::new($false))
Push-Location $backendPath
try{
    Write-Host "Checking Docker Desktop..."
    & docker info *> $null
    if($LASTEXITCODE -ne 0){throw "Docker engine is not running. Start Docker Desktop and retry."}
    & docker compose version *> $null
    if($LASTEXITCODE -ne 0){throw "Docker Compose v2 is required. Update Docker Desktop."}
    Write-Host "Building and starting EnvFix API, worker, PostgreSQL and Redis..."
    & docker compose up -d --build
    if($LASTEXITCODE -ne 0){throw "Docker Compose failed. Inspect output, then run docker compose logs --tail 100 api worker."}
}finally{Pop-Location}
$listener=Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if(-not $listener){
    $pythonPrefix=$pythonCommand.Prefix
    $pythonExe=(& $pythonCommand.File @pythonPrefix -c "import sys; print(sys.executable)").Trim()
    if($LASTEXITCODE -ne 0 -or -not (Test-Path $pythonExe)){throw "Could not resolve Python executable for frontend server."}
    $webProcess=Start-Process -FilePath $pythonExe -ArgumentList @("-m","http.server","5173","--bind","127.0.0.1") -WorkingDirectory $frontendPath -WindowStyle Hidden -PassThru
    Set-Content -Path $pidPath -Value $webProcess.Id -NoNewline
    Write-Host "Started local frontend server (PID $($webProcess.Id))."
}else{Write-Host "Port 5173 is already in use; reusing the existing local web server."}
Write-Host "Waiting for API health check..."
$deadline=(Get-Date).AddSeconds([Math]::Max(30,$HealthTimeoutSeconds))
$healthy=$false
while((Get-Date) -lt $deadline){
    try{$health=Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -TimeoutSec 3;if($health.status -eq "ok"){$healthy=$true;break}}
    catch{Start-Sleep -Seconds 2}
}
if(-not $healthy){
    Push-Location $backendPath
    try{& docker compose logs --tail 80 api worker}finally{Pop-Location}
    throw "EnvFix API did not become healthy within $HealthTimeoutSeconds seconds."
}
try{Invoke-WebRequest -Uri "http://127.0.0.1:5173" -UseBasicParsing -TimeoutSec 5 | Out-Null}
catch{throw "Frontend server did not respond on port 5173."}
& (Join-Path $PSScriptRoot "verify-local.ps1")
if($LASTEXITCODE -ne 0){throw "Local stack verification failed. See the checks above and inspect Docker Compose logs."}
Write-Host ""
Write-Host "EnvFix is running locally:"
Write-Host "  Web app:  http://127.0.0.1:5173"
Write-Host "  API:      http://127.0.0.1:8000"
Write-Host "  API docs: http://127.0.0.1:8000/docs"
Write-Host "  Health:   http://127.0.0.1:8000/health"
Write-Host "Local data is stored in the Docker PostgreSQL volume."
Write-Host "Stop with: .\scripts\stop-local.ps1"
if(-not $NoBrowser){Start-Process "http://127.0.0.1:5173"}
