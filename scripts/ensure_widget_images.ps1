# Нейтральные PNG без «дизайна» — amo/Kommo требует папку images/ и точные размеры (нельзя отключить).
# https://developers.kommo.com/docs/images
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing

function Write-LogoPng {
  param(
    [string]$Path,
    [int]$Width,
    [int]$Height
  )
  $bmp = New-Object System.Drawing.Bitmap $Width, $Height
  try {
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    try {
      $g.Clear([System.Drawing.Color]::FromArgb(255, 236, 239, 243))
      $pen = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(255, 200, 206, 214)), 2
      try {
        $g.DrawRectangle($pen, 1, 1, [Math]::Max(0, $Width - 3), [Math]::Max(0, $Height - 3))
      } finally {
        $pen.Dispose()
      }
    } finally {
      $g.Dispose()
    }
    $bmp.Save($Path, [System.Drawing.Imaging.ImageFormat]::Png)
  } finally {
    $bmp.Dispose()
  }
}

$spec = @(
  @{ Name = "logo.png";       W = 130; H = 100 },
  @{ Name = "logo_main.png";  W = 400; H = 272 },
  @{ Name = "logo_medium.png"; W = 240; H = 84 },
  @{ Name = "logo_min.png";   W = 84;  H = 84 },
  @{ Name = "logo_small.png"; W = 108; H = 108 },
  @{ Name = "logo_dp.png";    W = 174; H = 109 }
)

foreach ($rootName in @("..\\widgets\\amo\\task-comments")) {
  $widgetDir = Resolve-Path (Join-Path $PSScriptRoot $rootName)
  $imgDir = Join-Path $widgetDir "images"
  New-Item -ItemType Directory -Force -Path $imgDir | Out-Null
  foreach ($item in $spec) {
    $path = Join-Path $imgDir $item.Name
    Write-LogoPng -Path $path -Width $item.W -Height $item.H
  }
  Write-Host "OK: $imgDir ($($spec.Count) PNGs, Kommo image sizes)"
}
