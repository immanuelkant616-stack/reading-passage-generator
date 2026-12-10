# 독서 지문 제작기 열기 — 화면 서버(server.ps1)가 없으면 띄우고, Edge 앱 창으로 화면을 연다.
# 이미 떠 있는 서버가 지금 server.ps1보다 옛 코드면 끄고 새로 띄운다(작업 상태는 결과 폴더 파일에 있어 돌던 작업은 그대로 이어진다).
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$port = 47615
$url = "http://localhost:$port/"
$serverPath = Join-Path $root 'server.ps1'
Add-Type -AssemblyName System.Windows.Forms

function Get-Hello {
  try {
    $r = Invoke-WebRequest -Uri ($url + 'api/hello') -UseBasicParsing -TimeoutSec 2
    if ($r.Content -notmatch 'dokseo') { return $null }
    return ($r.Content | ConvertFrom-Json)
  } catch { return $null }
}
function Test-Server { return [bool](Get-Hello) }

$h = Get-Hello
if ($h) {
  $now = "$((Get-Item -LiteralPath $serverPath).LastWriteTimeUtc.Ticks)"
  $code = "$($h.PSObject.Properties['code'].Value)"
  if ($code -ne $now) {
    # 옛 서버: hello에 pid가 있으면 그것, 없으면(아주 옛 버전) 명령줄로 찾는다
    $ids = @()
    $p = $h.PSObject.Properties['pid']
    if ($p -and $p.Value) { $ids = @([int]$p.Value) }
    else {
      $ids = @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object {
        $_.CommandLine -and $_.CommandLine -like "*$serverPath*" -and $_.CommandLine -match "-Port\s+$port\b" } | ForEach-Object { [int]$_.ProcessId })
    }
    foreach ($id in $ids) { try { Stop-Process -Id $id -Force -ErrorAction Stop } catch {} }
    for ($i = 0; $i -lt 20; $i++) { Start-Sleep -Milliseconds 250; if (-not (Test-Server)) { break } }
  }
}

if (-not (Test-Server)) {
  $args0 = '-NoProfile -ExecutionPolicy Bypass -STA -WindowStyle Hidden -File "{0}" -Port {1}' -f $serverPath, $port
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
