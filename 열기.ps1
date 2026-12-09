# 독서 지문 제작기 열기 — 화면 서버(server.ps1)가 없으면 띄우고, Edge 앱 창으로 화면을 연다.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$port = 47615
$url = "http://localhost:$port/"
Add-Type -AssemblyName System.Windows.Forms

function Test-Server {
  try { $r = Invoke-WebRequest -Uri ($url + 'api/hello') -UseBasicParsing -TimeoutSec 2; return ($r.Content -match 'dokseo') }
  catch { return $false }
}

if (-not (Test-Server)) {
  $args0 = '-NoProfile -ExecutionPolicy Bypass -STA -WindowStyle Hidden -File "{0}" -Port {1}' -f (Join-Path $root 'server.ps1'), $port
  Start-Process -FilePath powershell.exe -ArgumentList $args0 -WindowStyle Hidden
  $ok = $false
  for ($i = 0; $i -lt 60; $i++) { Start-Sleep -Milliseconds 250; if (Test-Server) { $ok = $true; break } }
  if (-not $ok) {
    [void][Windows.Forms.MessageBox]::Show("화면 서버를 띄우지 못했습니다.`n다른 프로그램이 $port 번 포트를 쓰고 있지 않은지 확인해 주세요.", '독서 지문 제작기', 'OK', 'Error')
    exit 1
  }
}

# 창 크기: 모니터 작업 영역에 맞춘다(세로 모니터 대응)
$wa = [Windows.Forms.Screen]::FromPoint([Windows.Forms.Cursor]::Position).WorkingArea
$w = [Math]::Min(1480, [int]($wa.Width * 0.96)); $h = [Math]::Min(960, [int]($wa.Height * 0.92))
$x = $wa.X + [int](($wa.Width - $w) / 2); $y = $wa.Y + [int](($wa.Height - $h) / 2)

$edge = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe") |
  Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if ($edge) { Start-Process -FilePath $edge -ArgumentList "--app=$url --window-size=$w,$h --window-position=$x,$y" }
else { Start-Process $url }
