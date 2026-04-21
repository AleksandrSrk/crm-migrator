param(
  # amoCRM expects the archive name to be widget.zip
  # Keep archives inside widget folder by default
  [string]$OutFile = "widgets\\amo\\task-comments\\dist\\widget.zip"
)

$ErrorActionPreference = "Stop"

$widgetDir = Resolve-Path (Join-Path $PSScriptRoot "..\\widgets\\amo\\task-comments")
if (-not (Test-Path $widgetDir)) { throw "widget folder not found: $widgetDir" }

& (Join-Path $PSScriptRoot "ensure_widget_images.ps1")

# When updating an existing integration, amo may still require widget "code" and "secret_key"
# to be present in manifest.json (see amo docs about updates/conversion).
# We keep them OUT of the repo and inject them during packaging from .env.
$envFile = Join-Path $PSScriptRoot "..\\.env"
$amoWidgetCode = $null
$amoWidgetSecret = $null
$amoWidgetLegacySecret = $null
$amoLegacyUpdate = $false
$amoNewIntegration = $false
if (Test-Path $envFile) {
  # PowerShell sometimes mis-reads .env encoding; use python-dotenv for robust parsing.
  $py = Join-Path (Resolve-Path (Join-Path $PSScriptRoot "..")) "venv\\Scripts\\python.exe"
  if (Test-Path $py) {
    try {
      $amoNewIntegration = (& $py -c "from dotenv import dotenv_values; v=(dotenv_values(r'$envFile').get('AMOCRM_WIDGET_NEW_INTEGRATION') or '').strip().lower(); print('1' if v in ('1','true','yes','y','on') else '')") -eq '1'
      $amoLegacyUpdate = (& $py -c "from dotenv import dotenv_values; v=(dotenv_values(r'$envFile').get('AMOCRM_WIDGET_LEGACY_UPDATE') or '').strip().lower(); print('1' if v in ('1','true','yes','y','on') else '')") -eq '1'
      $amoWidgetCode = & $py -c "from dotenv import dotenv_values; print((dotenv_values(r'$envFile').get('AMOCRM_WIDGET_CODE') or '').strip())"
      $amoWidgetSecret = & $py -c "from dotenv import dotenv_values; print((dotenv_values(r'$envFile').get('AMOCRM_WIDGET_SECRET_KEY') or '').strip())"
      $amoWidgetLegacySecret = & $py -c "from dotenv import dotenv_values; print((dotenv_values(r'$envFile').get('AMOCRM_WIDGET_LEGACY_SECRET_KEY') or '').strip())"
    } catch {
      Write-Warning "Failed to read widget code/secret via python-dotenv: $($_.Exception.Message)"
    }
  } else {
    Write-Warning "Python venv not found ($py); cannot parse .env for widget code/secret."
  }
}

$outPath = Resolve-Path (Get-Location)
$zipPath = Join-Path $outPath $OutFile

# Ensure output directory exists (when OutFile contains folders)
$zipDir = Split-Path -Parent $zipPath
if ($zipDir -and -not (Test-Path $zipDir)) { New-Item -ItemType Directory -Force -Path $zipDir | Out-Null }

if (Test-Path $zipPath) { Remove-Item $zipPath -Force }

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

# CreateFromDirectory на Windows кладёт в ZIP имена с "\" — amoCRM ищет "i18n/ru.json" и падает с
# "Required "/i18n/ru.json" file not found". Собираем архив вручную с прямыми слэшами.
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("crm-migrator-widget-" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
  Copy-Item -Path (Join-Path $widgetDir "*") -Destination $tmp -Recurse -Force

  # Inject code/secret_key into manifest.json in temp copy (do not store in git)
  $manifestPath = Join-Path $tmp "manifest.json"
  if ($amoNewIntegration) {
    Write-Host "amo: new integration mode (do NOT inject widget.code/secret_key)"
  }
  # NOTE:
  # - Some amo UIs expect widget.code to exist (otherwise they crash on install UI).
  # - secret_key should be injected only for legacy (non-converted) integrations.
  if ((Test-Path $manifestPath) -and (-not $amoNewIntegration) -and ($amoWidgetCode -or ($amoLegacyUpdate -and ($amoWidgetLegacySecret -or $amoWidgetSecret)))) {
    try {
      $raw = Get-Content -Raw -Encoding UTF8 $manifestPath
      $obj = $raw | ConvertFrom-Json
      if (-not $obj.widget) { $obj | Add-Member -MemberType NoteProperty -Name widget -Value (@{}) }
      if ($amoWidgetCode) {
        Write-Host ("Injecting widget.code (" + $amoWidgetCode.Length + " chars)")
        $obj.widget | Add-Member -Force -MemberType NoteProperty -Name code -Value $amoWidgetCode
      }
      if ($amoLegacyUpdate) {
        $sk = $amoWidgetLegacySecret
        if (-not $sk) { $sk = $amoWidgetSecret }
        if ($sk) { $obj.widget | Add-Member -Force -MemberType NoteProperty -Name secret_key -Value $sk }
      }
      # Write UTF-8 *without BOM* (amo sometimes fails to parse JSON with BOM)
      $jsonOut = ($obj | ConvertTo-Json -Depth 20)
      $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
      [System.IO.File]::WriteAllText($manifestPath, $jsonOut, $utf8NoBom)
      Write-Host "Injected widget.code/secret_key into temp manifest.json"
    } catch {
      Write-Warning "Failed to inject widget.code/secret_key into manifest.json: $($_.Exception.Message)"
    }
  }

  $base = $tmp.TrimEnd("\")
  $zipStream = [System.IO.File]::Open($zipPath, [System.IO.FileMode]::CreateNew)
  try {
    $zip = New-Object System.IO.Compression.ZipArchive($zipStream, [System.IO.Compression.ZipArchiveMode]::Create)
    try {
      Get-ChildItem -Path $tmp -Recurse -File | ForEach-Object {
        $full = $_.FullName
        $rel = $full.Substring($base.Length).TrimStart([char[]]@(92, 47))
        $entryName = $rel -replace "\\", "/"
        $entry = $zip.CreateEntry($entryName, [System.IO.Compression.CompressionLevel]::Optimal)
        $entryStream = $entry.Open()
        try {
          $fileStream = [System.IO.File]::OpenRead($full)
          try {
            $fileStream.CopyTo($entryStream)
          } finally {
            $fileStream.Close()
          }
        } finally {
          $entryStream.Close()
        }
      }
    } finally {
      $zip.Dispose()
    }
  } finally {
    $zipStream.Close()
  }
} finally {
  Remove-Item -Path $tmp -Recurse -Force
}

Write-Host "Created $zipPath (ZIP entry names use /)"
