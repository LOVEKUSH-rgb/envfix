[CmdletBinding()]
param([switch]$RemoveData)
$ErrorActionPreference="Stop"
$repoRoot=(Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$backendPath=Join-Path $repoRoot "envfix-backend"
$pidPath=Join-Path $backendPath ".envfix-web.pid"
if(Test-Path $pidPath){
    $rawPid=(Get-Content -Path $pidPath -Raw).Trim()
    $webPid=0
    if([int]::TryParse($rawPid,[ref]$webPid) -and $webPid -gt 0){
        $processInfo=Get-CimInstance Win32_Process -Filter "ProcessId = $webPid" -ErrorAction SilentlyContinue
        if($processInfo -and $processInfo.CommandLine -match "http\.server\s+5173"){
            Stop-Process -Id $webPid -Force -ErrorAction SilentlyContinue
            Write-Host "Stopped EnvFix frontend server (PID $webPid)."
        }elseif($processInfo){Write-Warning "PID $webPid no longer belongs to EnvFix frontend; leaving it untouched."}
    }
    Remove-Item -Path $pidPath -Force
}
if(Get-Command docker -ErrorAction SilentlyContinue){
    Push-Location $backendPath
    try{
        if($RemoveData){
            Write-Warning "Removing local PostgreSQL volume. All local workspace data will be permanently deleted."
            & docker compose down -v
        }else{& docker compose down}
        if($LASTEXITCODE -ne 0){throw "Docker Compose could not stop EnvFix services."}
    }finally{Pop-Location}
}else{Write-Host "Docker not found; skipped stopping API, worker, database and cache containers."}
Write-Host "EnvFix local services stopped."
if(-not $RemoveData){Write-Host "Database volume preserved. Use -RemoveData only when intentionally erasing local workspace data."}
