# Renders tools/_pages/*.html to 1600x900 PNG mockups in dashboard-screenshots/.
# Headless Edge's viewport is smaller than --window-size, so render oversized and crop to 1600x900.
# Usage (repo root):  node tools\render_mockups.js ; powershell -File tools\screenshot_mockups.ps1
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$repo = Split-Path -Parent $PSScriptRoot
$edge = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
$tmp = Join-Path $env:TEMP 'hc-mockups'; New-Item -ItemType Directory -Force $tmp | Out-Null
$outDir = Join-Path $repo 'dashboard-screenshots'
Get-ChildItem (Join-Path $PSScriptRoot '_pages\*.html') | ForEach-Object {
  $raw = Join-Path $tmp ($_.BaseName + '.png')
  $out = Join-Path $outDir ($_.BaseName + '.png')
  Start-Process -FilePath $edge -Wait -WindowStyle Hidden -ArgumentList @('--headless=new', '--disable-gpu', '--hide-scrollbars', '--no-first-run', "--user-data-dir=$(Join-Path $tmp 'edge-profile')", '--force-device-scale-factor=1', '--window-size=1700,1100', "--screenshot=$raw", ('file:///' + ($_.FullName -replace '\\', '/')))
  $src = [System.Drawing.Image]::FromFile($raw)
  $bmp = New-Object System.Drawing.Bitmap 1600, 900
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.DrawImage($src, (New-Object System.Drawing.Rectangle 0, 0, 1600, 900), (New-Object System.Drawing.Rectangle 0, 0, 1600, 900), [System.Drawing.GraphicsUnit]::Pixel)
  $bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose(); $src.Dispose(); Remove-Item $raw
  "$out  ($((Get-Item $out).Length) bytes)"
}
