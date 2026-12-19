<#
.SYNOPSIS
    AS-Core Predator One-Click Launcher
.DESCRIPTION
    Starts the AS-Core Local AI Server using the project virtual environment
    (.venv_predator > .venv > venv), validates port 8000, opens the browser once
    /health responds, and keeps logs visible in the foreground.
#>

param(
    [switch]$NoBrowser,
    [int]$Port = 8000,
    [string]$BindHost = "127.0.0.1",
    [int]$HealthTimeoutSec = 120
)

$ErrorActionPreference = "Stop"

# 1. Resolve repository root from script location (portable)
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $RepoRoot

$Url = "http://localhost:$Port"
$HealthUrl = "http://${BindHost}:$Port/health"

# Force UTF-8 console encoding
chcp 65001 > $null
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUTF8 = "1"
$env:PYTHONPATH = $RepoRoot

Write-Host "=================================================" -ForegroundColor Cyan
Write-Host "           AS-Core Cognitive Runtime             " -ForegroundColor Cyan
Write-Host "      Predator One-Click Launcher (Windows)      " -ForegroundColor Cyan
Write-Host "=================================================" -ForegroundColor Cyan

# 2. Verify api/main.py exists
$ApiMain = Join-Path $RepoRoot "api\main.py"
if (-not (Test-Path -LiteralPath $ApiMain)) {
    Write-Host "[ERROR] api\main.py not found in: $RepoRoot" -ForegroundColor Red
    exit 1
}

# 3. Select virtual environment (.venv_predator > .venv > venv)
$VenvCandidates = @(".venv_predator", ".venv", "venv")
$SelectedVenv = $null
$PythonExe = $null

foreach ($candidate in $VenvCandidates) {
    $exePath = Join-Path $RepoRoot "$candidate\Scripts\python.exe"
    if (Test-Path -LiteralPath $exePath) {
        $SelectedVenv = $candidate
        $PythonExe = $exePath
        break
    }
}

if (-not $PythonExe) {
    Write-Host "[ERROR] No project virtual environment found (.venv_predator, .venv, or venv)." -ForegroundColor Red
    Write-Host "        Create one with: python -m venv .venv_predator" -ForegroundColor Yellow
    Write-Host "        Then install dependencies from requirements.txt." -ForegroundColor Yellow
    exit 1
}

# 4. Verify Python executable works and get version
try {
    $PythonVersion = (& $PythonExe --version 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -ne 0) { throw "Python exited with code $LASTEXITCODE" }
} catch {
    Write-Host "[ERROR] Failed to execute Python at: $PythonExe" -ForegroundColor Red
    Write-Host "        $_" -ForegroundColor Red
    exit 1
}

# 5. Verify uvicorn is installed in the selected venv
try {
    & $PythonExe -c "import uvicorn" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERROR] Module 'uvicorn' is not available in $SelectedVenv." -ForegroundColor Red
        Write-Host "        Install project requirements into $SelectedVenv before launching." -ForegroundColor Yellow
        exit 1
    }
} catch {
    Write-Host "[ERROR] Unable to verify 'uvicorn' in $SelectedVenv." -ForegroundColor Red
    exit 1
}

# 6. Check if target port is already in use
$PortInUse = $false
$OwnerInfo = ""
try {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($conn) {
        $PortInUse = $true
        $proc = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
        if ($proc) {
            $OwnerInfo = "$($proc.ProcessName) (PID $($proc.Id))"
        } else {
            $OwnerInfo = "PID $($conn.OwningProcess)"
        }
    }
} catch {
    # Fallback socket check if Get-NetTCPConnection is unavailable
    $tcp = $null
    try {
        $tcp = New-Object System.Net.Sockets.TcpClient
        $tcp.Connect($BindHost, $Port)
        $PortInUse = $true
        $OwnerInfo = "unknown process"
    } catch {
        $PortInUse = $false
    } finally {
        if ($tcp) { $tcp.Dispose() }
    }
}

if ($PortInUse) {
    Write-Host "[WARN] Port $Port is already in use by: $OwnerInfo" -ForegroundColor Yellow
    $IsAsCore = $false
    try {
        $resp = Invoke-WebRequest -Uri $HealthUrl -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
        if ($resp.StatusCode -eq 200) {
            $IsAsCore = $true
        }
    } catch {
        $IsAsCore = $false
    }

    if ($IsAsCore) {
        Write-Host "[INFO] An AS-Core instance appears to be running at $Url." -ForegroundColor Green
        if (-not $NoBrowser) {
            $choice = Read-Host "Open existing AS-Core UI in browser? (Y/N)"
            if ($choice -match "^[YySs]") {
                Start-Process $Url
            }
        }
        exit 0
    } else {
        Write-Host "[ERROR] Port $Port is occupied by another process ($OwnerInfo). Aborting startup." -ForegroundColor Red
        exit 1
    }
}

# 7. Ensure uploads directory exists
$UploadsDir = Join-Path $RepoRoot "uploads"
if (-not (Test-Path -LiteralPath $UploadsDir)) {
    New-Item -ItemType Directory -Path $UploadsDir | Out-Null
}

# 8. Display startup banner
Write-Host "Project Root : $RepoRoot" -ForegroundColor Gray
Write-Host "Venv         : $SelectedVenv" -ForegroundColor Gray
Write-Host "Python       : $PythonVersion" -ForegroundColor Gray
Write-Host "Host / Port  : ${BindHost}:$Port" -ForegroundColor Gray
Write-Host "URL          : $Url" -ForegroundColor Cyan
Write-Host "Status       : Starting server (Ctrl+C to stop)..." -ForegroundColor Green
Write-Host "-------------------------------------------------"

# 9. Background watcher to open browser ONCE after /health responds
$BrowserJob = $null
if (-not $NoBrowser) {
    $BrowserJob = Start-Job -ScriptBlock {
        param($CheckUrl, $OpenUrl, $TimeoutSec)
        $deadline = (Get-Date).AddSeconds($TimeoutSec)
        while ((Get-Date) -lt $deadline) {
            try {
                $r = Invoke-WebRequest -Uri $CheckUrl -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
                if ($r.StatusCode -eq 200) {
                    Start-Process $OpenUrl
                    return "OPENED"
                }
            } catch {
                # Server still starting
            }
            Start-Sleep -Milliseconds 500
        }
        return "TIMEOUT"
    } -ArgumentList $HealthUrl, $Url, $HealthTimeoutSec
}

# 10. Run Uvicorn in foreground (no --reload)
try {
    & $PythonExe -m uvicorn api.main:app --host $BindHost --port $Port
} finally {
    if ($BrowserJob) {
        if ($BrowserJob.State -eq "Running") {
            Stop-Job -Job $BrowserJob -ErrorAction SilentlyContinue
        }
        $jobResult = Receive-Job -Job $BrowserJob -ErrorAction SilentlyContinue
        if ($jobResult -eq "TIMEOUT") {
            Write-Host "[WARN] /health did not respond within ${HealthTimeoutSec}s. Browser was not opened." -ForegroundColor Yellow
        }
        Remove-Job -Job $BrowserJob -Force -ErrorAction SilentlyContinue
    }
    Write-Host "`n[INFO] AS-Core server stopped." -ForegroundColor Cyan
}
