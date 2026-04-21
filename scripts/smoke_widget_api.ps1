param(
  [string]$BaseUrl = "http://127.0.0.1:8000",
  [string]$ApiKey = "dev",
  [int]$AmoTaskId = 999999
)

$envFile = Join-Path $PSScriptRoot "..\.env"
if (Test-Path $envFile) {
  $envBase = $null
  $envKey = $null
  Get-Content $envFile | ForEach-Object {
    if ($_ -match '^\s*WIDGET_PUBLIC_BASE_URL=(.+)$') {
      $v = $matches[1].Trim().Trim('"')
      if ($v) { $envBase = $v }
    }
    if ($_ -match '^\s*WIDGET_API_KEY=(.+)$') {
      $v = $matches[1].Trim().Trim('"')
      if ($v) { $envKey = $v }
    }
  }
  if ($envBase -and -not $PSBoundParameters.ContainsKey("BaseUrl")) { $BaseUrl = $envBase }
  if ($envKey -and -not $PSBoundParameters.ContainsKey("ApiKey")) { $ApiKey = $envKey }
}

$h = @{ "X-API-Key" = $ApiKey }

Write-Host "GET comments (empty)"
$null = Invoke-RestMethod "$BaseUrl/widget/tasks/$AmoTaskId/comments" -Headers $h

Write-Host "POST comment"
$created = Invoke-RestMethod "$BaseUrl/widget/tasks/$AmoTaskId/comments" -Method Post -Headers $h -ContentType "application/json" -Body (@{
  text = "  hi`r`n`n`nthere   "
  author_id = 123
} | ConvertTo-Json)

$cid = $created.id
if (-not $cid) { throw "No id returned" }

Write-Host "GET comments (should contain normalized text)"
$lst = Invoke-RestMethod "$BaseUrl/widget/tasks/$AmoTaskId/comments" -Headers $h
$found = $lst | Where-Object { $_.id -eq $cid -and $_.text -eq "hi`n`nthere" }
if (-not $found) { throw "normalize/list failed" }

Write-Host "PATCH comment"
$null = Invoke-RestMethod "$BaseUrl/widget/comments/$cid" -Method Patch -Headers $h -ContentType "application/json" -Body (@{
  text = "updated"
} | ConvertTo-Json)

Write-Host "DELETE comment"
$null = Invoke-RestMethod "$BaseUrl/widget/comments/$cid" -Method Delete -Headers $h

Write-Host "GET comments (should be gone)"
$lst2 = Invoke-RestMethod "$BaseUrl/widget/tasks/$AmoTaskId/comments" -Headers $h
$stillThere = $lst2 | Where-Object { $_.id -eq $cid }
if ($stillThere) { throw "delete failed" }

Write-Host "OK"
