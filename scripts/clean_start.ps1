$ErrorActionPreference = "SilentlyContinue"

function Stop-Pids([int[]]$pids) {
  foreach ($p in ($pids | Sort-Object -Unique)) {
    if (-not $p) { continue }
    try { Stop-Process -Id $p -Force -ErrorAction SilentlyContinue } catch {}
    try { taskkill /PID $p /F /T | Out-Null } catch {}
  }
}

function Stop-PortListeners([int[]]$ports) {
  foreach ($pt in $ports) {
    try {
      $pids = Get-NetTCPConnection -State Listen -LocalPort $pt | Select-Object -ExpandProperty OwningProcess
      Stop-Pids -pids $pids
    } catch {}
  }
}

function Stop-PythonByCommandLineLike([string]$pattern) {
  try {
    $procs = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
      Where-Object { $_.CommandLine -and $_.CommandLine -like $pattern } |
      Select-Object -ExpandProperty ProcessId
    Stop-Pids -pids $procs
  } catch {}
}

function Stop-PythonByWmiLike([string]$wmiWhere) {
  # Use wmic to avoid issues with different python paths and quoting.
  # Example: Stop-PythonByWmiLike \"Name='python.exe' and CommandLine like '%uvicorn%' \"
  try {
    $out = wmic process where "$wmiWhere" get ProcessId /value 2>$null
    $pids = @()
    foreach ($line in $out) {
      if ($line -match '^ProcessId=(\d+)$') { $pids += [int]$matches[1] }
    }
    Stop-Pids -pids $pids
  } catch {}
}

Write-Host "Stopping uvicorn/ngrok processes and freeing ports..."
# Kill python processes that run our uvicorn/ngrok scripts (both venv & system python)
Stop-PythonByWmiLike "Name='python.exe' and CommandLine like '%uvicorn%'"
Stop-PythonByWmiLike "Name='python.exe' and CommandLine like '%ngrok_tunnel.py%'"
# pyngrok spawns a separate ngrok.exe agent process; ensure it's stopped too
try { taskkill /IM ngrok.exe /F /T | Out-Null } catch {}
Stop-PortListeners -ports @(8000, 8001)

Start-Sleep -Seconds 1

Write-Host "Starting API on http://127.0.0.1:8001 ..."
Start-Process -FilePath ".\\venv\\Scripts\\python.exe" -ArgumentList @(
  "-m", "uvicorn",
  "app.main:app",
  "--host", "127.0.0.1",
  "--port", "8001"
) -WorkingDirectory (Resolve-Path ".")

Start-Sleep -Seconds 2

Write-Host "Starting ngrok tunnel (reads UVICORN_PORT from .env) ..."
Start-Process -FilePath ".\\venv\\Scripts\\python.exe" -ArgumentList @(
  "scripts\\ngrok_tunnel.py"
) -WorkingDirectory (Resolve-Path ".")

Write-Host ""
Write-Host "Done. If browser shows ERR_NGROK_3200, wait 3-5s and refresh."

