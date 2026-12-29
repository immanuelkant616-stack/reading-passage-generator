# 독서 지문 제작기 — 화면용 로컬 서버 (http://localhost:47615/)
# 화면(화면\index.html)은 이 서버에 1~2초마다 상태를 묻고, 버튼을 누르면 loop.ps1을 띄우거나 멈춘다.
# 창을 닫아도 loop.ps1은 따로 돌기 때문에 작업은 계속된다. 서버는 10분 동안 요청이 없으면 스스로 끝난다.
# server.ps1이 고쳐지면(문법 검사 통과 시) 요청 사이에 스스로 새 코드로 다시 뜬다 — 작업 상태는 결과 폴더 파일에 있으므로 돌던 작업은 그대로 이어진다.
param([int]$Port = 47615, [int]$IdleMinutes = 10)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$selfPath = $MyInvocation.MyCommand.Path
$codeStamp = (Get-Item -LiteralPath $selfPath).LastWriteTimeUtc.Ticks
$results = Join-Path $root '결과'
$web = Join-Path $root '화면'
$utf8 = New-Object Text.UTF8Encoding($false)
. (Join-Path $PSScriptRoot 'area.ps1')
if (-not (Test-Path -LiteralPath $results)) { New-Item -ItemType Directory -Force $results | Out-Null }

$typeNames = @('자동', '주제 통합형 (가)·(나) — 6문항 세트', '단일 다관점 비교형 — 3~4문항 세트')
$providers = @('gemini', 'cc')   # gemini = agy(Google Antigravity), cc = Claude Code(Claude 앱의 토큰). 둘은 사용자가 고를 때만 바뀐다
$claudeModels = @('', 'opus', 'sonnet')   # Opus 5.6·Sonnet 5.6. 버전은 loop.ps1 Start-ClaudeCode에서 정한다
$efforts = @('', 'low', 'medium', 'high', 'xhigh', 'max')
$phaseText = @{
  '첨부요약' = '1단계 · 첨부한 자료를 한 문장으로 요약하는 중'
  '자료조사' = '1단계 · 한 문장 요약으로 소재 자료를 조사하는 중'
  '구조설계' = '1단계 · 구조 v{0} 설계 중 (자료 탐색)'
  '구조설계분석' = '1단계 · 구조 v{0} 설계 중 (자료 탐색) · 지문 제작자는 샘플 구조 분석 중'
  '샘플분석' = '1단계 · 지문 제작자가 샘플 구조 분석 중'
  '구조검토' = '1단계 · 지문 제작자가 구조 v{0} 검토 중'
  '집필' = '2단계 · 지문 v{0} 집필 중'
  '검토' = '2단계 · 지문 v{0} 검토 중 (문장 검토 동시)'
  '문항제작' = '3단계 · 문항 v{0} 제작 중'
  '블라인드풀이' = '3단계 · 문항 v{0} 블라인드 풀이 중'
  '문항검토' = '3단계 · 문항 v{0} 검토 중 (문장 검토 동시)'
  '최종검토' = '4단계 · 최종 검토 v{0} 중 (구조·지문·문항·형식 총점검)'
  '세트검토' = '검토 모드 · 세트 v{0} 지문 검토 ‖ 문항 검토(블라인드 풀이 → 검토) ‖ 문장 검토 동시 진행 중'
  'AI지문수정' = '검토 모드 · AI가 피드백대로 지문 수정 중 → 세트 v{0}'
  'AI문항수정' = '검토 모드 · AI가 피드백대로 문항 수정 중 → 세트 v{0}'
  '해설작성' = '5단계 · 해설 v{0} 작성 중 (지문 해설·문단별 핵심·선지별 정답/오답 해설)'
  '해설검토' = '5단계 · 해설 v{0} 검토 중 (선지별 근거·판정 대조)'
}

# 화면에서 고칠 수 있는 지침 파일. must: 프로그램이 읽는 글귀(지우면 경고)
# 문장 검토와 맞춤법 규칙을 뺀 지침은 영역(인문·사회·과학)마다 한 벌씩 있다 — Get-GuideFile
$guides = [ordered]@{
  px = @{ file = '문장검토자.md'; title = '문장 검토 지침 (오타·맞춤법·비문·어색한 표현·중의)'; must = @('### 2.', '필수', '권고') }
  pl = @{ file = '맞춤법\내규칙.txt'; title = '내 맞춤법 규칙 (빠른 검토·로컬 AI — 바로잡을 말·그냥 둘 말·정규식 규칙)'; must = @() }
  rs = @{ file = '자료조사자.md'; title = '자료 조사 지침 (첨부 자료 보완)'; must = @() }
  sd = @{ file = '구조설계자.md'; title = '구조 설계 지침 (자료 탐색·구조 설계)'; must = @() }
  sr = @{ file = '집필자_구조검토.md'; title = '구조 검토 지침 (지문 제작자의 샘플 분석·수용/거부)'; must = @('작업 A', '작업 B', 'Status', 'ACCEPT', 'REJECT') }
  pw = @{ file = '집필자.md'; title = '지문 제작 지침'; must = @('### 2.') }
  pr = @{ file = '검토자.md'; title = '지문 검토 지침'; must = @('Status') }
  iw = @{ file = '문항제작자.md'; title = '문항 제작 지침'; must = @('### 2.', '정답 분포', '찾을 구절') }
  ir = @{ file = '문항검토자.md'; title = '문항 검토 지침'; must = @('Status') }
  solve = @{ file = '문항풀이자.md'; title = '블라인드 풀이 지침'; must = @() }
  fr = @{ file = '최종검토자.md'; title = '최종 검토 지침 (구조·지문·문항·형식 총점검)'; must = @('Status', '### 5.', '원문 「', '교정 「', '### 7.') }
  hw = @{ file = '해설작성자.md'; title = '해설 작성 지침 (해설 원고 문체·구성)'; must = @('### 2.', '【분야】', '【세트 제목】', '【지문 해설】', '【문단별 핵심】', '【문항', '【출제 의도】', '【정답 해설】', '【오답 해설】') }
  hr = @{ file = '해설검토자.md'; title = '해설 검토 지침'; must = @('Status', 'Must-Fix') }
}
$guideBackup = Join-Path $root '지침백업'
$guideDefault = Join-Path $guideBackup '기본'
# 기출에서 고르기: 평가원 기출 폴더(인문·사회·과학)를 읽어 만든 목록 (기출색인.py)
$gichulDir = Join-Path $root '기출'
$gichulIndex = Join-Path $gichulDir '목록.json'
$gichulSigFile = Join-Path $gichulDir '목록.sig'
$gichulSrcFile = Join-Path $gichulDir '원본폴더.txt'
$gichulBuiltin = Join-Path $gichulDir '내장'   # 프로그램에 내장한 세트(예: 2028 예시문항 독서·작문) — 기출 폴더와 함께 늘 넣는다
$gichulDefaultSrc = Join-Path $env:USERPROFILE 'Downloads\2024-2028 영역별 평가원 기출 md 파일'

# ── 파일 도우미 ─────────────────────────────────────────────
function Read-Shared([string]$p) {
  if (-not (Test-Path -LiteralPath $p)) { return $null }
  try {
    $fs = [IO.File]::Open($p, [IO.FileMode]::Open, [IO.FileAccess]::Read, ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete))
    $sr = New-Object IO.StreamReader($fs, $utf8)
    try { return $sr.ReadToEnd() } finally { $sr.Close() }
  } catch { return $null }
}
function Write-Utf8([string]$p, [string]$t) { [IO.File]::WriteAllText($p, $t, $utf8) }

# ── 파이썬 (기출 목록·한글 파일 추출) ───────────────────────
function Get-Python {
  # 설치 도구가 라이브러리까지 확인해 둔 파이썬이 있으면 그것부터 쓴다
  $report = Join-Path $root '설치점검.json'
  if (Test-Path -LiteralPath $report) {
    try {
      $exe = "$((Get-Content -LiteralPath $report -Raw -Encoding UTF8 | ConvertFrom-Json).pythonExe)"
      if ($exe -and [IO.Path]::IsPathRooted($exe) -and (Split-Path $exe -Leaf) -eq 'python.exe' -and (Test-Path -LiteralPath $exe -PathType Leaf)) { return @{ Exe = $exe; Pre = '-I -X utf8' } }
    } catch { }
  }
  foreach ($c in @("$env:LOCALAPPDATA\Programs\Python\Launcher\py.exe", "$env:WINDIR\py.exe")) {
    if (Test-Path -LiteralPath $c) { return @{ Exe = $c; Pre = '-3 -I -X utf8' } }
  }
  $cmd = Get-Command py.exe -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($cmd) { return @{ Exe = $cmd.Source; Pre = '-3 -I -X utf8' } }
  $cmd = Get-Command python.exe -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($cmd) { return @{ Exe = $cmd.Source; Pre = '-I -X utf8' } }
  return $null
}
function Format-PyArgs([string[]]$list) {
  # 따옴표 속 끝 역슬래시는 따옴표를 먹으므로 떼어 낸다
  return (($list | ForEach-Object { '"' + ("$_".TrimEnd('\')) + '"' }) -join ' ')
}
function Invoke-Py([string[]]$list, [int]$timeoutSec = 120) {
  $py = Get-Python; if (-not $py) { throw '파이썬(py)을 찾지 못했습니다.' }
  $psi = New-Object Diagnostics.ProcessStartInfo $py.Exe, ($py.Pre + ' ' + (Format-PyArgs $list))
  $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
  $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
  $psi.StandardOutputEncoding = $utf8; $psi.StandardErrorEncoding = $utf8
  $p = [Diagnostics.Process]::Start($psi)
  $out = $p.StandardOutput.ReadToEndAsync(); $err = $p.StandardError.ReadToEndAsync()
  if (-not $p.WaitForExit($timeoutSec * 1000)) { try { $p.Kill() } catch { }; throw '시간이 너무 오래 걸려 멈췄습니다.' }
  return @{ Code = $p.ExitCode; Out = $out.Result; Err = $err.Result }
}

# ── 기출 목록 ──────────────────────────────────────────────
function Get-GichulSrc { $s = "$(Read-Shared $gichulSrcFile)".Trim(); if ($s) { return $s } else { return $gichulDefaultSrc } }
# 폴더가 바뀌었는지: 파일 수 + 가장 늦은 수정 시각(초). 기출색인.py의 signature()와 같은 셈
function Get-GichulSig([string]$src) {
  $bases = @(@($src, $gichulBuiltin) | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Container) })
  if (-not $bases.Count) { return '' }
  $fs = @($bases | ForEach-Object { Get-ChildItem -LiteralPath $_ -Recurse -File } | Where-Object { $_.Name -notlike '~$*' -and $_.Name -match '\.(docx|md)$' })
  $epoch = New-Object DateTime 1970, 1, 1, 0, 0, 0, ([DateTimeKind]::Utc)
  $latest = [long]0
  foreach ($f in $fs) { $t = [long][Math]::Floor(($f.LastWriteTimeUtc - $epoch).TotalSeconds); if ($t -gt $latest) { $latest = $t } }
  return "$($fs.Count)|$latest"
}
# 목록이 없거나 폴더가 바뀌었으면 다시 만든다. 반환: @{ ok; error; rebuilt; result }
function Update-Gichul([string]$src, [bool]$force) {
  $sig = Get-GichulSig $src
  if (-not $sig) { return @{ ok = $false; error = "기출 폴더를 찾지 못했습니다: $src" } }
  $key = "$src|$sig"
  if (-not $force -and (Test-Path -LiteralPath $gichulIndex) -and "$(Read-Shared $gichulSigFile)".Trim() -eq $key) { return @{ ok = $true; rebuilt = $false } }
  if (-not (Test-Path -LiteralPath $gichulDir)) { New-Item -ItemType Directory -Force $gichulDir | Out-Null }
  $r = Invoke-Py @((Join-Path $root '기출색인.py'), '--src', $src, '--out', $gichulIndex) 180
  $line = @("$($r.Out)" -split "`r?`n" | Where-Object { $_.Trim().StartsWith('{') } | Select-Object -Last 1)
  $res = $null; if ($line) { try { $res = $line[0] | ConvertFrom-Json } catch { } }
  if ($r.Code -ne 0 -or -not $res -or -not $res.ok) {
    $msg = $(if ($res -and $res.error) { $res.error } else { (("$($r.Err)" -split "`r?`n" | Where-Object { $_.Trim() }) | Select-Object -Last 1) })
    return @{ ok = $false; error = "기출 목록을 만들지 못했습니다. $msg" }
  }
  Write-Utf8 $gichulSigFile $key
  return @{ ok = $true; rebuilt = $true; result = $res }
}

# ── 한글 파일 추출 (파일추출.py · 내장 TR 엔진 · 양식\OMEGA_독서) ──
function Get-ExportState([string]$dir) {
  $f = Join-Path $dir '파일추출\상태.json'
  $raw = Read-Shared $f
  if (-not $raw) { return $null }
  try { $s = $raw | ConvertFrom-Json } catch { return $null }
  if ($s.state -eq 'running') {
    $alive = $false
    if ($s.pid) { $alive = [bool](Get-Process -Id ([int]$s.pid) -ErrorAction SilentlyContinue) }
    # 파이썬이 상태를 처음 쓰기 전의 몇 초는 서버가 쓴 pid(=0)라 살아 있는 것으로 본다
    $fresh = $false; try { $fresh = ((Get-Date) - [datetime]::Parse("$($s.at)")).TotalSeconds -lt 20 } catch { }
    if (-not $alive -and -not ($fresh -and -not $s.pid)) { $s.state = 'error'; $s | Add-Member -Force NoteProperty error '추출이 중간에 끝났습니다. 다시 눌러 주세요.' }
  }
  return $s
}
function Start-Export([string]$dir, $b) {
  $py = Get-Python; if (-not $py) { throw '파이썬(py)을 찾지 못했습니다.' }
  $start = 1; [void][int]::TryParse("$($b.start)", [ref]$start); $start = [Math]::Max(1, [Math]::Min(99, $start))
  $gap = -1; [void][int]::TryParse("$($b.gap)", [ref]$gap); $gap = $(if ($gap -lt 0) { -1 } else { [Math]::Min(12, $gap) })
  $cover = ("$($b.cover)" -replace '["\r\n]', ' ').Trim()
  $out = Join-Path $dir '파일추출'
  if (-not (Test-Path -LiteralPath $out)) { New-Item -ItemType Directory -Force $out | Out-Null }
  $kind = $(if ("$($b.kind)" -eq 'hs') { 'hs' } else { 'q' })
  $tpl = "$($b.template)".Trim()
  if (-not $tpl) { $tpl = $(if ($kind -eq 'hs') { '해설지' } else { 'OMEGA_독서' }) }
  if (-not (Get-TemplateDir $tpl $kind)) { throw '한글 양식을 찾지 못했습니다. [＋ 한글 파일로 양식 추가]로 양식을 넣고 고른 뒤 추출해 주세요.' }
  Write-Utf8 (Join-Path $out '상태.json') ((@{ state = 'running'; step = '시작하는 중'; pid = 0; kind = $kind; at = (Get-Date -Format 's') } | ConvertTo-Json -Compress))
  $list = @((Join-Path $root '파일추출.py'), '--job', $dir, '--start', "$start", '--gap', "$gap", '--kind', $kind)
  if ($cover) { $list += @('--cover', $cover) }
  $list += "--template=$tpl"
  $psi = New-Object Diagnostics.ProcessStartInfo $py.Exe, ($py.Pre + ' ' + (Format-PyArgs $list))
  $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
  [void][Diagnostics.Process]::Start($psi)
  $tname = $(if ($kind -eq 'hs') { if ($tpl -ne '해설지') { "해설지 양식 '$tpl'" } else { 'OMEGA 국어 해설지 양식' } } elseif ($tpl -ne 'OMEGA_독서') { "문제지 양식 '$tpl'" } else { 'OMEGA 독서 문제지 양식' })
  Add-Log $dir "한글 파일 추출 시작 ($tname, $start 번부터)"
}
# ── 문제지 양식 (기본 OMEGA_독서 + 사용자가 넣은 한글 파일 = 양식\사용자\<이름>). 배포판에는 기본 양식이 없다 ──
$tplRoot = Join-Path $root '양식'
$tplUser = Join-Path $tplRoot '사용자'
$tplUserHs = Join-Path $tplRoot '사용자_해설지'
$tplUpload = Join-Path $tplUser '_올림'
# 종류: q = 문제지(기본 OMEGA_독서, 넣은 양식 양식\사용자), hs = 해설지(기본 해설지, 넣은 양식 양식\사용자_해설지)
function Get-TemplateKind([string]$k) { $(if ("$k" -eq 'hs') { 'hs' } else { 'q' }) }
function Get-TemplateDir([string]$name, [string]$kind = 'q') {
  if (-not $name -or $name -match '[\\/:*?"<>|]' -or $name -match '^\.+$' -or $name.StartsWith('_')) { return $null }
  $builtin = $(if ($kind -eq 'hs') { '해설지' } else { 'OMEGA_독서' })
  $d = $(if ($name -eq $builtin) { Join-Path $tplRoot $name } elseif ($kind -eq 'hs') { Join-Path $tplUserHs $name } else { Join-Path $tplUser $name })
  if (Test-Path -LiteralPath (Join-Path $d '.tr\source.xml')) { return $d }
  return $null
}
function Start-TemplateAdd($req, $q) {
  $file = "$($q['file'])"; $ext = [IO.Path]::GetExtension($file).ToLower()
  if ($ext -notin @('.hwp', '.hwpx')) { throw '.hwp 또는 .hwpx 파일만 양식으로 넣을 수 있습니다.' }
  if ($req.ContentLength64 -le 0) { throw '파일이 비어 있습니다.' }
  if ($req.ContentLength64 -gt 60MB) { throw '파일이 너무 큽니다(60MB 이하).' }
  $name = ("$($q['name'])" -replace '[\\/:*?"<>|\x00-\x1f]', ' ').Trim(' ', '.')
  if (-not $name) { $name = [IO.Path]::GetFileNameWithoutExtension($file) }
  if (-not (Test-Path -LiteralPath $tplUpload)) { New-Item -ItemType Directory -Force $tplUpload | Out-Null }
  Get-ChildItem -LiteralPath $tplUpload -File -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-2) } | Remove-Item -Force -ErrorAction SilentlyContinue
  $id = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
  $src = Join-Path $tplUpload "$id$ext"
  $fs = [IO.File]::Create($src)
  try { $req.InputStream.CopyTo($fs) } finally { $fs.Close() }
  $state = Join-Path $tplUpload "$id-상태.json"
  Write-Utf8 $state ((@{ state = 'running'; step = '양식 파일을 받는 중'; name = $name; at = (Get-Date -Format 's') } | ConvertTo-Json -Compress))
  $py = Get-Python; if (-not $py) { throw '파이썬(py)을 찾지 못했습니다.' }
  $list = @((Join-Path $root '양식분석.py'), '--add', $src, "--name=$name", '--state', $state, ('--source-name=' + ([IO.Path]::GetFileName($file) -replace '["\x00-\x1f]', '')), '--kind', (Get-TemplateKind "$($q['kind'])"))
  $psi = New-Object Diagnostics.ProcessStartInfo $py.Exe, ($py.Pre + ' ' + (Format-PyArgs $list))
  $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
  [void][Diagnostics.Process]::Start($psi)
  return $id
}
function Get-TemplateAdd([string]$id) {
  if ($id -notmatch '^\d{8}-\d{6}-\d{3}$') { return @{ state = 'error'; error = '잘못된 요청입니다.' } }
  $raw = Read-Shared (Join-Path $tplUpload "$id-상태.json")
  if (-not $raw) { return @{ state = 'error'; error = '진행 기록을 찾지 못했습니다.' } }
  try { $o = $raw | ConvertFrom-Json } catch { return @{ state = 'running'; step = '양식을 읽는 중' } }
  if ($o.state -eq 'running') {
    $age = $(try { ((Get-Date) - [datetime]::Parse("$($o.at)")).TotalSeconds } catch { 0 })
    if ($age -gt 300) { return @{ state = 'error'; error = '양식을 읽다가 멈췄습니다. 한글 창에 확인 창이 떠 있는지 보고 다시 넣어 주세요.' } }
  }
  return $o
}
function Add-Log([string]$dir, [string]$msg) { [IO.File]::AppendAllText((Join-Path $dir '진행기록.log'), "[$(Get-Date -Format 'HH:mm:ss')] $msg`r`n", $utf8) }
# ── 사용자 직접 수정 · 최종 검토 도우미 ──────────────────────
function Get-Norm([string]$t) { ("$t" -replace "`r`n", "`n").Trim() }
function Get-TextHash([string]$t) {
  $sha = [Security.Cryptography.SHA256]::Create()
  return (-join ($sha.ComputeHash($utf8.GetBytes((Get-Norm $t))) | ForEach-Object { $_.ToString('x2') }))
}
# 최종본이 마지막 최종 검토 뒤에 바뀌었는가(또는 최종 검토를 한 적이 없는가)
function Test-FinalStale([string]$dir) {
  $f = Read-Shared (Join-Path $dir '최종_지문과문항.md'); if (-not $f) { return $false }
  return (Get-TextHash $f) -ne "$(Read-Shared (Join-Path $dir '최종검토_기준.txt'))".Trim()
}
# 최종 검토의 결격 지적을 아직 고치지 않은 최종본인가(loop가 최종지적.txt에 '최종본 해시|최종 검토 판|건수'를 남긴다). 건수를 돌려준다
function Get-FinalFlag([string]$dir) {
  $m = "$(Read-Shared (Join-Path $dir '최종지적.txt'))".Trim().Split('|'); if ($m.Count -lt 3) { return 0 }
  $f = Read-Shared (Join-Path $dir '최종_지문과문항.md'); if (-not $f -or (Test-FinalStale $dir)) { return 0 }
  if ((Get-TextHash $f) -ne $m[0]) { return 0 }
  return [math]::Max(1, [int]$m[2])
}
# 최종 검토까지 끝났는데 해설이 없거나, 해설을 쓴 뒤 최종본이 바뀌었는가
function Test-HsStale([string]$dir) {
  $f = Read-Shared (Join-Path $dir '최종_지문과문항.md'); if (-not $f) { return $false }
  if (Test-FinalStale $dir) { return $false }
  return (Get-TextHash $f) -ne "$(Read-Shared (Join-Path $dir '해설_기준.txt'))".Trim()
}
# 지문과문항.md 모양(머리 / [지문] / [문항] / [정답]) 나누기·합치기
function Get-ViewParts([string]$t) {
  $o = @{ head = ''; passage = ''; items = ''; answers = '' }
  $sec = 'head'; $buf = @{ head = @(); passage = @(); items = @() }
  foreach ($l in ((Get-Norm $t) -split "`n")) {
    $x = $l.Trim()
    if ($x -eq '[지문]') { $sec = 'passage'; continue }
    if ($x -eq '[문항]') { $sec = 'items'; continue }
    if ($x -match '^\[정답\]\s*(.*)$') { $o.answers = $Matches[1].Trim(); $sec = 'done'; continue }
    if ($sec -ne 'done') { $buf[$sec] += $l }
  }
  foreach ($k in 'head', 'passage', 'items') { $o[$k] = ($buf[$k] -join "`n").Trim() }
  return $o
}
function Join-ViewParts([string]$head, [string]$passage, [string]$items, [string]$answers) {
  $t = "$head`n`n[지문]`n`n$passage"
  if ($items) { $t += "`n`n[문항]`n`n$items" }
  if ($answers) { $t += "`n`n[정답] $answers" }
  return $t
}
function Get-AnswerLine([string]$itemOut) {
  $m = [regex]::Match((Get-Section $itemOut '1'), '(?m)정답 분포\**\s*[:：]\s*\**\s*(.+)$')
  if ($m.Success) { return $m.Groups[1].Value.Trim() } else { return '' }
}
function Get-ItemTotal([string]$items) { @((Get-Norm $items) -split "`n" | Where-Object { $_ -match '^\s*\**\s*\d{1,2}\s*[.．]\s*\S' -and $_ -match '[?？]' }).Count }
# 지금 직접 고칠 대상: passage(지문 단계) · items(문항 단계) · final(모든 단계 완료 뒤 또는 최종 검토 중) · ''(아직 지문 없음)
function Get-EditStage([string]$dir) {
  $st = Get-State $dir; $running = (Get-RunPid $dir) -ne 0
  $itemPh = @('문항제작', '블라인드풀이', '문항검토', '준비')
  if ((Test-Path -LiteralPath (Join-Path $dir '최종_지문과문항.md')) -and -not ($running -and $itemPh -contains $st.phase)) { return 'final' }
  if (Test-ReviewMode $dir) { if ((Get-SetVersions $dir).Count) { return 'set' } else { return '' } }
  if (Test-Path -LiteralPath (Join-Path $dir '최종지문_원본.md')) { return 'items' }
  if (Get-LatestFile $dir 'v*-집필.md') { return 'passage' }
  return ''
}
# 사용자가 고친 부분을 사용자수정.md에 남긴다(검토자·제작자에게 넘김). 바뀐 게 없으면 $false
function Add-UserEdit([string]$dir, [string]$title, [string]$old, [string]$new, [bool]$byLine) {
  $sp = $(if ($byLine) { "`n" } else { "\n\s*\n" })
  $a = @((Get-Norm $old) -split $sp | ForEach-Object { $_.Trim() } | Where-Object { $_ })
  $b = @((Get-Norm $new) -split $sp | ForEach-Object { $_.Trim() } | Where-Object { $_ })
  $rem = @($a | Where-Object { $b -notcontains $_ }); $add = @($b | Where-Object { $a -notcontains $_ })
  if (-not $rem.Count -and -not $add.Count) { return $false }
  $e = "## [$(Get-Date -Format 'MM-dd HH:mm')] $title`n"
  foreach ($x in $rem) { $e += "- 고치기 전: 「$x」`n" }
  foreach ($x in $add) { $e += "- 고친 뒤: 「$x」`n" }
  [IO.File]::AppendAllText((Join-Path $dir '사용자수정.md'), "$e`n", $utf8)
  return $true
}
# 문항 파일을 사용자 수정판으로 복사한다(검토 전 상태 → loop가 풀이·검토부터 다시 함)
function New-UserItemVersion([string]$dir, [string]$items, [string]$answers, [string]$why) {
  $li = Get-LatestFile $dir '문항v*-제작.md'; if (-not $li) { return 0 }
  $n = [int]([regex]::Match($li.Name, '\d+').Value); $raw = "$(Read-Shared $li.FullName)"
  $oldItems = Get-Section $raw '2'
  $t = $raw
  if ($items) { $x = Set-Section $t '2' $items; if ($x) { $t = $x } }
  if ($answers) { $t = [regex]::Replace($t, '(?m)(정답 분포\**\s*[:：]\s*\**\s*).+$', { param($m) $m.Groups[1].Value + $answers }, 1) }
  $t = [regex]::Replace($t, '(?s)^## \[사용자 직접 수정[^\n]*\n+', '')
  $n0 = '{0:D2}' -f $n
  $same = ($raw -match '^\s*## \[사용자 직접 수정') -and -not (Test-Path -LiteralPath (Join-Path $dir "문항v$n0-풀이.md")) -and -not (Test-Path -LiteralPath (Join-Path $dir "문항v$n0-검토.md"))
  $tn = $(if ($same) { $n } else { $n + 1 }); $nn = '{0:D2}' -f $tn
  $hd = [regex]::Match($raw, '^\s*## \[사용자 직접 수정[^\n]*').Value
  Write-Utf8 (Join-Path $dir "문항v$nn-제작.md") ($(if ($same) { $hd.Trim() } else { "## [사용자 직접 수정 — 문항 v$tn] 문항 v$n 을 사용자가 직접 고친 판 ($why)" }) + "`n`n" + $t)
  $oc = Get-ItemTotal $oldItems; $nc = Get-ItemTotal $items
  if ($items -and $nc -gt 0 -and $nc -ne $oc) { Write-Utf8 (Join-Path $dir '문항수_사용자.txt') "$nc"; Add-Log $dir "사용자가 문항 수를 ${oc}개 → ${nc}개로 바꿈 — 이후 문항 수 기준은 ${nc}개" }
  return $tn
}
# 승인된 지문(문항 단계의 기준)을 사용자 수정본으로 바꾼다
function Set-ApprovedPassage([string]$dir, [string]$passage) {
  $af = Join-Path $dir '최종지문_원본.md'; $raw = "$(Read-Shared $af)"
  $x = Set-Section $raw '2' $passage; if ($x) { Write-Utf8 $af $x }
  $ff = Join-Path $dir '최종지문.md'; $fr = "$(Read-Shared $ff)"
  if ($fr) { $hd = @(($fr -replace "`r`n", "`n") -split "`n" | Where-Object { $_.StartsWith('#') }) -join "`n"; Write-Utf8 $ff ($hd + "`n# 사용자 직접 수정 반영`n`n" + $passage) }
}
# ── 검토 모드: 사용자가 가져온 지문·문항 세트(세트vNN.md)를 검토하고, 매 단계 사용자가 고를 수 있게 멈춘다 ──
function Test-ReviewMode([string]$dir) { Test-Path -LiteralPath (Join-Path $dir '검토모드.txt') }
function Get-SetVersions([string]$dir) {
  $list = New-Object Collections.Generic.List[int]
  foreach ($f in @(Get-ChildItem -LiteralPath $dir -Filter '세트v*.md' -ErrorAction SilentlyContinue)) { $m = [regex]::Match($f.Name, '^세트v(\d+)\.md$'); if ($m.Success) { $list.Add([int]$m.Groups[1].Value) } }
  $a = $list.ToArray(); [Array]::Sort($a); return , $a
}
function Get-SetPath([string]$dir, [int]$k, [string]$suffix) { Join-Path $dir ('세트v{0:D2}{1}.md' -f $k, $suffix) }
function Test-SetReviewed([string]$dir, [int]$k) {
  if (-not (Test-Path -LiteralPath (Get-SetPath $dir $k '-지문검토'))) { return $false }
  $vp = Get-ViewParts "$(Read-Shared (Get-SetPath $dir $k ''))"
  return (-not $vp.items.Trim()) -or (Test-Path -LiteralPath (Get-SetPath $dir $k '-문항검토'))
}
function Get-Proposal([string]$t) {
  $m = [regex]::Match("$t", '(?s)===\s*수정 제안본 시작\s*===\s*\r?\n(.*?)\r?\n\s*===\s*수정 제안본 끝\s*===')
  if ($m.Success) { return ($m.Groups[1].Value -replace '(?m)^```.*$', '').Trim() } else { return '' }
}
function Get-ReviewVerdict([string]$t) { if ($t -match '(?i)Status\W{0,8}APPROVE') { 'APPROVE' } elseif ($t -match '(?i)Status\W{0,8}REVISE') { 'REVISE' } else { '' } }
# 검토 의견을 이전검토 폴더로 옮긴다(다시 검토할 때)
function Move-SetReviews([string]$dir, [int]$k) {
  $bk = Join-Path $dir '이전검토'; New-Item -ItemType Directory -Force $bk | Out-Null
  foreach ($sfx in '-지문검토', '-문항검토', '-풀이', '-문장검토') {
    $f = Get-SetPath $dir $k $sfx
    if (Test-Path -LiteralPath $f) { Move-Item -LiteralPath $f -Destination (Join-Path $bk ((Get-Date -Format 'MMdd-HHmmss_') + (Split-Path $f -Leaf))) -Force }
  }
}
function Get-Versions([string]$dir, [string]$filter) {
  $list = New-Object Collections.Generic.List[int]
  foreach ($f in @(Get-ChildItem -LiteralPath $dir -Filter $filter -ErrorAction SilentlyContinue)) {
    $m = [regex]::Match($f.Name, '\d+'); if ($m.Success) { $list.Add([int]$m.Value) }
  }
  $list.Sort(); return , $list.ToArray()
}
function Get-Section([string]$text, [string]$num) {
  $m = [regex]::Match("$text", "(?s)(?<![^\n])[ \t]*###\s*$num\.[^\r\n]*\r?\n(.*?)(?=\r?\n###\s*\d+\.|\z)")
  if ($m.Success) { return $m.Groups[1].Value.Trim() } else { return "$text" }
}
# 문항 출제자의 '지문 표지 추가 제안'(- ⓐ | 찾을 구절: 「…」 | 표지 대상: 「…」)을 지문에 넣은 모양 — loop.ps1 Apply-Markers와 같은 규칙(검토 화면 왼쪽 단용)
function Add-ItemMarkers([string]$passage, [string]$itemOut) {
  if ($itemOut -match '^\s*## \[사용자 직접 수정') { return $passage }
  $p = $passage
  foreach ($m in [regex]::Matches((Get-Section $itemOut '1'), '([ⓐ-ⓩ㉠-㉯▣])\s*\|\s*찾을\s*구절\s*[:：]\s*「([^」]+)」\s*\|\s*표지\s*대상\s*[:：]\s*「([^」]+)」')) {
    $mk = $m.Groups[1].Value; $phrase = $m.Groups[2].Value; $target = $m.Groups[3].Value
    if ($p.Contains($(if ($mk -eq '▣') { "▣<$target>" } else { "$mk<" }))) { continue }
    $i = $p.IndexOf($phrase); if ($i -lt 0 -or $p.IndexOf($phrase, $i + 1) -ge 0) { continue }
    $j = $phrase.IndexOf($target); if ($j -lt 0) { continue }
    $p = $p.Substring(0, $i) + $phrase.Substring(0, $j) + "$mk<$target>" + $phrase.Substring($j + $target.Length) + $p.Substring($i + $phrase.Length)
  }
  return (Add-PassageBoxes $p (Get-Section $itemOut '2')).Text
}
function Get-State([string]$dir) {
  $st = Read-Shared (Join-Path $dir '상태.txt')
  $parts = @('', '', '')
  if ($st) { $parts = @($st.Trim().Split('|')) + @('', '', '') }
  return @{ phase = $parts[0]; cur = $parts[1]; raw = "$st".Trim(); since = $(if ($st) { $st.Trim().Split('|')[-1] } else { '' }) }
}
function Get-RunPid([string]$dir) {
  $st = Get-State $dir
  if (-not $st.phase -or $st.phase -eq '종료') { return 0 }
  $t = Read-Shared (Join-Path $dir 'pid.txt'); $id = 0
  if (-not $t -or -not [int]::TryParse($t.Trim(), [ref]$id)) { return 0 }
  $p = Get-Process -Id $id -ErrorAction SilentlyContinue
  if ($p -and $p.ProcessName -like 'powershell*') { return $id }
  return 0
}
function Resolve-Job([string]$name) {
  if (-not $name -or $name -match '[\\/]' -or $name -match '^\.+$') { return $null }
  $d = Join-Path $results $name
  if (Test-Path -LiteralPath $d -PathType Container) { return $d }
  return $null
}
# ── 문장 검토: 작업별 기록 읽기 · 따로 부르기(화면 [문장 검토]) ──
$proofTmp = Join-Path $root '문장검토임시'   # 작업 없이(새 지문 입력 중) 부를 때
function Get-ProofText([string]$path, [bool]$busy, [string]$what) {
  $t = "$(Read-Shared $path)"
  if ($t) { return $t }
  if ($busy) { return "(${what} 문장 검토 중입니다… 오타·맞춤법·비문·중의적 표현을 문장 단위로 봅니다)" }
  return ''
}
# 상태 문구에 붙일 ' · 문장 필수 n·권고 m' (결과 표의 '구분' 칸을 센다)
function Get-ProofNote([string]$t) {
  if (-not $t -or $t.TrimStart().StartsWith('(')) { return '' }
  $m = ([regex]::Matches($t, '(?m)^\|\s*\d+\s*\|\s*필수')).Count
  $s = ([regex]::Matches($t, '(?m)^\|\s*\d+\s*\|\s*권고')).Count
  return " · 문장 필수 $m·권고 $s"
}
# ── AI 엔진: 작업마다 엔진.json에 따로 저장한다(창끼리 섞이지 않게). loop.ps1이 다음 호출부터 읽어 쓴다 ──
function Get-EngineSpec($b) {
  # 예전 설정의 'claude'는 agy의 클로드 모델이라는 뜻이었다. 저절로 Claude 앱의 토큰을 쓰지 않게 Gemini로 읽는다
  $provider = "$($b.provider)".ToLower(); if ($providers -notcontains $provider) { $provider = 'gemini' }
  $model = "$($b.model)".Trim(); $effort = "$($b.effort)"
  if ($provider -eq 'cc') { if ($claudeModels -notcontains $model) { $model = '' }; if ($efforts -notcontains $effort) { $effort = '' } }
  else { $effort = ''; if ($model -notmatch '^gemini[a-zA-Z0-9._-]*$') { $model = '' } }   # 제미나이는 모델 이름 끝(-medium 등)이 노력이다
  $max = 5; if (-not [int]::TryParse("$($b.maxRounds)", [ref]$max)) { $max = 5 }
  return [ordered]@{ provider = $provider; model = $model; effort = $effort; maxRounds = [math]::Max(0, [math]::Min(99, $max)) }
}
function Read-EngineJson([string]$path) {
  $t = Read-Shared $path; if (-not $t) { return $null }
  try { $j = $t | ConvertFrom-Json; if (@('gemini', 'cc', 'claude') -contains "$($j.provider)") { return $j } } catch { }
  return $null
}
# 작업의 엔진 설정. 이 기능이 생기기 전 작업은 진행 기록의 마지막 '── 실행' 줄에서 읽는다
function Get-JobEngine([string]$dir) {
  $j = Read-EngineJson (Join-Path $dir '엔진.json')
  if ($j) { return Get-EngineSpec $j }
  $m = [regex]::Matches("$(Read-Shared (Join-Path $dir '진행기록.log'))", '(?m)── .*?, (단계별 최대 (\d+) 회차|회차 제한 없음), 엔진: (\w+), 모델: ([^,\s)]+)(?:, 노력: (\w+))?\) ──')
  if (-not $m.Count) { return $null }
  $g = $m[$m.Count - 1].Groups
  return Get-EngineSpec @{ provider = $g[3].Value; model = ($g[4].Value -replace '^기본$', ''); effort = ($g[5].Value -replace '^기본$', ''); maxRounds = $(if ($g[2].Success) { $g[2].Value } else { '0' }) }
}
function Set-JobEngine([string]$dir, $b) {
  $t = (Get-EngineSpec $b) | ConvertTo-Json -Compress
  # loop.ps1이 읽는 순간과 겹치면 잠깐 뒤 다시 쓴다
  for ($i = 0; ; $i++) { try { Write-Utf8 (Join-Path $dir '엔진.json') $t; return } catch { if ($i -ge 20) { throw }; Start-Sleep -Milliseconds 50 } }
}
# 화면에 보일 엔진: 고른 설정 + 돌고 있으면 지금 단계가 실제로 쓰는 엔진(using). old = 이 기능이 생기기 전에 시작해 다음 단계에 반영되지 않는 실행
function Get-EngineView([string]$dir, [bool]$running, [string]$phase) {
  $e = Get-JobEngine $dir; if (-not $e) { return $null }
  $e.using = $null; $e.old = $false
  if ($running) {
    $u = Read-EngineJson (Join-Path $dir '엔진사용.json')
    if ($u) { $e.using = @{ provider = "$($u.provider)"; model = "$($u.model)"; effort = "$($u.effort)"; auto = [bool]$u.auto; until = "$($u.until)" } } elseif ($phase -ne '준비') { $e.old = $true }
  }
  return $e
}
function Get-AgentArgs($b) {
  $e = Get-EngineSpec $b
  $a = " -Provider $($e.provider)"
  if ($e.model) { $a += " -Model $($e.model)" }
  if ($e.effort) { $a += " -Effort $($e.effort)" }
  return $a
}
function Get-ProofPlace([string]$job) {
  $d = $(if ($job) { Resolve-Job $job } else { $null })
  if ($d) { return @{ run = $d; dir = (Join-Path $d '문장검토') } }
  return @{ run = $proofTmp; dir = $proofTmp }
}
function Start-Proofread($b) {
  $passage = "$($b.passage)".Trim(); $items = "$($b.items)".Trim()
  if (-not $passage -and -not $items) { throw '검토할 글이 없습니다.' }
  if (($passage.Length + $items.Length) -gt 80000) { throw '글이 너무 깁니다(8만 자 이하로 나눠 주세요).' }
  $pl = Get-ProofPlace "$($b.job)"
  if (-not (Test-Path -LiteralPath $pl.dir)) { New-Item -ItemType Directory -Force $pl.dir | Out-Null }
  if ($pl.dir -eq $proofTmp) {
    # 임시 폴더는 일주일 지난 것을 지운다
    Get-ChildItem -LiteralPath $proofTmp -File -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-7) } | Remove-Item -Force -ErrorAction SilentlyContinue
  }
  $label = ("$($b.label)" -replace '[\r\n]', ' ').Trim(); if (-not $label) { $label = '사용자가 붙여 넣은 글' }
  $id = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
  $f = @{ in = (Join-Path $pl.dir "$id-입력.md"); out = (Join-Path $pl.dir "$id-결과.md"); state = (Join-Path $pl.dir "$id-상태.json"); pid = (Join-Path $pl.dir "$id-pid.txt") }
  $t = "# 검토 범위`n사용자가 직접 요청한 문장 검토 — $label. 아래에 들어온 글(지문·문항)을 모두 검토한다. 쓰는 중인 초안일 수 있으니 미완성 문단은 문장 단위로만 본다.`n"
  if ($passage) { $t += "`n# 검토 대상 지문`n$passage`n" }
  if ($items) { $t += "`n# 검토 대상 문항 (발문·선지·<보기>)`n$items`n" }
  Write-Utf8 $f.in $t
  Write-Utf8 $f.state ((@{ state = 'running'; at = (Get-Date -Format 's'); label = $label } | ConvertTo-Json -Compress))
  $a = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -RunDir "{1}" -ProofIn "{2}" -ProofOut "{3}" -ProofState "{4}"' -f (Join-Path $root 'loop.ps1'), $pl.run, $f.in, $f.out, $f.state
  # 빠른 검토(외부 AI)는 가벼운 모델·낮음 고정, 엔진은 고른 것을 따른다(loop.ps1 Get-UseEngine)
  $pe = $(if ($b.provider) { (Get-EngineSpec $b).provider } elseif ($pl.run -ne $proofTmp -and ($je = Get-JobEngine $pl.run)) { $je.provider } else { 'gemini' })
  $a += " -Provider $pe"
  $psi = New-Object Diagnostics.ProcessStartInfo 'powershell.exe', $a
  $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
  $p = [Diagnostics.Process]::Start($psi)
  Write-Utf8 $f.pid "$($p.Id)"
  if ($pl.run -ne $proofTmp) { Add-Log $pl.run "빠른 검토 · 외부 AI 요청 ($label, $(if ($pe -eq 'gemini') { 'Gemini Hydrogen·낮음' } else { 'Claude Sonnet 5.6·낮음' })) — 결과는 화면 오른쪽 빠른 검토 창과 '문장검토' 폴더" }
  return $id
}
function Get-Proofread([string]$job, [string]$id) {
  if ($id -notmatch '^\d{8}-\d{6}-\d{3}$') { return @{ state = 'error'; error = '잘못된 요청입니다.' } }
  $pl = Get-ProofPlace $job
  $raw = Read-Shared (Join-Path $pl.dir "$id-상태.json")
  if (-not $raw) { return @{ state = 'error'; error = '검토 기록을 찾지 못했습니다.' } }
  try { $s = $raw | ConvertFrom-Json } catch { return @{ state = 'running' } }
  $o = @{ state = "$($s.state)"; label = "$($s.label)"; error = "$($s.error)"; sec = $s.sec; must = $s.must; should = $s.should; at = "$($s.at)"; text = ''; engine = "$($s.engine)"; done = $s.done; total = $s.total; note = "$($s.note)" }
  if ($o.state -eq 'running') {
    $pidT = "$(Read-Shared (Join-Path $pl.dir "$id-pid.txt"))".Trim(); $n = 0
    $alive = [int]::TryParse($pidT, [ref]$n) -and [bool](Get-Process -Id $n -ErrorAction SilentlyContinue)
    $fresh = $false; try { $fresh = ((Get-Date) - [datetime]::Parse($o.at)).TotalSeconds -lt 15 } catch { }
    if (-not $alive -and -not $fresh) { $o.state = 'error'; $o.error = '검토가 중간에 끝났습니다. 다시 눌러 주세요.' }
  }
  if ($o.state -eq 'done') { $o.text = "$(Read-Shared (Join-Path $pl.dir "$id-결과.md"))" }
  return $o
}
# ── 빠른 검토의 '로컬 AI' (토큰 0): 로컬검토.py — 규칙·형태소 검사(맞춤법점검.py)에 Gemma의 오타 보조와 '뜻이 반대인 문장'을 더함 ──
#   이 PC 안에서만 돈다(1분 안팎). 외부 AI처럼 상태 파일을 화면이 읽어 가며 기다린다. 모델·실행 도구가 없으면 규칙 검사만 한다.
function Start-LocalProof($b) {
  $passage = "$($b.passage)".Trim(); $items = "$($b.items)".Trim()
  if (-not $passage -and -not $items) { throw '검사할 글이 없습니다.' }
  if (($passage.Length + $items.Length) -gt 80000) { throw '글이 너무 깁니다(8만 자 이하로 나눠 주세요).' }
  $pl = Get-ProofPlace "$($b.job)"
  if (-not (Test-Path -LiteralPath $pl.dir)) { New-Item -ItemType Directory -Force $pl.dir | Out-Null }
  $label = ("$($b.label)" -replace '[\r\n]', ' ').Trim(); if (-not $label) { $label = '사용자가 붙여 넣은 글' }
  $label += ' · 로컬 AI'
  $id = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
  $f = @{ in = (Join-Path $pl.dir "$id-입력.json"); out = (Join-Path $pl.dir "$id-결과.md"); state = (Join-Path $pl.dir "$id-상태.json") }
  $at = Get-Date -Format 's'
  Write-Utf8 $f.in ((@{ passage = $passage; items = $items; answers = "$($b.answers)"; label = $label; at = $at } | ConvertTo-Json -Compress))
  Write-Utf8 $f.state ((@{ state = 'running'; at = $at; label = $label; engine = 'local' } | ConvertTo-Json -Compress))
  $py = Get-Python; if (-not $py) { throw '파이썬(py)을 찾지 못했습니다.' }
  $psi = New-Object Diagnostics.ProcessStartInfo $py.Exe, ($py.Pre + ' ' + (Format-PyArgs @((Join-Path $root '로컬검토.py'), $f.in, $f.out, $f.state)))
  $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
  $p = [Diagnostics.Process]::Start($psi)
  Write-Utf8 (Join-Path $pl.dir "$id-pid.txt") "$($p.Id)"
  if ($pl.run -ne $proofTmp) { Add-Log $pl.run "빠른 검토 · 로컬 AI(토큰 0) — $label · 결과는 화면 오른쪽 빠른 검토 창과 '문장검토' 폴더" }
  return $id
}
function Get-Jobs {
  $out = New-Object Collections.ArrayList
  foreach ($d in @(Get-ChildItem -LiteralPath $results -Directory | Sort-Object Name -Descending)) {
    $m = [regex]::Match($d.Name, '^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})\d{2}_(.*)$')
    $label = $(if ($m.Success) { "$($m.Groups[2].Value)-$($m.Groups[3].Value) $($m.Groups[4].Value):$($m.Groups[5].Value) · $($m.Groups[6].Value.Trim(""' "))" } else { $d.Name })
    $status = '멈춤'
    $run = (Get-RunPid $d.FullName) -ne 0
    if ($run) { $status = '진행 중' }
    elseif (Test-Path -LiteralPath (Join-Path $d.FullName '최종_지문과문항.md')) { $status = $(if (Test-FinalStale $d.FullName) { '최종 검토 전' } elseif (Get-FinalFlag $d.FullName) { '최종 검토 지적 남음' } elseif (Test-HsStale $d.FullName) { '해설 전' } else { '완료' }) }
    elseif (Test-ReviewMode $d.FullName) { $ks = Get-SetVersions $d.FullName; $status = $(if ($ks.Count -and (Test-SetReviewed $d.FullName $ks[-1]) -and -not (Test-Path -LiteralPath (Join-Path $d.FullName 'AI수정요청.txt'))) { "검토 · 세트 v$($ks[-1]) 결정 대기" } else { '검토 모드 · 멈춤' }) }
    elseif (Test-Path -LiteralPath (Join-Path $d.FullName '최종지문.md')) { $status = '지문 승인' }
    elseif (Test-Path -LiteralPath (Join-Path $d.FullName '최종구조.md')) { $status = '구조 수용' }
    [void]$out.Add(@{ name = $d.Name; label = $label; status = $status })
  }
  return , $out.ToArray()
}
function Format-Elapsed([string]$iso) {
  try { $el = (Get-Date) - [datetime]::Parse($iso) } catch { return '' }
  if ($el.TotalHours -ge 1) { return ('{0}시간 {1}분' -f [int][math]::Floor($el.TotalHours), $el.Minutes) }
  return ('{0}분 {1:D2}초' -f $el.Minutes, $el.Seconds)
}
function Or-Dash([string]$t) { if ($t) { $t } else { '판정 불명' } }
function Pick([int[]]$vers, [int]$want) {
  if ($vers.Count -eq 0) { return 0 }
  if ($want -gt 0 -and $vers -contains $want) { return $want }
  return $vers[-1]
}

# ── 작업 상태 한 번에 모으기 ─────────────────────────────────
function Get-JobState([string]$dir, [int]$wantS, [int]$wantP, [int]$wantI, [int]$wantH = 0) {
  $chatMarks = Get-ChatMarks $dir   # 늦게 온 채팅 답의 적용이 상태를 바꿀 수 있으므로 맨 먼저 본다
  $st = Get-State $dir
  $runPid = Get-RunPid $dir
  $running = $runPid -ne 0
  $stopReq = $running -and (Test-Path -LiteralPath (Join-Path $dir 'STOP'))
  $final = Test-Path -LiteralPath (Join-Path $dir '최종_지문과문항.md')
  $pOk = Test-Path -LiteralPath (Join-Path $dir '최종지문.md')
  $pvs = Get-Versions $dir 'v*-집필.md'
  $ivs = Get-Versions $dir '문항v*-제작.md'
  $svs = Get-Versions $dir '구조v*-설계.md'
  $sOk = Test-Path -LiteralPath (Join-Path $dir '최종구조.md')
  # 구조 단계가 생기기 전에 시작된 작업
  $sLegacy = (-not $sOk) -and $svs.Count -eq 0 -and ($pvs.Count -gt 0 -or $pOk)
  $sPhase = @('첨부요약', '자료조사', '구조설계', '구조설계분석', '샘플분석', '구조검토') -contains $st.phase

  # 상태 문구
  $kind = 'idle'; $text = '대기 중'
  if ($phaseText.ContainsKey($st.phase)) {
    if ($running) { $kind = 'run'; $text = ($phaseText[$st.phase] -f $st.cur) + '…' }
    else { $kind = 'warn'; $text = '멈춤 — 작업이 중간에 끊겼습니다. [이어서 하기]로 계속할 수 있습니다.' }
  } elseif ($st.phase -eq '준비') { $kind = $(if ($running) { 'run' } else { 'warn' }); $text = $(if ($running) { '준비 중…' } else { '멈춤 — 시작 직후 끊겼습니다. [이어서 하기]로 계속할 수 있습니다.' }) }
  elseif ($st.phase -eq '종료') { $kind = 'stop'; $text = "멈춤 — $($st.cur)" }
  # 고른 엔진의 한도가 바닥나 기다리는 중(loop.ps1 Wait-Limit): 하던 단계는 그대로 두고 문구만 바꾼다
  $lw = $(if ($running) { "$(Read-Shared (Join-Path $dir '한도대기.txt'))".Trim() } else { '' }); $until = [DateTime]::MinValue
  if ($lw -and [DateTime]::TryParse($lw.Split('|')[0], [ref]$until)) {
    $left = [int][math]::Max(0, [math]::Ceiling(($until - (Get-Date)).TotalMinutes)); $h12 = $until.Hour % 12; if ($h12 -eq 0) { $h12 = 12 }
    $leftText = $(if ($left -ge 60) { "$([math]::Floor($left / 60))시간 $($left % 60)분" } else { "${left}분" })
    $text = "사용 한도 대기 중 — $(if ($until.Hour -lt 12) { '오전' } else { '오후' }) ${h12}:$('{0:D2}' -f $until.Minute)에 자동으로 이어 함 (남은 시간 $leftText) · AI 엔진을 바꾸면 바로 이어 함 · 하던 일: " + ($text -replace '…$', '')
  }
  $frOk = $final -and -not (Test-FinalStale $dir)
  $hsPend = $frOk -and (Test-HsStale $dir)
  $frFlag = $(if ($frOk) { Get-FinalFlag $dir } else { 0 })
  if ($final -and -not $running) {
    if ($frFlag -and -not (Test-Path -LiteralPath (Join-Path $dir 'EDIT_PAUSED'))) {
      $kind = 'warn'
      $text = "최종 검토 지적 ${frFlag}건 남음 — [이어서 하기]를 누르면 $(if (Test-ReviewMode $dir) { 'AI가 지문·문항을 고쳐 새 세트를 만들고 다시 검토합니다.' } else { '지문·문항 제작자가 고치고 검토를 다시 받습니다.' }) 지적을 그대로 두고 해설로 가려면 [↺ 단계 다시 하기] → [해설 새로 쓰기]를 고르세요.$(if ($st.cur -like '오류*') { " (직전 오류: $($st.cur))" })"
    }
    elseif ($frOk -and -not $hsPend) { $kind = 'done' }
    elseif ($hsPend -and (Test-Path -LiteralPath (Join-Path $dir 'EDIT_PAUSED'))) { $kind = 'warn'; $text = '일시 정지 — 해설 직접 수정 중입니다.' }
    elseif ($hsPend) {
      $kind = 'warn'
      $text = $(if ($st.phase -eq '종료' -and $st.cur -match '해설|오류|정지') { "해설 전 — $($st.cur)" } elseif (Test-Path -LiteralPath (Join-Path $dir '최종_해설.md')) { '해설 다시 쓸 차례 — 해설을 쓴 뒤 최종본이 바뀌었습니다. [이어서 하기]를 누르면 바뀐 곳에 맞춰 해설을 고치고 검토합니다.' } else { '해설 전 — 최종 검토까지 끝났습니다. [이어서 하기]를 누르면 해설 작성·검토(5단계)를 합니다.' })
    }
    elseif (Test-Path -LiteralPath (Join-Path $dir 'EDIT_PAUSED')) { $kind = 'warn'; $text = '일시 정지 — 직접 수정 중입니다. 저장하면 최종 검토를 이어서 합니다.' }
    else { $kind = 'warn'; $text = '최종 검토 전 — 최종본이 바뀌었습니다. [최종 검토 요청] 또는 [이어서 하기]를 누르면 최종 검토만 다시 합니다.' }
  } elseif (-not $running -and (Test-Path -LiteralPath (Join-Path $dir 'EDIT_PAUSED'))) { $kind = 'warn'; $text = '일시 정지 — 직접 수정 중입니다. 저장하면 고친 내용까지 포함해 검토를 이어서 합니다.' }
  $frs = Get-Versions $dir '최종검토v*.md'
  $fr = $(if ($frs.Count) { "$(Read-Shared (Join-Path $dir ('최종검토v{0:D2}.md' -f $frs[-1])))" } elseif ($running -and $st.phase -eq '최종검토') { '(최종 검토 중입니다… 구조·지문·문항 기준을 모두 다시 적용하고, 오타·비문까지 살핍니다)' } else { '(문항이 승인되면 최종 검토가 이어집니다)' })
  $ue = "$(Read-Shared (Join-Path $dir '사용자수정.md'))"
  # 5단계 해설 작성·검토
  $hvs = Get-Versions $dir '해설v*-작성.md'
  $hv = Pick $hvs $wantH; $hw = ''; $hr = ''
  $hsOk = $frOk -and -not $frFlag -and -not $hsPend -and (Test-Path -LiteralPath (Join-Path $dir '최종_해설.md'))
  if ($hv) {
    $nn = '{0:D2}' -f $hv
    $hw = "$(Read-Shared (Join-Path $dir "해설v$nn-작성.md"))"
    $hr = "$(Read-Shared (Join-Path $dir "해설v$nn-검토.md"))"
    if (-not $hr) { $hr = $(if ($running -and $st.phase -eq '해설검토' -and $st.cur -eq "$hv") { "(해설 v$hv 검토 중입니다… 선지마다 직접 풀어 보고 해설의 인용·판정과 대조합니다)" } else { "(해설 v$hv 은 아직 검토 전입니다)" }) }
  } else {
    $hw = $(if ($running -and $st.phase -eq '해설작성') { '(해설 v1을 쓰는 중입니다… 지문 해설 → 문단별 핵심 → 문항별 출제 의도·정답/오답 해설 순서로 씁니다)' } elseif ($frOk) { '(아직 해설이 없습니다. [이어서 하기]를 누르면 해설 작성·검토를 합니다)' } else { '(최종 검토가 끝나면 해설 작성이 이어집니다)' })
    $hr = '(아직 해설 검토 의견이 없습니다)'
  }

  # 정리본(지문과 문항만)
  $view = Read-Shared (Join-Path $dir '지문과문항.md')
  if (-not $view) {
    $old = Read-Shared (Join-Path $dir '최종지문.md')
    if ($old) {
      $ov = [regex]::Match($old, 'v(\d+)').Groups[1].Value
      $view = "□ 지문 v$ov 승인 — [이어서 하기]를 누르면 문항 제작이 시작됩니다`n`n[지문]`n`n" + (($old -split "`r?`n" | Where-Object { -not $_.StartsWith('#') }) -join "`n").Trim()
    } elseif ($pvs.Count) {
      $raw = Read-Shared (Join-Path $dir ('v{0:D2}-집필.md' -f $pvs[-1]))
      $view = "□ 지문 v$($pvs[-1]) (승인 전)`n`n[지문]`n`n" + (Get-Section $raw '2')
    } else { $view = '' }
  }

  # 구조 설계·검토(+샘플 구조 분석)
  $sv = Pick $svs $wantS; $sd = ''; $sr = ''
  if ($sv) {
    $nn = '{0:D2}' -f $sv
    $sd = "$(Read-Shared (Join-Path $dir "구조v$nn-설계.md"))"
    $sr = "$(Read-Shared (Join-Path $dir "구조v$nn-검토.md"))"
    if (-not $sr) {
      if ($running -and $st.cur -eq "$sv" -and $st.phase -eq '구조검토') { $sr = "(지문 제작자가 구조 v$sv 을 검토하는 중입니다… 의심 가는 사실은 직접 찾아 확인합니다)" }
      elseif ($running -and $st.phase -eq '샘플분석') { $sr = "(지문 제작자가 샘플 구조를 분석하는 중입니다… 끝나면 구조 v$sv 검토가 이어집니다)" }
      else { $sr = "(구조 v$sv 은 아직 검토 전입니다)" }
    }
  } else {
    $sd = $(if ($running -and $st.phase -eq '첨부요약') { '(첨부한 자료를 읽고 한 문장으로 요약하는 중입니다…)' } elseif ($running -and $st.phase -eq '자료조사') { '(한 문장 요약만 보고 소재 자료를 조사하는 중입니다… 끝나면 첨부 자료와 연계율대로 섞어 구조 v1을 짭니다)' } elseif ($running -and $sPhase) { '(구조 설계자가 소재 자료를 탐색하며 구조 v1을 짜는 중입니다…)' } elseif ($sLegacy) { '(이 작업은 구조 설계 단계가 생기기 전에 시작되어 구조 설계가 없습니다)' } else { '(아직 구조 설계가 없습니다)' })
    $sr = $(if ($sLegacy) { '(구조 설계가 없는 이전 작업입니다)' } else { '(아직 구조 검토가 없습니다)' })
  }
  # 파일을 첨부한 작업: 구조 설계 맨 위에 첨부 파일·연계율·한 문장 요약을 보여 준다
  $at = Get-Attach $dir
  if ($at) {
    $lk = $(if ($sv) { "$(Read-Shared (Join-Path $dir "구조v$nn-연계율.md"))".Trim() } else { '' })
    $as = "$(Read-Shared (Join-Path $dir '첨부요약.md'))".Trim()
    $sd = "- **첨부 자료** $($at.name) · **연계율 $($at.ratio)%**$(if ($lk) { "`n- **실측** $lk" })$(if ($as) { "`n- **한 문장 요약(자료 조사의 바탕)** $as" })`n`n" + $sd
  }
  $sa = "$(Read-Shared (Join-Path $dir '샘플구조분석.md'))"
  $sItems = "$(Read-Shared (Join-Path $dir '샘플_문항.md'))"
  if ($sa -and $sItems) {
    $n = @($sItems -split "`r?`n" | Where-Object { $_ -match '^\s*\d{1,2}\s*[.．]\s*\S' -and $_ -match '[?？]' }).Count
    $sa = "※ 샘플에 함께 들어 있던 문항 $($n)개는 떼어 내고 지문만 분석했습니다. 떼어 낸 문항은 3단계 문항 제작부터 참고합니다 (결과 폴더의 샘플_문항.md).`n`n" + $sa
  }
  if (-not $sa) {
    $smp = "$(Read-Shared (Join-Path $dir '샘플.md'))"
    $sa = $(if ($running -and @('구조설계분석', '샘플분석', '자료조사') -contains $st.phase) { '(지문 제작자가 샘플 구조를 분석하는 중입니다… 이 분석이 구조를 수용·거부하는 기준이 됩니다)' } elseif ($sLegacy) { '(구조 설계가 없는 이전 작업입니다)' } elseif (-not $smp.Trim()) { '(샘플이 없어 분석하지 않았습니다. 구조는 평가원 기출의 일반 구조를 기준으로 검토합니다)' } else { '(아직 샘플 구조 분석이 없습니다)' })
  }

  # 지문 제작·검토
  $pv = Pick $pvs $wantP; $pw = ''; $pr = ''; $px = ''; $prSrc = ''
  if ($pv) {
    $nn = '{0:D2}' -f $pv
    $pw = "$(Read-Shared (Join-Path $dir "v$nn-집필.md"))"
    if ($pw -and $pw -notmatch '^\s*\(') { $prSrc = Get-Section $pw '2' }   # 검토 화면 왼쪽 단: 검토자가 본 그 판의 지문 본문
    $pr = "$(Read-Shared (Join-Path $dir "v$nn-검토.md"))"
    $px = Get-ProofText (Join-Path $dir "v$nn-문장검토.md") ($running -and $st.phase -eq '검토' -and $st.cur -eq "$pv") "지문 v$pv"
    if (-not $pr) { $pr = $(if ($running -and $st.phase -eq '검토' -and $st.cur -eq "$pv") { "(지문 v$pv 검토 중입니다…)" } else { "(지문 v$pv 은 아직 검토 전입니다)" }) }
  } else {
    $pw = $(if ($running -and $st.phase -eq '집필') { '(지문 v1을 쓰는 중입니다…)' } elseif (-not $sOk -and -not $sLegacy) { '(구조 설계를 지문 제작자가 수용하면 지문 집필이 시작됩니다)' } else { '(아직 지문이 없습니다)' })
    $pr = '(아직 검토 의견이 없습니다)'
  }

  # 문항 제작·검토(+블라인드 풀이)
  $iv = Pick $ivs $wantI; $iw = ''; $ir = ''; $solve = ''; $ipx = ''; $irSrc = ''; $irPass = ''
  if ($iv) {
    $nn = '{0:D2}' -f $iv
    $iw = "$(Read-Shared (Join-Path $dir "문항v$nn-제작.md"))"
    if ($iw) {
      # 검토 화면 왼쪽 단: 그 판의 문항 + 표지를 넣은 승인 지문(문항 검토자가 본 모양)
      $irSrc = Get-Section $iw '2'
      $ap = "$(Read-Shared (Join-Path $dir '최종지문_원본.md'))"
      if ($ap) { $irPass = Add-ItemMarkers (Get-Section $ap '2') $iw } else { $irPass = (Get-ViewParts $view).passage }
    }
    $ir = "$(Read-Shared (Join-Path $dir "문항v$nn-검토.md"))"
    $solve = "$(Read-Shared (Join-Path $dir "문항v$nn-풀이.md"))"
    $ipx = Get-ProofText (Join-Path $dir "문항v$nn-문장검토.md") ($running -and $st.phase -eq '문항검토' -and $st.cur -eq "$iv") "문항 v$iv"
    if (-not $ir) {
      if ($running -and $st.cur -eq "$iv" -and $st.phase -eq '문항검토') { $ir = "(문항 v$iv 검토 중입니다…)" }
      elseif ($running -and $st.cur -eq "$iv" -and $st.phase -eq '블라인드풀이') { $ir = "(문항 v$iv 블라인드 풀이 중입니다… 끝나면 검토가 이어집니다)" }
      else { $ir = "(문항 v$iv 은 아직 검토 전입니다)" }
    }
  } else {
    $iw = $(if ($running -and $st.phase -eq '문항제작') { '(문항 v1을 만드는 중입니다…)' } else { '(지문이 승인되면 문항 제작이 시작됩니다)' })
    $ir = '(아직 문항 검토 의견이 없습니다)'
  }

  # 멈춘 상태에서 [이어서 하기]를 누르면 다시 시작할 단계(진행 표시줄용, 0~6)
  #   0 구조 설계, 1 구조 검토, 2 지문 집필, 3 지문 검토, 4 문항 제작, 5 블라인드 풀이, 6 문항 검토
  $has = { param($n) $f = Join-Path $dir $n; (Test-Path -LiteralPath $f) -and (Get-Item -LiteralPath $f).Length -gt 0 }
  $resume = 0
  if ($pOk) {
    $resume = 4
    if ($ivs.Count) { $nn = '{0:D2}' -f $ivs[-1]; if (-not (& $has "문항v$nn-풀이.md")) { $resume = 5 } elseif (-not (& $has "문항v$nn-검토.md")) { $resume = 6 } }
  } elseif ($pvs.Count) { $resume = $(if (& $has ('v{0:D2}-검토.md' -f $pvs[-1])) { 2 } else { 3 }) }
  elseif ($sOk) { $resume = 2 }
  elseif ($svs.Count -and -not (& $has ('구조v{0:D2}-검토.md' -f $svs[-1]))) { $resume = 1 }
  if ($final -and (-not $frOk -or $frFlag)) { $resume = 7 }
  elseif ($hsPend) { $resume = 8; if ($hvs.Count -and -not (& $has ('해설v{0:D2}-검토.md' -f $hvs[-1]))) { $resume = 9 } }

  # 검토 모드: 지문·문항 탭에 세트별 검토·AI 수정 결과를 보여 준다
  $rm = Test-ReviewMode $dir; $decide = ''; $setV = 0; $rmInfo = $null
  if ($rm) {
    $ks = Get-SetVersions $dir; $setV = $(if ($ks.Count) { $ks[-1] } else { 0 })
    $pvs = $ks; $ivs = $ks; $sLegacy = $false
    $sd = '(검토 모드 — 사용자가 가져온 지문·문항을 검토하므로 구조 설계 단계가 없습니다)'; $sr = $sd; $sa = $sd
    $pv = Pick $ks $wantP; $iv = Pick $ks $wantI
    $none = { param($k) "(세트 v$k 은 사용자가 넣거나 직접 고친 판이라 AI 수정 기록이 없습니다)" }
    $prSrc = ''; $irSrc = ''; $irPass = ''
    if ($pv) {
      $prSrc = (Get-ViewParts "$(Read-Shared (Get-SetPath $dir $pv ''))").passage
      $pw = "$(Read-Shared (Get-SetPath $dir $pv '-지문수정'))"; if (-not $pw) { $pw = & $none $pv }
      $pr = "$(Read-Shared (Get-SetPath $dir $pv '-지문검토'))"
      $px = Get-ProofText (Get-SetPath $dir $pv '-문장검토') ($running -and $st.phase -eq '세트검토' -and $st.cur -eq "$pv") "세트 v$pv"
      if (-not $pr) { $pr = $(if ($running -and $st.phase -eq '세트검토' -and $st.cur -eq "$pv") { "(세트 v$pv 지문 검토 중입니다… 문항 검토와 동시에 진행합니다)" } else { "(세트 v$pv 은 아직 지문 검토 전입니다)" }) }
    }
    if ($iv) {
      $vp = Get-ViewParts "$(Read-Shared (Get-SetPath $dir $iv ''))"; $irSrc = $vp.items; $irPass = $vp.passage
      $iw = "$(Read-Shared (Get-SetPath $dir $iv '-문항수정'))"; if (-not $iw) { $iw = & $none $iv }
      $ir = "$(Read-Shared (Get-SetPath $dir $iv '-문항검토'))"; $solve = "$(Read-Shared (Get-SetPath $dir $iv '-풀이'))"
      $ipx = Get-ProofText (Get-SetPath $dir $iv '-문장검토') ($running -and $st.phase -eq '세트검토' -and $st.cur -eq "$iv") "세트 v$iv"
      if (-not $ir) {
        $hasI = (Get-ViewParts "$(Read-Shared (Get-SetPath $dir $iv ''))").items.Trim()
        $ir = $(if (-not $hasI) { "(세트 v$iv 에는 문항이 없습니다)" } elseif ($running -and $st.phase -eq '세트검토' -and $st.cur -eq "$iv") { $(if ($solve) { "(세트 v$iv 문항 검토 중입니다…)" } else { "(세트 v$iv 블라인드 풀이 중입니다… 끝나면 문항 검토가 이어집니다)" }) } else { "(세트 v$iv 은 아직 문항 검토 전입니다)" })
      }
    }
    $aiReq = Test-Path -LiteralPath (Join-Path $dir 'AI수정요청.txt')
    $reviewed = $setV -and (Test-SetReviewed $dir $setV)
    $rmInfo = @{ setV = $setV; reviewed = [bool]$reviewed; aiReq = $aiReq; pVerdict = ''; iVerdict = ''; hasItems = $false }
    if ($setV) {
      $rmInfo.pVerdict = Get-ReviewVerdict "$(Read-Shared (Get-SetPath $dir $setV '-지문검토'))"
      $rmInfo.iVerdict = Get-ReviewVerdict "$(Read-Shared (Get-SetPath $dir $setV '-문항검토'))"
      $rmInfo.hasItems = [bool](Get-ViewParts "$(Read-Shared (Get-SetPath $dir $setV ''))").items.Trim()
    }
    if ($final -and -not $frOk -and -not $running -and -not $frs.Count -and -not (Test-Path -LiteralPath (Join-Path $dir 'EDIT_PAUSED'))) {
      $text = '최종본으로 확정함 — [최종 검토 요청]을 누르면 구조·지문·문항 기준과 오타·비문을 한 번에 점검합니다. 바로 한글 파일로 추출해도 됩니다.'
    }
    if (-not $final) {
      $resume = $(if ($aiReq -and $reviewed) { 2 } else { 3 })
      if (-not $running -and -not (Test-Path -LiteralPath (Join-Path $dir 'EDIT_PAUSED'))) {
        if ($reviewed -and -not $aiReq) {
          $decide = 'reviewed'; $kind = 'decide'
          $text = "세트 v$setV 검토 완료 — 지문 $(Or-Dash $rmInfo.pVerdict)$(if ($rmInfo.hasItems) { " · 문항 $(Or-Dash $rmInfo.iVerdict)" })$(Get-ProofNote "$(Read-Shared (Get-SetPath $dir $setV '-문장검토'))"). 피드백을 보고 [직접 수정] · [AI에게 수정 맡기기] · [이대로 확정] 중에서 고르세요."
        } elseif (-not $reviewed -and $st.phase -ne '준비' -and $st.phase -notlike '*수정' -and $kind -ne 'warn') {
          $decide = 'unreviewed'; $kind = 'decide'
          $text = "세트 v$setV 은 아직 검토 전입니다. [검토 시작]을 누르거나 [이대로 확정]할 수 있습니다." + $(if ($st.phase -eq '종료' -and $st.cur -like '오류*') { " (직전 오류: $($st.cur))" } else { '' })
        }
      }
    }
  }

  return @{
    job = (Split-Path $dir -Leaf); running = $running; stopRequested = $stopReq; resume = $resume
    engine = (Get-EngineView $dir $running $st.phase)
    phase = $st.phase; cur = $st.cur; statusKind = $kind; statusText = $text
    elapsed = $(if ($running -and $st.since) { Format-Elapsed $st.since } else { '' })
    chatDue = @($chatMarks.due); chatClosing = @($chatMarks.closing)
    svs = $svs; pvs = $pvs; ivs = $ivs; sv = $sv; pv = $pv; iv = $iv; sApproved = $sOk; sLegacy = $sLegacy; pApproved = $pOk; final = $final; frOk = $frOk; frFlag = $frFlag; frs = $frs; fr = $fr; userEdits = $ue
    hvs = $hvs; hv = $hv; hw = $hw; hr = $hr; hsOk = $hsOk; hsPending = $hsPend; hasHs = ((Test-Path -LiteralPath (Join-Path $dir '최종_해설.md')) -or $hvs.Count -gt 0)
    editStage = (Get-EditStage $dir); editPaused = (Test-Path -LiteralPath (Join-Path $dir 'EDIT_PAUSED'))
    reviewMode = $rm; decide = $decide; rm = $rmInfo
    view = "$view"; sd = $sd; sr = $sr; sa = $sa; pw = $pw; pr = $pr; iw = $iw; ir = $ir; solve = $solve; px = $px; ipx = $ipx; prSrc = $prSrc; irSrc = $irSrc; irPass = $irPass
    canExport = ($final -or (Test-Path -LiteralPath (Join-Path $dir '지문과문항.md'))); exp = (Get-ExportState $dir)
    log = "$(Read-Shared (Join-Path $dir '진행기록.log'))"
  }
}

# ── 작업 시작·멈춤 ─────────────────────────────────────────
# 파일 첨부(① 소재): 첨부자료.md(글) + 첨부.json(파일 이름·연계율)
function Get-LinkRatio($v) { $n = 50; [void][int]::TryParse("$v", [ref]$n); return [Math]::Max(10, [Math]::Min(80, $n)) }
function Get-Attach([string]$dir) {
  $f = Join-Path $dir '첨부자료.md'; if (-not (Test-Path -LiteralPath $f)) { return $null }
  $j = $null; try { $j = "$(Read-Shared (Join-Path $dir '첨부.json'))" | ConvertFrom-Json } catch { }
  return @{ name = "$($j.name)"; ratio = (Get-LinkRatio $j.ratio) }
}
function Save-Attach([string]$dir, $a) {
  $t = Get-Norm "$($a.text)"; if (-not $t) { return }
  Write-Utf8 (Join-Path $dir '첨부자료.md') $t
  Write-Utf8 (Join-Path $dir '첨부.json') (@{ name = "$($a.name)"; ratio = (Get-LinkRatio $a.ratio) } | ConvertTo-Json -Compress)
}
# 이어서 할 때 연계율이 바뀌었으면 반영한다(구조가 정해지기 전까지만)
function Set-AttachRatio([string]$dir, $b) {
  $at = Get-Attach $dir; if (-not $at -or -not $b.attach -or (Test-Path -LiteralPath (Join-Path $dir '최종구조.md'))) { return }
  $n = Get-LinkRatio $b.attach.ratio; if ($n -eq $at.ratio) { return }
  Write-Utf8 (Join-Path $dir '첨부.json') (@{ name = $at.name; ratio = $n } | ConvertTo-Json -Compress)
  Add-Log $dir "연계율을 $($at.ratio)% → $n%로 바꿈"
}
function Test-HasTopic([string]$dir) { return [bool]"$(Read-Shared (Join-Path $dir '소재.md'))".Trim() -or (Test-Path -LiteralPath (Join-Path $dir '첨부자료.md')) }
# 첨부 파일을 임시로 받아 글만 뽑고 지운다. use: topic(글 전체) / sample(지문·문항 세트)
function Read-Attachment($req, $q) {
  $file = "$($q['file'])"; $ext = [IO.Path]::GetExtension($file).ToLower()
  if ($ext -notin @('.pdf', '.hwp', '.hwpx', '.txt', '.md')) { throw '첨부할 수 없는 파일입니다.' }
  if ($req.ContentLength64 -le 0) { throw '파일이 비어 있습니다.' }
  if ($req.ContentLength64 -gt 60MB) { throw '파일이 너무 큽니다(60MB 이하).' }
  $tmp = Join-Path ([IO.Path]::GetTempPath()) ('dokseo_첨부_' + [Guid]::NewGuid().ToString('N')); New-Item -ItemType Directory -Force $tmp | Out-Null
  try {
    $n = ([IO.Path]::GetFileNameWithoutExtension($file) -replace '[\\/:*?"<>|\x00-\x1f]', ' ').Trim(' ', '.'); if (-not $n) { $n = '첨부' }; if ($n.Length -gt 60) { $n = $n.Substring(0, 60).Trim() }
    $src = Join-Path $tmp "$n$ext"
    $fs = [IO.File]::Create($src); try { $req.InputStream.CopyTo($fs) } finally { $fs.Close() }
    $r = Invoke-Py (@((Join-Path $root '첨부읽기.py')) + $(if ("$($q['use'])" -eq 'sample') { @('--sample') } else { @() }) + @($src)) 100
  } finally { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
  if ($r.Code -ne 0) { $e = ("$($r.Err)".Trim() -split "`r?`n")[-1]; throw $(if ($e) { $e } else { '파일을 읽지 못했습니다.' }) }
  return "$($r.Out)".Trim()
}
# 영역(인문·사회·과학). 값이 없으면(옛 화면·고르지 않음) 그대로 둔다. 바뀌었으면 $true
function Save-Area([string]$dir, $b) {
  $a = "$($b.area)".Trim(); $old = Get-AreaOf $dir
  if (-not $areaNames.Contains($a) -or $a -eq $old) { return $false }
  Write-Utf8 (Join-Path $dir '영역.txt') $a
  if ($old -or (Test-Path -LiteralPath (Join-Path $dir '진행기록.log'))) { Add-Log $dir "영역 고름: $(if ($old) { "$($areaNames[$old]) → " })$($areaNames[$a]) — 다음 단계부터 이 영역의 지침을 씀" }
  return $true
}
function Save-Inputs([string]$dir, $b) {
  if ($b.attach) { Save-Attach $dir $b.attach }
  Write-Utf8 (Join-Path $dir '소재.md') ("$($b.topic)" -replace "`r`n", "`n")
  Write-Utf8 (Join-Path $dir '샘플.md') ("$($b.sample)" -replace "`r`n", "`n")
  $ti = 0; [void][int]::TryParse("$($b.type)", [ref]$ti); if ($ti -lt 0 -or $ti -gt 2) { $ti = 0 }
  Write-Utf8 (Join-Path $dir '유형.txt') $typeNames[$ti]
  Save-Requirement $dir $b
}
# 지문 승인 풀기: 문항 단계 파일과 승인 표시를 '되돌림_시각' 폴더로 옮긴다(지우지 않음).
# loop는 승인된 지문이 없으니 2단계로 돌아가, 바뀐 요구 사항으로 최근 지문을 다시 검토한다.
function Reopen-Passage([string]$dir) {
  $arc = Join-Path $dir ('되돌림_' + (Get-Date -Format 'MMdd-HHmmss'))
  New-Item -ItemType Directory -Force $arc | Out-Null
  $names = @('최종지문.md', '최종지문_원본.md', '최종_지문과문항.md', '지문과문항.md')
  Get-ChildItem -LiteralPath $dir -File | Where-Object { $_.Name -like '문항v*.md' -or $names -contains $_.Name } |
    ForEach-Object { Move-Item -LiteralPath $_.FullName -Destination $arc }
  Add-Log $dir "지문 승인을 풀고 지문 단계로 돌아감 — 문항 단계 파일은 $(Split-Path $arc -Leaf) 폴더에 보관"
}
# ── 단계 다시 하기 ([↺ 단계 다시 하기]) ───────────────────────
# 지금 어느 단계에 있든(구조·지문·문항·최종 검토·해설·완료) 사용자가 고른 단계부터 다시 만들거나 다시 검토받는다.
# 옮기는 파일은 지우지 않고 '되돌림_시각' 폴더에 보관하고, 고른 것은 그 폴더의 되돌림_사유.txt 첫 줄에 적는다(loop가 이전 문항을 넘길지 정함).
$rwPauseName = '검토후멈춤.txt'
. (Join-Path $PSScriptRoot 'rewind.ps1')
# 같은 판을 다시 검토받을 때: 그 판의 검토 결과를 이전검토 폴더로 옮긴다
function Move-ToPrevReview([string]$dir, [string[]]$names) {
  $bk = Join-Path $dir '이전검토'; $c = 0
  foreach ($nm in $names) {
    $f = Join-Path $dir $nm
    if (Test-Path -LiteralPath $f) { New-Item -ItemType Directory -Force $bk | Out-Null; Move-Item -LiteralPath $f -Destination (Join-Path $bk ((Get-Date -Format 'MMdd-HHmmss_') + $nm)) -Force; $c++ }
  }
  return $c
}
# loop의 Apply-Markers와 같게: 문항 판이 제안한 표지를 승인된 지문에 붙인 모양
function Get-MarkedPassage([string]$passage, [string]$itemRaw) {
  if ($itemRaw -match '^\s*## \[사용자 직접 수정') { return $passage }
  $p = $passage
  foreach ($m in [regex]::Matches((Get-Section $itemRaw '1'), $rwMarkRx)) {
    $mk = $m.Groups[1].Value; $phrase = $m.Groups[2].Value; $target = $m.Groups[3].Value
    if ($p.Contains($(if ($mk -eq '▣') { "▣<$target>" } else { "$mk<" }))) { continue }
    $i = $p.IndexOf($phrase); if ($i -lt 0 -or $p.IndexOf($phrase, $i + 1) -ge 0) { continue }
    $j = $phrase.IndexOf($target); if ($j -lt 0) { continue }
    $p = $p.Substring(0, $i) + $phrase.Substring(0, $j) + "$mk<$target>" + $phrase.Substring($j + $target.Length) + $p.Substring($i + $phrase.Length)
  }
  return (Add-PassageBoxes $p (Get-Section $itemRaw '2')).Text
}
# 지금 지문·문항(화면의 '지문·문항'과 같은 것): 최종본 > 검토 모드 세트 > 문항 단계(승인 지문 + 최근 문항) > 지문 단계(최근 지문)
function Get-CurrentSet([string]$dir) {
  $o = @{ passage = ''; items = ''; answers = ''; stage = ''; src = '' }
  $ff = Join-Path $dir '최종_지문과문항.md'
  if (Test-Path -LiteralPath $ff) {
    $vp = Get-ViewParts "$(Read-Shared $ff)"
    $o.passage = $vp.passage; $o.items = $vp.items; $o.answers = $vp.answers; $o.stage = 'final'; $o.src = '최종본'; return $o
  }
  if (Test-ReviewMode $dir) {
    $ks = Get-SetVersions $dir
    if ($ks.Count) { $vp = Get-ViewParts "$(Read-Shared (Get-SetPath $dir $ks[-1] ''))"; $o.passage = $vp.passage; $o.items = $vp.items; $o.answers = $vp.answers; $o.stage = 'set'; $o.src = "세트 v$($ks[-1])" }
    return $o
  }
  $af = Join-Path $dir '최종지문_원본.md'
  if (Test-Path -LiteralPath $af) {
    $base = Get-Section "$(Read-Shared $af)" '2'
    $o.stage = 'items'; $o.passage = $base; $o.src = '승인된 지문'
    $li = Get-LatestFile $dir '문항v*-제작.md'
    if ($li) {
      $raw = "$(Read-Shared $li.FullName)"
      $o.items = ((Get-Section $raw '2') -replace '(?m)^```.*$', '').Trim(); $o.answers = Get-AnswerLine $raw
      $o.passage = Get-MarkedPassage $base $raw; $o.src = "승인된 지문 · 문항 $(($li.BaseName -split '-')[0])"
    }
    return $o
  }
  $lv = Get-LatestFile $dir 'v*-집필.md'
  if ($lv) { $o.passage = Get-Section "$(Read-Shared $lv.FullName)" '2'; $o.stage = 'passage'; $o.src = "지문 $(($lv.BaseName -split '-')[0])" }
  elseif ((Get-LatestFile $dir '구조v*-설계.md') -or (Test-Path -LiteralPath (Join-Path $dir '최종구조.md'))) { $o.stage = 'struct'; $o.src = '구조' }
  return $o
}
function Get-RewindInfo([string]$dir) {
  $cur = Get-CurrentSet $dir
  $rm = Test-ReviewMode $dir
  $final = $cur.stage -eq 'final'
  $hasTopic = Test-HasTopic $dir
  $sOk = Test-Path -LiteralPath (Join-Path $dir '최종구조.md')
  $pOk = Test-Path -LiteralPath (Join-Path $dir '최종지문_원본.md')
  $hasP = [bool]$cur.passage.Trim(); $hasI = [bool]$cur.items.Trim()
  $frDone = $final -and -not (Test-FinalStale $dir)
  $hsDone = $frDone -and (Test-Path -LiteralPath (Join-Path $dir '최종_해설.md')) -and -not (Test-HsStale $dir)
  $now = switch ($cur.stage) {
    'final' { if ($hsDone) { '모든 단계 완료' } elseif ($frDone) { '해설 단계' } else { '최종 검토 전' } }
    'set' { '검토 모드' }
    'items' { '문항 단계' }
    'passage' { '지문 단계' }
    'struct' { '구조 단계' }
    default { '시작 전' }
  }
  $o = New-Object Collections.ArrayList
  $add = { param($key, $title, $desc, $ok, $why, $pause) [void]$o.Add([ordered]@{ key = $key; title = $title; desc = $desc; ok = [bool]$ok; why = $(if ($ok) { '' } else { $why }); pause = [bool]$pause }) }
  if ($rm) {
    & $add 'set-review' '지금 지문·문항 다시 검토' "지금 세트($(Or-Dash $cur.src))를 지문 검토 ‖ 문항 검토(블라인드 풀이 포함)로 다시 검토하고, 결과를 보고 고를 수 있게 멈춥니다.$(if ($final) { ' 확정했던 최종본은 새 세트로 옮깁니다.' })" $hasP '검토할 세트가 없습니다' $false
  } else {
    & $add 'structure' '구조부터 새로' '구조 설계부터 다시 합니다. 지금 구조·지문·문항·해설과 직접 고친 기록은 보관 폴더로 옮기고, 소재·샘플·필수 요구 사항으로 처음부터 새로 만듭니다.' $hasTopic '소재가 없어 구조부터 만들 수 없습니다' $true
    & $add 'passage-new' '지문 새로 쓰기' '확정 구조는 그대로 두고 지문을 처음부터 새로 씁니다. 지문이 승인되면 문항도 새로 만듭니다. 지금 지문·문항·해설은 보관 폴더로 옮깁니다.' ($hasTopic -and $sOk) $(if (-not $sOk) { '확정된 구조가 없습니다' } else { '소재가 없습니다' }) $true
    $pd = $(if ($cur.stage -eq 'passage') { "지금 지문($($cur.src))을 지문 검토자·문장 검토가 다시 검토하고, 고칠 곳이 있으면 고쳐 승인까지 이어 갑니다." }
      else { "지금 지문($(Or-Dash $cur.src) — 직접 고친 내용·최종 검토 교정 포함)을 지문 검토자가 다시 검토해 고칩니다. 지문이 승인되면 $(if ($hasI) { '지금 문항을 그 지문에 맞춰 블라인드 풀이·문항 검토부터 다시 받고, 최종 검토·해설까지 이어 갑니다.' } else { '문항을 만듭니다.' })" })
    & $add 'passage-review' '지금 지문부터 다시 검토' $pd $hasP '아직 지문이 없습니다' $true
    if ($pOk -and $hasI) {
      & $add 'passage-review-newitems' '지금 지문 검토 뒤 문항 새로' '지금 지문을 다시 검토·승인받은 뒤, 문항은 처음부터 새로 만듭니다. 지금 문항은 되풀이하지 말 예로만 문항 제작자에게 넘깁니다.' $true '' $true
    }
    & $add 'items-new' '문항 새로 만들기' '지금 지문은 승인된 그대로 두고, 문항을 처음부터 새로 만들어 블라인드 풀이·문항 검토를 받습니다. 문항 단계에서 붙은 표지(ⓐ 등)는 떼고 새 문항이 다시 붙이며, 지금 문항은 되풀이하지 말 예로만 넘깁니다.' $pOk '지문이 아직 승인되지 않았습니다' $true
    & $add 'items-review' '지금 문항 다시 검토' "지문은 그대로 두고 지금 문항($(Or-Dash $cur.src))을 블라인드 풀이·문항 검토부터 다시 받습니다. 고칠 곳이 있으면 고쳐 승인 → 최종 검토 → 해설까지 이어 갑니다." ($pOk -and $hasI) $(if (-not $pOk) { '지문이 아직 승인되지 않았습니다' } else { '아직 문항이 없습니다' }) $true
  }
  & $add 'final-review' '최종 검토만 다시' '지금 최종본에 최종 검토만 다시 합니다(구조·지문·문항 기준 + 오타·비문, 형식 교정은 바로 반영). 결격 사유가 나오면 $(if ($rm) { '멈추고 알려 줍니다' } else { '지문·문항 제작자에게 돌려보내 고칩니다' }). 최종본이 바뀌면 해설도 바뀐 곳을 고칩니다.' $final '아직 최종본이 없습니다(문항이 승인된 뒤)' $false
  & $add 'commentary' '해설 새로 쓰기' "지금 최종본으로 해설을 처음부터 다시 쓰고 해설 검토를 받습니다. 지금 해설은 보관 폴더로 옮깁니다.$(if (Get-FinalFlag $dir) { ' 남아 있는 최종 검토 지적은 고치지 않고 그대로 둡니다.' })$(if ($final -and -not $frDone) { ' (최종 검토가 남아 있으면 최종 검토부터)' })" $final '아직 최종본이 없습니다(문항이 승인된 뒤)' $false
  return @{ stage = $cur.stage; now = $now; src = $cur.src; options = @($o) }
}
function Invoke-Rewind([string]$dir, [string]$key, [bool]$pause) {
  $info = Get-RewindInfo $dir
  $opt = @($info.options | Where-Object { $_.key -eq $key })
  if (-not $opt.Count) { throw '알 수 없는 선택입니다.' }
  $opt = $opt[0]; if (-not $opt.ok) { throw $opt.why }
  $cur = Get-CurrentSet $dir
  foreach ($x in $rwPauseName, 'EDIT_PAUSED', 'AI수정요청.txt', '최종지적.txt') { $f = Join-Path $dir $x; if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force } }
  $view = Join-Path $dir '지문과문항.md'
  $arc = ''; $msg = ''
  switch ($key) {
    'structure' {
      $arc = New-RewindArchive $dir $key $opt.title
      [void](Move-RewindFiles $dir $arc @('struct', 'passage', 'items', 'final', 'hs', 'edits') @('지문과문항.md') @())
      $msg = '구조 설계부터 다시 합니다.'
    }
    'passage-new' {
      $arc = New-RewindArchive $dir $key $opt.title
      [void](Move-RewindFiles $dir $arc @('passage', 'items', 'final', 'hs', 'edits') @('지문과문항.md') @())
      $msg = '확정 구조로 지문을 처음부터 새로 씁니다. 지문이 승인되면 문항도 새로 만듭니다.'
    }
    { $_ -eq 'passage-review' -or $_ -eq 'passage-review-newitems' } {
      if ($cur.stage -eq 'passage') {
        $lv = Get-LatestFile $dir 'v*-집필.md'; $nn = $lv.Name -replace '-집필\.md$', ''
        $c = Move-ToPrevReview $dir @("$nn-검토.md", "$nn-문장검토.md")
        $msg = "지문 $nn 을 다시 검토합니다$(if ($c) { ' (이전 검토는 이전검토 폴더에 보관)' })."
      } else {
        $sp = Split-ItemMarkers $cur.passage (Get-PassageMarkerChars $dir)
        $carry = ($key -eq 'passage-review') -and [bool]$cur.items.Trim()
        $arc = New-RewindArchive $dir $(if ($carry) { $key } else { 'items-new' }) $opt.title
        $tn = New-RewindPassage $dir $sp.Text "사용자가 $($cur.src)의 지문을 다시 검토받기로 함$(if ($sp.Count) { " — 문항 단계에서 붙은 표지 $($sp.Count)개는 떼었다가 지문이 승인되면 문항에 다시 붙임" })"
        $iv = 0
        if ($carry) { $iv = New-RewindItems $dir $cur.items $cur.answers $sp.Lines "사용자가 $($cur.src)의 문항을 다시 검토받기로 함 — 지문 v$tn 이 다시 승인되면 블라인드 풀이·문항 검토부터 다시 함. 문항 본문과 정답 분포는 지금 문항, 표지 제안 줄은 지금 지문 기준이고, 그 밖의 설계표·근거표는 바꾸기 전 판의 것" }
        [void](Move-RewindFiles $dir $arc $(if ($carry) { @() } else { @('items', 'final', 'hs') }) @('최종지문.md', '최종지문_원본.md', '최종_지문과문항.md') @('지문과문항.md'))
        Write-Utf8 $view (Join-ViewParts "□ 되돌림 — 지문 v$tn 다시 검토 전$(if ($carry) { " · 문항 v$iv 는 지문 승인 뒤 다시 검토" })" $(if ($carry) { $cur.passage } else { $sp.Text }) $(if ($carry) { $cur.items } else { '' }) $(if ($carry) { $cur.answers } else { '' }))
        $msg = "지금 지문을 지문 v$tn 으로 두고 지문 검토부터 다시 합니다. $(if ($carry) { "지문이 승인되면 지금 문항(문항 v$iv)을 블라인드 풀이·문항 검토부터 다시 받습니다." } else { '지문이 승인되면 문항을 새로 만듭니다.' })"
      }
    }
    'items-new' {
      $sp = Split-ItemMarkers $cur.passage (Get-PassageMarkerChars $dir)
      $arc = New-RewindArchive $dir $key $opt.title
      [void](Move-RewindFiles $dir $arc @('items', 'final', 'hs') @() @('최종지문.md', '최종지문_원본.md', '지문과문항.md'))
      Set-RewindApproved $dir $sp.Text '되돌림: 문항 새로 만들기 (지금 지문 기준)'
      Write-Utf8 $view (Join-ViewParts '□ 되돌림 — 승인 지문 · 문항 새로 만들기 전' $sp.Text '' '')
      $msg = "지문은 그대로 두고 문항을 처음부터 새로 만듭니다$(if ($sp.Count) { " (문항 단계 표지 $($sp.Count)개를 뗌)" })."
    }
    'items-review' {
      if ($cur.stage -eq 'items') {
        $li = Get-LatestFile $dir '문항v*-제작.md'; $nn = $li.Name -replace '-제작\.md$', ''
        $c = Move-ToPrevReview $dir @("$nn-풀이.md", "$nn-검토.md", "$nn-문장검토.md", "$nn-표현겹침.md")
        $msg = "$nn 을 블라인드 풀이·문항 검토부터 다시 받습니다$(if ($c) { ' (이전 결과는 이전검토 폴더에 보관)' })."
      } else {
        $sp = Split-ItemMarkers $cur.passage (Get-PassageMarkerChars $dir)
        $arc = New-RewindArchive $dir $key $opt.title
        [void](Move-RewindFiles $dir $arc @() @('최종_지문과문항.md') @('최종지문.md', '최종지문_원본.md', '지문과문항.md'))
        Set-RewindApproved $dir $sp.Text '되돌림: 지금 문항 다시 검토 (최종본의 지문 기준)'
        $iv = New-RewindItems $dir $cur.items $cur.answers $sp.Lines "사용자가 최종본의 문항을 다시 검토받기로 함 — 블라인드 풀이·문항 검토부터 다시 함. 문항 본문과 정답 분포는 지금 문항, 표지 제안 줄은 지금 지문 기준이고, 그 밖의 설계표·근거표는 바꾸기 전 판의 것"
        Write-Utf8 $view (Join-ViewParts "□ 되돌림 — 승인 지문 · 문항 v$iv 다시 검토 전" $cur.passage $cur.items $cur.answers)
        $msg = "최종본의 문항을 문항 v$iv 로 두고 블라인드 풀이·문항 검토부터 다시 받습니다."
      }
    }
    'final-review' {
      $rf = Join-Path $dir '최종검토_기준.txt'; if (Test-Path -LiteralPath $rf) { Remove-Item -LiteralPath $rf -Force }
      $msg = '최종 검토를 다시 합니다.'
    }
    'commentary' {
      $arc = New-RewindArchive $dir $key $opt.title
      [void](Move-RewindFiles $dir $arc @('hs') @() @())
      $msg = '해설을 처음부터 다시 씁니다.'
    }
    'set-review' {
      if ($cur.stage -eq 'final') {
        $ks = Get-SetVersions $dir; $k = $(if ($ks.Count) { $ks[-1] + 1 } else { 1 })
        $arc = New-RewindArchive $dir $key $opt.title
        [void](Move-RewindFiles $dir $arc @() @('최종_지문과문항.md') @('지문과문항.md'))
        $t = Join-ViewParts "□ 세트 v$k — 확정했던 최종본을 다시 검토 (되돌림)" $cur.passage $cur.items $cur.answers
        Write-Utf8 (Get-SetPath $dir $k '') $t; Write-Utf8 $view $t
      } else {
        $k = (Get-SetVersions $dir)[-1]
        if (Test-SetReviewed $dir $k) { Move-SetReviews $dir $k }
      }
      $msg = "세트 v$k 을 지문 검토 ‖ 문항 검토로 다시 검토하고 멈춥니다."
    }
  }
  $p = $pause -and $opt.pause
  if ($p) { Write-Utf8 (Join-Path $dir $rwPauseName) (Get-Date -Format o) }
  Add-Log $dir "↺ 단계 다시 하기 — $($opt.title): $msg$(if ($arc) { " (옮긴 파일은 $(Split-Path $arc -Leaf) 폴더에 보관)" })$(if ($p) { ' · 검토 결과가 나오면 고치기 전에 멈춤' })"
  return @{ msg = $msg + $(if ($p) { ' 검토 결과가 나오면 고치기 전에 멈춥니다.' } else { '' }); archive = $(if ($arc) { Split-Path $arc -Leaf } else { '' }) }
}
# ── 담당자와 채팅 (화면: 작업방 제목의 캐릭터를 누르면 뜨는 작은 창) ──
#   대화는 작업 폴더의 '대화' 폴더에 담당자별로 남는다: <역할>.json(말·반영할 사항), 지시_<역할>.md(반영한 지시 — loop가 그 담당자와 검토자에게 늘 넘김).
#   답은 문장 검토처럼 loop.ps1을 따로 한 번 불러 받는다(-ChatIn). 돌고 있는 작업은 멈추지 않는다.
#   대화를 끝내면 Invoke-ChatApply가 목록을 지시로 저장하고, 알맞은 단계부터 바로 고치거나 다시 검토하게 한다.
$chatRoles = [ordered]@{
  sd    = @{ name = '구조 설계자'; file = '구조설계자.md'; job = '소재 자료를 찾아 지문의 구조(문단 흐름)를 설계한다. 지문 문장은 쓰지 않는다.'; web = $true }
  sr    = @{ name = '구조 검토자'; file = '집필자_구조검토.md'; job = '지문 제작자로서 샘플의 구조를 분석하고, 구조 설계안을 수용할지 거부할지 판정한다.'; web = $true }
  pw    = @{ name = '지문 제작자'; file = '집필자.md'; job = '확정된 구조로 지문을 쓰고, 검토 의견대로 고친다.'; web = $false }
  pr    = @{ name = '지문 검토자'; file = '검토자.md'; job = '지문을 검토해 승인하거나 고칠 점을 지시한다. 지문을 직접 고치지는 않고, 당신의 지적대로 지문 제작자가 고친다.'; web = $false }
  iw    = @{ name = '문항 제작자'; file = '문항제작자.md'; job = '승인된 지문으로 문항(발문·선지·<보기>)을 만들고, 검토 의견대로 고친다.'; web = $false }
  solve = @{ name = '블라인드 풀이자'; file = '문항풀이자.md'; job = '출제자의 정답과 해설을 보지 않고 문항을 풀어 정답·근거·의심스러운 점을 낸다. 출제자의 정답은 당신에게 보이지 않는다.'; web = $false }
  ir    = @{ name = '문항 검토자'; file = '문항검토자.md'; job = '문항을 검토해 승인하거나 고칠 점을 지시한다. 문항을 직접 고치지는 않고, 당신의 지적대로 문항 제작자가 고친다.'; web = $false }
  px    = @{ name = '문장 검토자'; file = '문장검토자.md'; job = '지문과 문항의 오타·맞춤법·비문·어색한 표현·중의적 표현을 문장 단위로 찾는다.'; web = $false }
  fr    = @{ name = '최종 검토자'; file = '최종검토자.md'; job = '최종본을 구조·지문·문항·형식 기준으로 총점검한다. 오타 같은 형식은 직접 바로잡고, 내용상 결격은 직접 고치지 않고 지문 제작자·문항 제작자에게 돌려보내 고치게 한다.'; web = $false }
  hw    = @{ name = '해설 작성자'; file = '해설작성자.md'; job = '최종본으로 해설지 원고(지문 해설·문단별 핵심·정답/오답 해설)를 쓰고, 검토 의견대로 고친다.'; web = $false }
  hr    = @{ name = '해설 검토자'; file = '해설검토자.md'; job = '해설 원고의 인용·추론·판정을 지문과 대조해 승인하거나 고칠 점을 지시한다.'; web = $false }
}
function Get-ChatPath([string]$dir, [string]$name) { Join-Path (Join-Path $dir '대화') $name }
function Read-Chat([string]$dir, [string]$role) {
  $c = @{ msgs = @(); pending = ''; busy = $false; id = ''; pid = 0; at = ''; engine = $null }
  $raw = Read-Shared (Get-ChatPath $dir "$role.json")
  if ($raw) {
    try {
      $j = $raw | ConvertFrom-Json
      $c.msgs = @($j.msgs | Where-Object { $_ } | ForEach-Object { @{ w = "$($_.w)"; t = "$($_.t)"; at = "$($_.at)" } })
      $c.pending = "$($j.pending)"; $c.busy = [bool]$j.busy; $c.id = "$($j.id)"; $c.pid = [int]$j.pid; $c.at = "$($j.at)"; $c.engine = $j.engine
    } catch { }
  }
  return $c
}
# 반영 안 한 목록이 있으면 표시 파일을 둔다(화면이 캐릭터에 점을 찍는 데 씀)
function Save-Chat([string]$dir, [string]$role, $c) {
  $d = Join-Path $dir '대화'; if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Force $d | Out-Null }
  $c.msgs = @($c.msgs | Select-Object -Last 200)
  Write-Utf8 (Get-ChatPath $dir "$role.json") (ConvertTo-Json $c -Depth 6 -Compress)
  $f = Get-ChatPath $dir "미반영_$role.txt"
  if ($c.pending.Trim()) { Write-Utf8 $f $c.pending } elseif (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force }
}
function Add-ChatMsg($c, [string]$who, [string]$text) { $c.msgs = @($c.msgs) + @(@{ w = $who; t = $text; at = (Get-Date -Format 'MM-dd HH:mm') }) }
function Remove-ChatMark([string]$dir, [string]$name) { $f = Get-ChatPath $dir $name; if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force } }
function Get-VerNo([string]$dir, [string]$filter) { $f = Get-LatestFile $dir $filter; if ($f) { return [int]([regex]::Match($f.Name, '\d+').Value) }; return 0 }
# 대화만으로 고치라고 남긴 표시가 있는가(고치는 중에 멈췄으면 [이어서 하기]로 이어 간다)
function Test-ChatFixDue([string]$dir) { foreach ($r in 'pw', 'iw') { if (Test-Path -LiteralPath (Get-ChatPath $dir "적용_$r.txt")) { return $true } }; return $false }

# 대화를 끝내면 일어날 일. act: store(지시만 저장 — 그 담당자 차례에 반영) · run(지금 단계를 지시와 함께 다시 시작) · go($do를 하고 이어서 실행)
#   $live면 지금 도는 단계를 보고, 어차피 곧 그 담당자 차례면 멈추지 않고 store로 둔다.
function Get-ChatPlan([string]$dir, [string]$role, [bool]$live) {
  $cur = Get-CurrentSet $dir; $st = $cur.stage; $rm = Test-ReviewMode $dir
  $run = $live -and ((Get-RunPid $dir) -ne 0)
  $ph = $(if ($run) { "$((Get-State $dir).phase)" } else { '' })
  $sn = Get-VerNo $dir '구조v*-설계.md'; $pn = Get-VerNo $dir 'v*-집필.md'; $qn = Get-VerNo $dir '문항v*-제작.md'; $hn = Get-VerNo $dir '해설v*-작성.md'
  $hasI = [bool]$cur.items.Trim(); $late = @('items', 'final') -contains $st
  $p = { param($act, $text, $do) @{ act = $act; text = $text; do = @($do | Where-Object { $_ }) } }
  $tail = $(if ($st -eq 'final') { ' 지문이 승인되면 지금 문항을 그 지문에 맞춰 다시 검토하고 최종 검토·해설까지 이어 갑니다.' } elseif ($hasI) { ' 지문이 승인되면 지금 문항도 다시 검토합니다.' } else { '' })
  if ($rm -and @('sd', 'sr') -contains $role) { return (& $p 'no' '검토 모드 작업에는 구조 단계가 없습니다.') }
  if ($rm -and @('pw', 'iw', 'pr', 'ir', 'solve', 'px') -contains $role -and -not ($st -eq 'final' -and $role -eq 'px')) {
    $ks = Get-SetVersions $dir; $k = $(if ($ks.Count) { $ks[-1] } else { 1 })
    $back = $(if ($st -eq 'final') { 'rewind:set-review' } else { '' })
    if (@('iw', 'ir', 'solve') -contains $role -and -not $hasI) { return (& $p 'no' '이 세트에는 문항이 없습니다.') }
    if ($role -eq 'pw') { return (& $p 'go' "세트(v$k)의 지문을 바로 고쳐 다음 세트를 만들고, 다시 검토한 뒤 멈춥니다." @($back, 'flag')) }
    if ($role -eq 'iw') { return (& $p 'go' "세트(v$k)의 문항을 바로 고쳐 다음 세트를 만들고, 다시 검토한 뒤 멈춥니다." @($back, 'flag')) }
    if ($ph -like 'AI*수정') { return (& $p 'store' '지금 고치고 있는 세트를 검토할 때 바로 적용합니다.') }
    return (& $p 'go' "세트(v$k)를 이 기준으로 바로 다시 검토합니다." @('rewind:set-review'))
  }
  switch ($role) {
    'sd' {
      if ($st -eq 'passage' -or $late) {
        if (-not (Test-HasTopic $dir)) { return (& $p 'no' '소재가 없는 작업이라 구조를 다시 만들 수 없습니다.') }
        return (& $p 'go' "구조부터 다시 고칩니다. 지금 지문$(if ($hasI) { '·문항' })$(if ($hn) { '·해설' })은 보관 폴더로 옮기고, 고친 구조로 새로 씁니다." @('heavy', 'flag'))
      }
      if (-not $sn) { return (& $p 'run' '구조 설계를 이 지시와 함께 바로 (다시) 시작합니다.') }
      return (& $p 'go' "구조(v$sn)를 바로 고쳐 다음 판(v$($sn + 1))을 만들고 다시 검토받습니다." @('unstruct', 'flag'))
    }
    'sr' {
      if ($st -eq 'passage' -or $late) {
        if (-not $sn) { return (& $p 'no' '이 작업에는 다시 검토할 구조 설계안이 없습니다.') }
        return (& $p 'go' "구조(v$sn)부터 다시 검토합니다. 지금 지문$(if ($hasI) { '·문항' })$(if ($hn) { '·해설' })은 보관 폴더로 옮기고, 구조가 수용되면 새로 씁니다." @('heavy', 'review:struct'))
      }
      if (-not $sn -or @('구조설계', '구조설계분석', '샘플분석') -contains $ph) { return (& $p 'store' '곧 나올 구조 설계안을 검토할 때 바로 적용합니다.') }
      return (& $p 'go' "구조(v$sn)를 이 기준으로 바로 다시 검토합니다." @('unstruct', 'review:struct'))
    }
    'pw' {
      if (-not $pn) { if ($ph -eq '집필') { return (& $p 'run' '지금 쓰던 지문을 이 지시와 함께 바로 다시 씁니다.') }; return (& $p 'store' '지문을 쓸 때 그대로 반영합니다. (아직 지문 단계 전)') }
      if ($late) { return (& $p 'go' "지금 지문을 바로 고치고 지문 검토부터 다시 받습니다.$tail" @('rewind:passage-review', 'flag')) }
      return (& $p 'go' "지문(v$pn)을 바로 고쳐 다음 판(v$($pn + 1))을 만들고 다시 검토받습니다.$tail" @('flag'))
    }
    'pr' {
      if (-not $pn -or $ph -eq '집필') { return (& $p 'store' $(if ($pn) { '지금 고치고 있는 지문을 검토할 때 바로 적용합니다.' } else { '지문이 나오면 이 기준으로 검토합니다.' })) }
      return (& $p 'go' "지금 지문을 이 기준으로 바로 다시 검토하고, 고칠 곳이 있으면 지문 제작자가 고칩니다.$tail" @('rewind:passage-review'))
    }
    'iw' {
      if (-not $late) { if ($qn) { return (& $p 'store' "지문이 승인되는 대로 문항(v$qn)에 반영해 고칩니다." @('flag')) }; return (& $p 'store' '문항을 만들 때 그대로 반영합니다. (아직 문항 단계 전)') }
      if ($st -eq 'final') { return (& $p 'go' '최종본의 문항을 바로 고치고, 블라인드 풀이·문항 검토부터 다시 받은 뒤 최종 검토·해설까지 이어 갑니다.' @('rewind:items-review', 'flag')) }
      if (-not $qn) { return (& $p 'run' '문항 제작을 이 지시와 함께 바로 (다시) 시작합니다.') }
      return (& $p 'go' "문항(v$qn)을 바로 고쳐 다음 판(v$($qn + 1))을 만들고, 풀이·검토를 다시 받습니다." @('flag'))
    }
    'ir' {
      if (-not $late -or -not $qn -or @('문항제작', '블라인드풀이') -contains $ph) { return (& $p 'store' $(if ($qn) { '이제 나올 문항을 검토할 때 바로 적용합니다.' } else { '문항이 나오면 이 기준으로 검토합니다.' })) }
      if ($st -eq 'final') { return (& $p 'go' '최종본의 문항을 이 기준으로 바로 다시 검토하고, 고칠 곳이 있으면 고쳐 최종 검토·해설까지 이어 갑니다.' @('rewind:items-review')) }
      return (& $p 'go' "문항(v$qn)을 이 기준으로 바로 다시 검토하고, 고칠 곳이 있으면 문항 제작자가 고칩니다." @('review:items'))
    }
    'solve' {
      if (-not $late -or -not $qn -or $ph -eq '문항제작') { return (& $p 'store' '문항이 나오면 이 지시대로 풉니다.') }
      return (& $p 'go' "지금 문항을 이 지시대로 바로 다시 풀고, 그 결과로 문항 검토를 다시 합니다.$(if ($st -eq 'final') { ' 이어서 최종 검토·해설까지 갑니다.' })" @('rewind:items-review'))
    }
    'px' {
      if ($st -eq 'final') { return (& $p 'go' '최종본을 이 기준까지 넣어 바로 다시 최종 검토하고, 오타·비문은 바로잡습니다.' @('rewind:final-review')) }
      if ($st -eq 'items') {
        if (-not $qn -or @('문항제작', '블라인드풀이') -contains $ph) { return (& $p 'store' '이제 나올 문항의 문장을 검토할 때 바로 적용합니다.') }
        return (& $p 'go' "문항(v$qn)의 문장 검토와 문항 검토를 이 기준으로 바로 다시 합니다." @('review:items'))
      }
      if (-not $pn -or $ph -eq '집필') { return (& $p 'store' '이제 나올 지문의 문장을 검토할 때 바로 적용합니다.') }
      return (& $p 'go' "지문(v$pn)의 문장 검토와 지문 검토를 이 기준으로 바로 다시 합니다." @('rewind:passage-review'))
    }
    'fr' {
      if ($st -ne 'final') { return (& $p 'store' '최종 검토 때 이 기준을 적용합니다. (아직 최종 검토 전)') }
      return (& $p 'go' ('지금 최종본을 이 기준으로 바로 다시 최종 검토합니다. 오타 같은 형식은 바로잡고, 결격 사유가 나오면 ' + $(if ($rm) { '멈추고 알려 줍니다.' } else { '지문·문항 제작자에게 돌려보내 고칩니다.' })) @('rewind:final-review'))
    }
    'hw' {
      if ($st -ne 'final') { return (& $p 'store' '해설을 쓸 때 그대로 반영합니다. (아직 해설 단계 전)') }
      if (Get-FinalFlag $dir) { return (& $p 'store' '최종 검토 지적을 고친 뒤 해설을 쓸 때 그대로 반영합니다.' $(if ($hn) { @('hsbase', 'flag') } else { @() })) }
      if (-not $hn) { if ($ph -eq '최종검토') { return (& $p 'store' '최종 검토가 끝나고 해설을 쓸 때 그대로 반영합니다.') }; return (& $p 'run' '해설 작성을 이 지시와 함께 바로 (다시) 시작합니다.') }
      if ($ph -eq '최종검토') { return (& $p 'store' "최종 검토가 끝나는 대로 해설(v$hn)에 반영해 고칩니다." @('hsbase', 'flag')) }
      return (& $p 'go' "해설(v$hn)을 바로 고쳐 다음 판(v$($hn + 1))을 만들고 다시 검토받습니다." @('hsbase', 'flag'))
    }
    'hr' {
      if (-not $hn -or $st -ne 'final' -or $ph -eq '해설작성' -or (Get-FinalFlag $dir)) { return (& $p 'store' '해설이 나오면 이 기준으로 검토합니다.') }
      if ($ph -eq '최종검토') { return (& $p 'store' "최종 검토가 끝나는 대로 해설(v$hn)을 이 기준으로 다시 검토합니다." @('hsbase', 'review:hs')) }
      return (& $p 'go' "해설(v$hn)을 이 기준으로 바로 다시 검토하고, 고칠 곳이 있으면 해설 작성자가 고칩니다." @('hsbase', 'review:hs'))
    }
  }
  return (& $p 'no' '알 수 없는 담당자입니다.')
}
function Invoke-ChatDo([string]$dir, [string]$role, [string[]]$do) {
  foreach ($x in $do) {
    if ($x -like 'rewind:*') { [void](Invoke-Rewind $dir $x.Substring(7) $false); continue }
    switch ($x) {
      'heavy' {
        $arc = New-RewindArchive $dir 'passage-new' '대화 지시로 구조부터 다시'
        [void](Move-RewindFiles $dir $arc @('passage', 'items', 'final', 'hs', 'edits') @('지문과문항.md', '최종구조.md') @())
      }
      'unstruct' { [void](Move-ToPrevReview $dir @('최종구조.md')) }
      'hsbase' { $f = Join-Path $dir '해설_기준.txt'; if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force } }
      'review:struct' { $nn = '구조v{0:D2}' -f (Get-VerNo $dir '구조v*-설계.md'); [void](Move-ToPrevReview $dir @("$nn-검토.md")) }
      'review:items' { $nn = '문항v{0:D2}' -f (Get-VerNo $dir '문항v*-제작.md'); [void](Move-ToPrevReview $dir @("$nn-검토.md", "$nn-문장검토.md", "$nn-표현겹침.md")) }
      'review:hs' { $nn = '해설v{0:D2}' -f (Get-VerNo $dir '해설v*-작성.md'); [void](Move-ToPrevReview $dir @("$nn-검토.md")) }
      'flag' { Write-Utf8 (Get-ChatPath $dir "적용_$role.txt") (Get-Date -Format o) }
    }
  }
}
# 반영할 사항을 지시로 저장하고 곧바로 적용한다. 돌려주는 값: 화면에 보일 문장
function Invoke-ChatApply([string]$dir, [string]$role, $b) {
  $c = Read-Chat $dir $role; $list = $c.pending.Trim()
  if (-not $list) { return @{ applied = $false; started = $false; msg = '' } }
  $ep = Join-Path $dir 'EDIT_PAUSED'
  if (Test-Path -LiteralPath $ep) {
    if (-not $b.notEditing) { throw '직접 수정 중입니다. 수정을 저장하거나 취소한 뒤 대화를 끝내면 바로 반영합니다.' }
    Remove-Item -LiteralPath $ep -Force
  }
  $plan = Get-ChatPlan $dir $role $true
  if ($plan.act -eq 'no') { throw $plan.text }
  $running = Get-RunPid $dir; $act = $plan.act; $msg = $plan.text; $do = $plan.do
  if ($running -and $act -eq 'store') {
    # 이 기능이 들어오기 전에 시작한 작업은 지시를 읽지 못하므로 지금 단계를 새로 띄운다
    $old = $false; try { $old = (Get-Process -Id $running).StartTime.ToUniversalTime() -lt (Get-Item -LiteralPath (Join-Path $root 'loop.ps1')).LastWriteTimeUtc } catch { }
    if ($old) { $act = 'run'; $msg += ' (이 기능이 생기기 전에 시작한 작업이라 지금 단계를 다시 시작합니다)' }
  }
  if ($act -ne 'store') {
    if ($running) { Stop-Now $dir }
    $f = Join-Path $dir $rwPauseName; if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force }
    if ($act -eq 'go') { $now = Get-ChatPlan $dir $role $false; $do = $now.do }   # 멈추는 사이 단계가 끝났을 수 있으므로 지금 파일로 다시 정한다
  }
  Invoke-ChatDo $dir $role $do
  $of = Get-ChatPath $dir "지시_$role.md"; $prev = "$(Read-Shared $of)".TrimEnd()
  Write-Utf8 $of ($(if ($prev) { $prev + "`n`n" } else { '' }) + "## $(Get-Date -Format 'yyyy-MM-dd HH:mm') 지시`n$list`n")
  if ($role -eq 'iw') {
    $m = [regex]::Match($list, '(?m)^\s*[-*•]?\s*문항\s*수\s*[:：]\s*(\d{1,2})')
    if ($m.Success -and [int]$m.Groups[1].Value -gt 0) { Write-Utf8 (Join-Path $dir '문항수_사용자.txt') $m.Groups[1].Value }
  }
  $n = @($list -split "`n" | Where-Object { $_.Trim() }).Count
  Add-Log $dir "💬 $($chatRoles[$role].name)와의 대화에서 정한 $($n)가지를 반영함 — $($msg): $(($list -replace '\s*\r?\n\s*', ' / '))"
  Add-ChatMsg $c 'done' ("$msg`n$list"); $c.pending = ''; Save-Chat $dir $role $c
  if ($act -ne 'store') { Start-Loop $dir $true $b }
  return @{ applied = $true; started = ($act -ne 'store'); msg = $msg; count = $n }
}
function Limit-Text([string]$t, [int]$max) { $t = "$t".Trim(); if ($t.Length -gt $max) { return $t.Substring(0, $max) + "`n…(뒤 줄임)" }; return $t }
# 그 담당자가 대화에서 볼 자료: 자기 최근 결과 + 다루는 글 + 받은(또는 준) 검토
function Get-ChatMaterial([string]$dir, [string]$role) {
  $cur = Get-CurrentSet $dir; $rm = Test-ReviewMode $dir
  $ks = Get-SetVersions $dir; $k = $(if ($rm -and $ks.Count) { $ks[-1] } else { 0 })
  $lf = { param($filter) $f = Get-LatestFile $dir $filter; if ($f) { "($($f.BaseName))`n$(Read-Shared $f.FullName)" } else { '' } }
  $sf = { param($suffix) if ($k) { "$(Read-Shared (Get-SetPath $dir $k $suffix))" } else { '' } }
  $o = New-Object Collections.ArrayList
  $add = { param($title, $text, $max) $text = "$text".Trim(); if ($text) { [void]$o.Add("## $title`n$(Limit-Text $text $max)") } }
  & $add '소재' (Read-Shared (Join-Path $dir '소재.md')) 3000
  if ($role -ne 'solve') { & $add '사용자의 필수 요구 사항' (Read-Shared (Join-Path $dir '필수요구사항.md')) 4000 }
  $p = $cur.passage; $i = $cur.items
  $pr = $(if ($rm) { & $sf '-지문검토' } else { & $lf 'v*-검토.md' }); $ir = $(if ($rm) { & $sf '-문항검토' } else { & $lf '문항v*-검토.md' })
  $sv = $(if ($rm) { & $sf '-풀이' } else { & $lf '문항v*-풀이.md' })
  switch ($role) {
    { $_ -eq 'sd' -or $_ -eq 'sr' } {
      $at = Get-Attach $dir; if ($at) { & $add "첨부 자료(연계율 $($at.ratio)%)의 한 문장 요약" (Read-Shared (Join-Path $dir '첨부요약.md')) 1000; & $add '자료 조사 노트' (Read-Shared (Join-Path $dir '자료조사.md')) 9000 }
      & $add '최근 구조 설계안' (& $lf '구조v*-설계.md') 20000; & $add '최근 구조 검토' (& $lf '구조v*-검토.md') 9000
      & $add '샘플 구조 분석' (Read-Shared (Join-Path $dir '샘플구조분석.md')) 9000; & $add '지금 지문' $p 8000
    }
    'pw' {
      & $add '지금 지문' $p 9000; & $add '당신의 최근 출력' $(if ($rm) { & $sf '-지문수정' } else { & $lf 'v*-집필.md' }) 14000
      & $add '최근 지문 검토' $pr 12000; & $add '확정 구조' (Read-Shared (Join-Path $dir '최종구조.md')) 12000
    }
    'pr' { & $add '지금 지문' $p 9000; & $add '당신의 최근 검토' $pr 16000; & $add '확정 구조' (Read-Shared (Join-Path $dir '최종구조.md')) 9000; & $add '최근 샘플 대조 실측' (& $lf 'v*-샘플대조.md') 4000 }
    'iw' { & $add '지금 지문' $p 9000; & $add '지금 문항' $i 12000; & $add '당신의 최근 출력' $(if ($rm) { & $sf '-문항수정' } else { & $lf '문항v*-제작.md' }) 22000; & $add '최근 블라인드 풀이' $sv 8000; & $add '최근 문항 검토' $ir 14000 }
    'solve' { & $add '지문' $p 9000; & $add '문항' $i 12000; & $add '당신의 최근 풀이' $sv 14000 }
    'ir' { & $add '지금 지문' $p 9000; & $add '지금 문항' $i 12000; & $add '정답' $cur.answers 400; & $add '당신의 최근 검토' $ir 18000; & $add '최근 블라인드 풀이' $sv 8000 }
    'px' {
      & $add '지금 지문' $p 9000; & $add '지금 문항' $i 12000
      if ($rm) { & $add '당신의 최근 검토' (& $sf '-문장검토') 9000 } else { & $add '당신의 최근 지문 문장 검토' (& $lf 'v*-문장검토.md') 7000; & $add '당신의 최근 문항 문장 검토' (& $lf '문항v*-문장검토.md') 7000 }
    }
    'fr' { & $add "지금 글 ($($cur.src))" "[지문]`n$p`n`n[문항]`n$i`n`n[정답] $($cur.answers)" 22000; & $add '당신의 최근 최종 검토' (& $lf '최종검토v*.md') 18000 }
    { $_ -eq 'hw' -or $_ -eq 'hr' } {
      & $add "지금 글 ($($cur.src))" "[지문]`n$p`n`n[문항]`n$i`n`n[정답] $($cur.answers)" 22000
      & $add '최근 해설 작성 출력' (& $lf '해설v*-작성.md') 26000; & $add '최근 해설 검토' (& $lf '해설v*-검토.md') 12000
    }
  }
  return ($o -join "`n`n")
}
function Start-Chat([string]$dir, [string]$role, [string]$text, [bool]$retry, $b) {
  $c = Update-Chat $dir $role
  if ($c.busy) { throw '아직 답을 쓰고 있습니다. 답이 오면 이어서 말해 주세요.' }
  $text = $text.Trim()
  if ($text.Length -gt 6000) { throw '한 번에 6,000자까지 보낼 수 있습니다.' }
  if (-not $retry) { if (-not $text) { throw '보낼 말이 없습니다.' }; Add-ChatMsg $c 'user' $text }
  elseif (-not @($c.msgs | Where-Object { $_.w -eq 'user' }).Count) { throw '보낼 말이 없습니다.' }
  $r = $chatRoles[$role]; $plan = Get-ChatPlan $dir $role $true
  $hist = @($c.msgs | Where-Object { $_.w -ne 'err' } | Select-Object -Last 24 | ForEach-Object {
    $w = switch ($_.w) { 'user' { '사용자' } 'agent' { $r.name } 'done' { '(여기까지의 지시를 반영함)' } default { '(알림)' } }
    "[$w]`n$(Limit-Text $_.t 3000)" }) -join "`n`n"
  $orders = "$(Read-Shared (Get-ChatPath $dir "지시_$role.md"))".Trim()
  $stTxt = $(if ((Get-RunPid $dir) -ne 0) { "진행 중 — $((Get-State $dir).phase)" } else { '멈춰 있음' })
  $in = "# [당신]`n$($r.name) — $($r.job)`n`n# [당신의 업무 지침]`n$(Read-Shared (Get-AreaRolePath (Get-AreaOf $dir) $r.file))`n`n# [지금 작업 자료]`n작업 상태: $stTxt`n`n$(Get-ChatMaterial $dir $role)"
  $in += "`n`n# [지난 대화에서 이미 반영한 지시]`n$(if ($orders) { Limit-Text $orders 6000 } else { '(없음)' })"
  $in += "`n`n# [대화를 끝내면 일어나는 일]`n$($plan.text)`n(반영할 사항이 없으면 아무것도 바꾸지 않고 대화만 끝난다.)"
  $in += "`n`n# [지금까지의 반영할 사항]`n$(if ($c.pending.Trim()) { $c.pending.Trim() } else { '없음' })"
  $in += "`n`n# [대화]`n$hist`n`n# [할 일]`n위 대화의 마지막 사용자 말에 $($r.name)로서 답하고, 맨 끝에 반영할 사항 목록을 붙인다."
  $d = Join-Path $dir '대화'; if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Force $d | Out-Null }
  $f = @{ in = (Get-ChatPath $dir "$role-입력.md"); out = (Get-ChatPath $dir "$role-답.md"); state = (Get-ChatPath $dir "$role-상태.json") }
  foreach ($x in $f.out, $f.state) { if (Test-Path -LiteralPath $x) { Remove-Item -LiteralPath $x -Force } }
  Write-Utf8 $f.in $in
  # 채팅은 빨리 오가야 하므로 고른 엔진·모델을 쓰되 노력은 '보통'까지만 쓴다(실제 수정은 고른 노력 그대로). 제미나이는 모델 이름 끝이 노력이다
  $eng = @{ provider = "$($b.provider)"; model = "$($b.model)"; effort = "$($b.effort)"; maxRounds = "$($b.maxRounds)" }
  $ce = @{ provider = $eng.provider; model = ($eng.model -replace '^(gemini-.+)-(high|xhigh)$', '$1-medium'); effort = $(if ($eng.effort -eq 'low') { 'low' } else { 'medium' }) }
  $a = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -RunDir "{1}" -ChatIn "{2}" -ProofOut "{3}" -ProofState "{4}"' -f (Join-Path $root 'loop.ps1'), $dir, $f.in, $f.out, $f.state
  if ($r.web) { $a += ' -ChatWeb' }
  $a += Get-AgentArgs ([pscustomobject]$ce)
  $psi = New-Object Diagnostics.ProcessStartInfo 'powershell.exe', $a
  $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
  $pr = [Diagnostics.Process]::Start($psi)
  $c.busy = $true; $c.pid = $pr.Id; $c.at = (Get-Date -Format 's'); $c.engine = $eng
  Save-Chat $dir $role $c
  return $c
}
# 답이 왔으면 대화에 붙인다. 대화를 이미 끝낸 상태(닫는중)면 목록을 바로 적용한다
function Update-Chat([string]$dir, [string]$role) {
  $c = Read-Chat $dir $role
  if ($c.busy) {
    $raw = Read-Shared (Get-ChatPath $dir "$role-상태.json"); $s = $null
    if ($raw) { try { $s = $raw | ConvertFrom-Json } catch { } }
    if ($s -and $s.state -eq 'done') {
      $t = Get-Norm "$(Read-Shared (Get-ChatPath $dir "$role-답.md"))"
      $m = [regex]::Match($t, '(?s)\n?[ \t`*]*=== *반영할 사항 *===[ \t`*]*\n?(.*?)(?:=== *끝 *===|\z)')
      if ($m.Success) {
        $list = @($m.Groups[1].Value -split "`n" | ForEach-Object { $_.Trim().Trim('`').Trim() } | Where-Object { $_ -and $_ -notmatch '^[-*•]?\s*\(?없음\)?[.。]?$' }) -join "`n"
        $c.pending = $list; $t = ($t.Substring(0, $m.Index) + $t.Substring($m.Index + $m.Length)) -replace '(?m)^\s*```\s*$', ''
      }
      Add-ChatMsg $c 'agent' $(if ($t.Trim()) { $t.Trim() } else { '반영할 사항을 정리했습니다.' }); $c.busy = $false; Save-Chat $dir $role $c
    } elseif ($s -and $s.state -eq 'error') {
      Add-ChatMsg $c 'err' "답을 받지 못했습니다. $($s.error)"; $c.busy = $false; Save-Chat $dir $role $c
    } else {
      $fresh = $false; try { $fresh = ((Get-Date) - [datetime]::Parse($c.at)).TotalSeconds -lt 15 } catch { }
      if (-not $fresh -and -not (Get-Process -Id $c.pid -ErrorAction SilentlyContinue) -and -not (Test-Path -LiteralPath (Get-ChatPath $dir "$role-상태.json"))) {
        Add-ChatMsg $c 'err' '답을 쓰던 프로그램이 중간에 끝났습니다.'; $c.busy = $false; Save-Chat $dir $role $c
      }
    }
  }
  if (-not $c.busy -and (Test-Path -LiteralPath (Get-ChatPath $dir "닫는중_$role.txt"))) {
    Remove-ChatMark $dir "닫는중_$role.txt"
    if (@($c.msgs).Count -and $c.msgs[-1].w -eq 'err') { return $c }   # 답을 못 받았으면 적용하지 않고 알린다
    try { [void](Invoke-ChatApply $dir $role $(if ($je = Get-JobEngine $dir) { $je } else { $c.engine })) } catch { Add-ChatMsg $c 'err' "반영하지 못했습니다. $($_.Exception.Message)"; Save-Chat $dir $role $c }
    $c = Read-Chat $dir $role
  }
  return $c
}
function Get-ChatView([string]$dir, [string]$role) {
  $c = Update-Chat $dir $role; $plan = Get-ChatPlan $dir $role $true
  return @{ role = $role; name = $chatRoles[$role].name; msgs = @($c.msgs); pending = $c.pending; busy = $c.busy; closing = (Test-Path -LiteralPath (Get-ChatPath $dir "닫는중_$role.txt")); plan = $plan.text; can = ($plan.act -ne 'no') }
}
# 상태를 물을 때마다: 창을 닫은 뒤 늦게 온 답을 적용하고, 반영 안 한 목록이 남은 담당자를 알려 준다
function Get-ChatMarks([string]$dir) {
  $d = Join-Path $dir '대화'; if (-not (Test-Path -LiteralPath $d)) { return @{ due = @(); closing = @() } }
  foreach ($f in @(Get-ChildItem -LiteralPath $d -Filter '닫는중_*.txt' -File)) { $r = $f.BaseName.Substring(4); if ($chatRoles.Contains($r)) { [void](Update-Chat $dir $r) } }
  return @{ due = @(Get-ChildItem -LiteralPath $d -Filter '미반영_*.txt' -File | ForEach-Object { $_.BaseName.Substring(4) }); closing = @(Get-ChildItem -LiteralPath $d -Filter '닫는중_*.txt' -File | ForEach-Object { $_.BaseName.Substring(4) }) }
}
function Stop-Chat([string]$dir, [string]$role, [bool]$apply, $b) {
  $c = Update-Chat $dir $role
  if (-not $apply) {
    if ($c.busy) {
      $p = Get-Process -Id $c.pid -ErrorAction SilentlyContinue
      if ($p -and $p.ProcessName -like 'powershell*') { Start-Process -FilePath taskkill.exe -ArgumentList "/PID $($c.pid) /T /F" -WindowStyle Hidden -Wait }
      $c.busy = $false
    }
    Remove-ChatMark $dir "닫는중_$role.txt"
    if ($c.pending.Trim()) { Add-ChatMsg $c 'sys' '반영하지 않고 대화를 끝냈습니다.' }
    $c.pending = ''; Save-Chat $dir $role $c
    return @{ applied = $false; started = $false; msg = '' }
  }
  if ($c.busy) { Write-Utf8 (Get-ChatPath $dir "닫는중_$role.txt") (Get-Date -Format o); return @{ applied = $false; started = $false; waiting = $true; msg = '' } }
  return (Invoke-ChatApply $dir $role $b)
}
# 필수 요구 사항: 시작·이어서 하기 때마다 저장(비우면 지움). loop가 바뀐 것을 알아채고 검토부터 다시 한다
function Save-Requirement([string]$dir, $b) {
  if ($null -eq $b.req) { return }
  $f = Join-Path $dir '필수요구사항.md'
  $new = ("$($b.req)" -replace "`r`n", "`n").Trim()
  $old = "$(Read-Shared $f)".Trim()
  if ($new -eq $old) { return }
  Write-Utf8 $f $new
  Add-Log $dir $(if ($new) { "필수 요구 사항 저장: $(($new -replace "`n", ' / '))" } else { '필수 요구 사항을 비움' })
}
function Get-Inputs([string]$dir) {
  $ty = "$(Read-Shared (Join-Path $dir '유형.txt'))"
  $at = Get-Attach $dir; if ($at) { $at.text = "$(Read-Shared (Join-Path $dir '첨부자료.md'))" }
  return @{
    attach = $at
    topic = "$(Read-Shared (Join-Path $dir '소재.md'))"; sample = "$(Read-Shared (Join-Path $dir '샘플.md'))"
    req = "$(Read-Shared (Join-Path $dir '필수요구사항.md'))"
    area = (Get-AreaOf $dir)
    type = $(if ($ty -like '주제*') { 1 } elseif ($ty -like '단일*') { 2 } else { 0 })
  }
}
function Start-Loop([string]$dir, [bool]$cont, $b) {
  $en = Get-EngineSpec $b; Set-JobEngine $dir $en; [void](Save-Area $dir $b)
  $stop = Join-Path $dir 'STOP'; if (Test-Path -LiteralPath $stop) { Remove-Item -LiteralPath $stop -Force }
  $a = ('-NoProfile -ExecutionPolicy Bypass -File "{0}" -RunDir "{1}" -MaxRounds {2}' -f (Join-Path $root 'loop.ps1'), $dir, $en.maxRounds) + (Get-AgentArgs $en)
  if ($cont) { $a += ' -Continue'; Set-AttachRatio $dir $b }
  $psi = New-Object Diagnostics.ProcessStartInfo 'powershell.exe', $a
  $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
  # loop.ps1이 스스로 pid·상태를 쓰기 전 1~2초 동안도 '진행 중'으로 보이게 먼저 써 둔다
  Write-Utf8 (Join-Path $dir '상태.txt') "준비|0|$(Get-Date -Format o)"
  $p = [Diagnostics.Process]::Start($psi)
  Write-Utf8 (Join-Path $dir 'pid.txt') "$($p.Id)"
}
function Stop-Now([string]$dir) {
  $id = Get-RunPid $dir
  if ($id) { Start-Process -FilePath taskkill.exe -ArgumentList "/PID $id /T /F" -WindowStyle Hidden -Wait }
  $stop = Join-Path $dir 'STOP'; if (Test-Path -LiteralPath $stop) { Remove-Item -LiteralPath $stop -Force }
  Add-Log $dir '즉시 정지함 (진행 중이던 단계는 저장되지 않음)'
  Write-Utf8 (Join-Path $dir '상태.txt') "종료|즉시 정지함 — [이어서 하기]로 계속할 수 있음|$(Get-Date -Format o)"
}

# ── 지침 파일 ──────────────────────────────────────────────
function Initialize-GuideDefaults {
  # 처음 실행할 때의 지침을 '기본값'으로 보관한다 (되돌리기용)
  if (-not (Test-Path -LiteralPath $guideDefault)) { New-Item -ItemType Directory -Force $guideDefault | Out-Null }
  foreach ($f in @($guides.Values | ForEach-Object { $_.file }) + @(foreach ($a in $areaNames.Keys) { foreach ($n in $areaRoles) { Get-AreaRoleFile $a $n } })) {
    $src = Join-Path $root $f; $dst = Join-Path $guideDefault $f
    $from, $to = $(if (-not (Test-Path -LiteralPath $dst)) { $src, $dst } elseif ($f -like '영역지침\*' -and -not (Test-Path -LiteralPath $src)) { $dst, $src } else { '', '' })   # 지워진 영역 지침은 기본값에서 살린다
    if ($from -and (Test-Path -LiteralPath $from)) {
      $dd = Split-Path -Parent $to; if (-not (Test-Path -LiteralPath $dd)) { New-Item -ItemType Directory -Force $dd | Out-Null }
      Copy-Item -LiteralPath $from -Destination $to
    }
  }
}
# 영역을 함께 받으면 그 영역의 지침 파일(영역지침\<영역>\<담당자>.md)
function Get-GuideFile([string]$key, [string]$area) { return (Get-AreaRoleFile $area $guides[$key].file) }
function Get-GuideInfo([string]$key, [string]$area) {
  $g = $guides[$key]; $f = Get-GuideFile $key $area; $p = Join-Path $root $f; $byArea = $areaRoles -contains $g.file
  $mod = $(if (Test-Path -LiteralPath $p) { (Get-Item -LiteralPath $p).LastWriteTime.ToString('MM-dd HH:mm') } else { '' })
  $title = $(if (-not $byArea) { $g.title } elseif ($f -ne $g.file) { "$($areaNames[$area]) — $($g.title)" } else { "공통 — $($g.title)" })
  return @{ key = $key; file = $f; name = $g.title; title = $title; byArea = $byArea; area = $(if ($f -ne $g.file) { $area } else { '' }); modified = $mod; hasDefault = (Test-Path -LiteralPath (Join-Path $guideDefault $f)) }
}
function Backup-Guide([string]$key, [string]$area) {
  $f = Get-GuideFile $key $area; $p = Join-Path $root $f
  if (-not (Test-Path -LiteralPath $p)) { return }
  if (-not (Test-Path -LiteralPath $guideBackup)) { New-Item -ItemType Directory -Force $guideBackup | Out-Null }
  $name = $(if ($f -like '영역지침\*') { "$($area)_" }) + [IO.Path]::GetFileNameWithoutExtension($f) + '_' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.md'
  Copy-Item -LiteralPath $p -Destination (Join-Path $guideBackup $name) -Force
}

# ── HTTP ───────────────────────────────────────────────────
function Send-Bytes($ctx, [byte[]]$bytes, [string]$type, [int]$code = 200) {
  try {
    $r = $ctx.Response; $r.StatusCode = $code; $r.ContentType = $type
    $r.Headers['Cache-Control'] = 'no-store'
    $r.ContentLength64 = $bytes.Length
    $r.OutputStream.Write($bytes, 0, $bytes.Length); $r.OutputStream.Close()
  } catch { }
}
function Send-Json($ctx, $obj, [int]$code = 200) {
  Send-Bytes $ctx ($utf8.GetBytes((ConvertTo-Json $obj -Compress -Depth 6))) 'application/json; charset=utf-8' $code
}
function Get-Query($req) {
  $q = @{}
  $s = $req.Url.Query.TrimStart('?')
  foreach ($kv in $s.Split('&')) {
    if (-not $kv) { continue }
    $i = $kv.IndexOf('='); if ($i -lt 0) { $q[[Uri]::UnescapeDataString($kv)] = ''; continue }
    $q[[Uri]::UnescapeDataString($kv.Substring(0, $i).Replace('+', ' '))] = [Uri]::UnescapeDataString($kv.Substring($i + 1).Replace('+', ' '))
  }
  return $q
}
function Read-Body($req) {
  $sr = New-Object IO.StreamReader($req.InputStream, $utf8)
  $t = $sr.ReadToEnd(); $sr.Close()
  if (-not $t) { return [pscustomobject]@{} }
  return ($t | ConvertFrom-Json)
}
$mime = @{ '.html' = 'text/html; charset=utf-8'; '.css' = 'text/css; charset=utf-8'; '.js' = 'application/javascript; charset=utf-8'; '.png' = 'image/png'; '.ico' = 'image/x-icon'; '.svg' = 'image/svg+xml' }

function Invoke-Api($ctx) {
  $req = $ctx.Request; $path = $req.Url.AbsolutePath
  if ($req.HttpMethod -eq 'GET') {
    $q = Get-Query $req
    switch ($path) {
      '/api/hello' { Send-Json $ctx @{ ok = $true; app = 'dokseo'; pid = $PID; code = "$codeStamp"; review = $true; proof = $true }; return }
      '/api/state' {
        $name = "$($q['job'])"
        if ($name -eq '__latest__') { $l = @(Get-ChildItem -LiteralPath $results -Directory | Sort-Object Name | Select-Object -Last 1); $name = $(if ($l.Count) { $l[0].Name } else { '' }) }
        $dir = Resolve-Job $name
        $o = @{ jobs = (Get-Jobs); job = $null }
        if ($dir) {
          $ws = 0; $wp = 0; $wi = 0; $wh = 0; [void][int]::TryParse("$($q['sv'])", [ref]$ws); [void][int]::TryParse("$($q['pv'])", [ref]$wp); [void][int]::TryParse("$($q['iv'])", [ref]$wi); [void][int]::TryParse("$($q['hv'])", [ref]$wh)
          $o.job = Get-JobState $dir $ws $wp $wi $wh
        }
        Send-Json $ctx $o; return
      }
      '/api/inputs' {
        $dir = Resolve-Job "$($q['job'])"
        if (-not $dir) { Send-Json $ctx @{ error = '작업 폴더를 찾지 못했습니다.' } 404; return }
        Send-Json $ctx (Get-Inputs $dir); return
      }
      '/api/clipboard' { $t = Get-Clipboard -Raw; Send-Json $ctx @{ text = "$t" }; return }
      '/api/gichul' {
        # 목록.json을 그대로 보낸다(폴더가 바뀌었으면 먼저 다시 만듦)
        $src = Get-GichulSrc
        $u = Update-Gichul $src $false
        $raw = Read-Shared $gichulIndex
        if (-not $raw) { Send-Json $ctx @{ error = $(if ($u.error) { $u.error } else { '기출 목록이 없습니다.' }); src = $src } 404; return }
        if (-not $u.ok) { $raw = '{"warn":' + (ConvertTo-Json "$($u.error) (이전에 읽어 둔 목록을 보여 줍니다)") + ',' + $raw.TrimStart().Substring(1) }
        Send-Bytes $ctx ($utf8.GetBytes($raw)) 'application/json; charset=utf-8'; return
      }
      '/api/guides' { Send-Json $ctx @{ guides = @($guides.Keys | ForEach-Object { Get-GuideInfo $_ "$($q['area'])" }) }; return }
      '/api/proofread' { Send-Json $ctx (Get-Proofread "$($q['job'])" "$($q['id'])"); return }
      '/api/chat' {
        $dir = Resolve-Job "$($q['job'])"; $role = "$($q['role'])"
        if (-not $dir -or -not $chatRoles.Contains($role)) { Send-Json $ctx @{ error = '대화할 작업을 찾지 못했습니다.' } 400; return }
        Send-Json $ctx (Get-ChatView $dir $role); return
      }
      '/api/rewind' {
        $dir = Resolve-Job "$($q['job'])"
        if (-not $dir) { Send-Json $ctx @{ error = '작업 폴더를 찾지 못했습니다.' } 400; return }
        Send-Json $ctx (Get-RewindInfo $dir); return
      }
      '/api/templates' {
        $r = Invoke-Py @((Join-Path $root '양식분석.py'), '--list', '--kind', (Get-TemplateKind "$($q['kind'])")) 120
        if ($r.Code -ne 0 -or -not "$($r.Out)".Trim().StartsWith('[')) { Send-Json $ctx @{ error = "양식 목록을 읽지 못했습니다: $("$($r.Err)".Trim())" } 500; return }
        Send-Bytes $ctx ($utf8.GetBytes('{"templates":' + "$($r.Out)".Trim() + '}')) 'application/json; charset=utf-8'; return
      }
      '/api/template-add' { Send-Json $ctx (Get-TemplateAdd "$($q['id'])"); return }
      '/api/guide' {
        $key = "$($q['key'])"; $area = "$($q['area'])"
        if (-not $guides.Contains($key)) { Send-Json $ctx @{ error = '알 수 없는 지침입니다.' } 404; return }
        $o = Get-GuideInfo $key $area
        $o.text = "$(Read-Shared (Join-Path $root $o.file))"
        Send-Json $ctx $o; return
      }
    }
    Send-Json $ctx @{ error = 'not found' } 404; return
  }
  if ($req.HttpMethod -ne 'POST') { Send-Json $ctx @{ error = 'method' } 405; return }
  # 다른 웹 페이지가 몰래 버튼을 누르지 못하게, 이 화면만 붙이는 머리글을 확인한다
  if ($req.Headers['X-Dokseo'] -ne '1') { Send-Json $ctx @{ error = 'forbidden' } 403; return }
  if ($path -eq '/api/template-add') {
    try { $id = Start-TemplateAdd $req (Get-Query $req) } catch { Send-Json $ctx @{ error = "$($_.Exception.Message)" } 400; return }
    Send-Json $ctx @{ ok = $true; id = $id }; return
  }
  if ($path -eq '/api/attach') {
    try { $o = Read-Attachment $req (Get-Query $req) } catch { Send-Json $ctx @{ error = "$($_.Exception.Message)" } 400; return }
    Send-Bytes $ctx ($utf8.GetBytes($o)) 'application/json; charset=utf-8'; return
  }
  $b = Read-Body $req
  switch ($path) {
    '/api/start' {
      $topic = "$($b.topic)".Trim()
      $setP = $(if ($b.set) { Get-Norm $b.set.passage } else { '' })
      $atName = $(if ($b.attach -and "$($b.attach.text)".Trim()) { [IO.Path]::GetFileNameWithoutExtension("$($b.attach.name)") + ' ' } else { '' })
      if (-not $topic -and -not $setP -and -not $atName) { Send-Json $ctx @{ error = '① 소재를 먼저 입력하거나 파일을 첨부해 주세요. (검토할 지문·문항을 넣었다면 소재 없이 시작할 수 있습니다)' } 400; return }
      $first = $(if ($topic) { ($topic -split "`r?`n")[0] } elseif (-not $setP) { $atName } else { '검토_' + (($setP -split "`n" | Where-Object { $_.Trim() -and $_.Trim() -notmatch '^[\(\[]\s*[가-힣]\s*[\)\]]$' } | Select-Object -First 1) -replace '[㉠-㉻ⓐ-ⓩⒶ-Ⓩ<>\[\]/]', '') })
      $slug = ($first -replace '[\\/:*?"<>|\t]', ' ').Trim()
      if ($slug.Length -gt 24) { $slug = $slug.Substring(0, 24).Trim() }
      $dir = Join-Path $results ((Get-Date -Format 'yyyyMMdd-HHmmss') + '_' + $slug)
      New-Item -ItemType Directory -Force $dir | Out-Null
      Save-Inputs $dir $b
      if ($setP) {
        $si = Get-Norm $b.set.items; $sa = ("$($b.set.answers)").Trim()
        Write-Utf8 (Join-Path $dir '검토모드.txt') "사용자가 가져온 지문·문항을 검토하는 작업 ($(Get-Date -Format 'yyyy-MM-dd HH:mm'))"
        $t = Join-ViewParts '□ 세트 v1 — 사용자가 넣은 지문·문항' $setP $si $sa
        Write-Utf8 (Get-SetPath $dir 1 '') $t; Write-Utf8 (Join-Path $dir '지문과문항.md') $t
        Add-Log $dir "검토 모드로 시작 — 사용자가 넣은 지문$(if ($si) { "·문항 $(Get-ItemTotal $si)개" })를 세트 v1로 저장"
      }
      Start-Loop $dir $false $b
      Send-Json $ctx @{ ok = $true; job = (Split-Path $dir -Leaf); review = [bool]$setP }; return
    }
    '/api/engine' {
      $dir = Resolve-Job "$($b.job)"
      if (-not $dir) { Send-Json $ctx @{ error = '작업 폴더를 찾지 못했습니다.' } 400; return }
      Set-JobEngine $dir $b
      Send-Json $ctx @{ ok = $true; running = ((Get-RunPid $dir) -ne 0) }; return
    }
    '/api/area' {
      $dir = Resolve-Job "$($b.job)"
      if (-not $dir) { Send-Json $ctx @{ error = '작업 폴더를 찾지 못했습니다.' } 400; return }
      if (-not $areaNames.Contains("$($b.area)")) { Send-Json $ctx @{ error = '영역은 인문·사회·과학 가운데 하나입니다.' } 400; return }
      $ch = Save-Area $dir $b
      Send-Json $ctx @{ ok = $true; changed = $ch; running = ((Get-RunPid $dir) -ne 0) }; return
    }
    '/api/continue' {
      $dir = Resolve-Job "$($b.job)"
      if (-not $dir) { Send-Json $ctx @{ error = '이어서 할 작업이 없습니다. 먼저 [시작]을 눌러 주세요.' } 400; return }
      if ((Get-RunPid $dir) -ne 0) { Send-Json $ctx @{ error = '이 작업은 이미 진행 중입니다.' } 400; return }
      $reqChanged = ($null -ne $b.req) -and (("$($b.req)" -replace "`r`n", "`n").Trim() -ne "$(Read-Shared (Join-Path $dir '필수요구사항.md'))".Trim())
      $passageApproved = Test-Path -LiteralPath (Join-Path $dir '최종지문_원본.md')
      # 지문이 승인된 뒤 요구 사항이 바뀌면: 문항만 고칠지, 지문 승인을 풀고 지문부터 고칠지 묻는다
      if ($reqChanged -and $passageApproved -and -not "$($b.reopen)") {
        Send-Json $ctx @{ choose = "지문은 이미 승인되어 문항 단계에 있습니다. 바뀐 필수 요구 사항을 어디에 적용할까요?`n`n• 문항만 수정: 승인된 지문은 그대로 두고 문항을 다시 검토·수정합니다.`n• 지문부터 다시: 지문 승인을 풀고, 지문 검토자가 최근 지문을 이 요구 사항으로 다시 검토해 수정합니다. 지문이 다시 승인되면 문항을 새 지문에 맞게 다시 만듭니다(지금 문항은 참고로 넘기고, 파일은 작업 폴더의 ‘되돌림_…’ 폴더에 보관)." }; return
      }
      if ((Test-ReviewMode $dir) -and -not (Test-Path -LiteralPath (Join-Path $dir '최종_지문과문항.md')) -and -not $reqChanged -and -not (Test-ChatFixDue $dir)) {
        $ks = Get-SetVersions $dir
        if ($ks.Count -and (Test-SetReviewed $dir $ks[-1]) -and -not (Test-Path -LiteralPath (Join-Path $dir 'AI수정요청.txt'))) {
          Send-Json $ctx @{ decide = "세트 v$($ks[-1]) 검토가 끝났습니다. 다음에 할 일을 고르세요.`n`n• 직접 수정: 피드백과 수정 제안본을 보며 내가 고칩니다. 저장하면 다시 검토합니다.`n• AI에게 수정 맡기기: 지문 제작자·문항 제작자가 피드백대로 고친 세트 v$($ks[-1] + 1)을 만들고, 다시 검토한 뒤 멈춥니다.`n• 이대로 확정: 세트 v$($ks[-1])을 최종본으로 정합니다(이후 자유 수정·최종 검토 가능)." }; return
        }
      }
      $force = [bool]$b.force
      if ("$($b.reopen)" -eq 'passage' -and $passageApproved) { Reopen-Passage $dir; $force = $true }
      elseif ("$($b.reopen)" -eq 'items') { $force = $true }
      $ep = Join-Path $dir 'EDIT_PAUSED'; if (Test-Path -LiteralPath $ep) { Remove-Item -LiteralPath $ep -Force }
      $hsOnly = ((Test-HsStale $dir) -or (Get-FinalFlag $dir)) -and -not $reqChanged
      if ((Test-ReviewMode $dir) -and (Test-Path -LiteralPath (Join-Path $dir '최종_지문과문항.md')) -and -not (Test-FinalStale $dir) -and -not $hsOnly) {
        if (-not $force) { Send-Json $ctx @{ confirm = '검토 모드에서 확정한 최종본입니다. 최종 검토를 한 번 더 할까요? (바뀐 필수 요구 사항이 있으면 함께 반영해 점검합니다)' }; return }
        $rf = Join-Path $dir '최종검토_기준.txt'; if (Test-Path -LiteralPath $rf) { Remove-Item -LiteralPath $rf -Force }
      }
      if ((Test-Path -LiteralPath (Join-Path $dir '최종_지문과문항.md')) -and -not $force -and -not (Test-FinalStale $dir) -and -not $hsOnly) {
        $msg = if ($reqChanged) { '이 작업은 지문과 문항이 모두 최종 승인되었습니다. 바뀐 필수 요구 사항으로 문항을 다시 검토·수정할까요? (승인된 지문은 고치지 않습니다)' } else { '이 작업은 지문과 문항이 모두 최종 승인되었습니다. 문항을 한 번 더 다듬을까요?' }
        Send-Json $ctx @{ confirm = $msg }; return
      }
      if ("$($b.topic)".Trim()) { Save-Inputs $dir $b } else { Save-Requirement $dir $b }
      Start-Loop $dir $true $b
      Send-Json $ctx @{ ok = $true; job = (Split-Path $dir -Leaf) }; return
    }
    '/api/edit/begin' {
      $dir = Resolve-Job "$($b.job)"
      if (-not $dir) { Send-Json $ctx @{ error = '작업 폴더를 찾지 못했습니다.' } 400; return }
      $stage = Get-EditStage $dir
      if (-not $stage) { Send-Json $ctx @{ error = '아직 고칠 지문이 없습니다. 구조 단계가 끝나고 지문 v1이 나온 뒤에 고칠 수 있습니다.' } 400; return }
      $paused = $false
      # peek: 빠른 검토의 [반영]이 최신 글만 읽을 때 — 진행 중인 작업을 멈추지 않고 거절한다
      if ([bool]$b.peek -and (Get-RunPid $dir) -ne 0) { Send-Json $ctx @{ error = '작업이 진행 중이라 지금은 반영할 수 없습니다. [■ 정지] 뒤나 작업이 끝난 뒤에 눌러 주세요.' } 400; return }
      if ((Get-RunPid $dir) -ne 0) {
        Stop-Now $dir
        Write-Utf8 (Join-Path $dir 'EDIT_PAUSED') (Get-Date -Format o)
        Add-Log $dir '사용자 직접 수정을 위해 일시 정지함 — 저장하면 고친 내용까지 포함해 검토를 이어서 함'
        Write-Utf8 (Join-Path $dir '상태.txt') "종료|일시 정지 — 사용자 직접 수정 중|$(Get-Date -Format o)"
        $paused = $true
      }
      $o = @{ ok = $true; stage = $stage; paused = $paused; passage = ''; items = ''; answers = ''; src = '' }
      if ($stage -eq 'passage') {
        $lv = Get-LatestFile $dir 'v*-집필.md'; $o.passage = Get-Section "$(Read-Shared $lv.FullName)" '2'; $o.src = "지문 $(($lv.BaseName -split '-')[0])"
        $o.proofX = "$(Read-Shared (Join-Path $dir ($lv.Name -replace '-집필\.md$', '-문장검토.md')))"
      } elseif ($stage -eq 'set') {
        $k = (Get-SetVersions $dir)[-1]
        $vp = Get-ViewParts "$(Read-Shared (Get-SetPath $dir $k ''))"
        $o.passage = $vp.passage; $o.items = $vp.items; $o.answers = $vp.answers; $o.src = "세트 v$k"
        $pp = Get-Proposal "$(Read-Shared (Get-SetPath $dir $k '-지문검토'))"
        $ip = Get-Proposal "$(Read-Shared (Get-SetPath $dir $k '-문항검토'))"
        $o.proposalP = $(if ($pp) { (Get-ViewParts "[지문]`n$pp").passage } else { '' })
        if ($ip) { $x = Get-ViewParts "[문항]`n$ip"; $o.proposalI = $x.items; $o.proposalA = $x.answers } else { $o.proposalI = ''; $o.proposalA = '' }
        $o.reviewed = [bool](Test-SetReviewed $dir $k)
        $o.reviewP = "$(Read-Shared (Get-SetPath $dir $k '-지문검토'))"; $o.reviewI = "$(Read-Shared (Get-SetPath $dir $k '-문항검토'))"
        $o.proofX = "$(Read-Shared (Get-SetPath $dir $k '-문장검토'))"
        # 검토한 뒤 직접 고쳐 저장만 한 판이면, 검토한 그 판의 글·검토 결과를 함께 준다(아직 바꾸지 않은 수정 사항 칸을 이어서 보이게)
        $j = $k
        while ($j -gt 1 -and -not (Test-Path -LiteralPath (Get-SetPath $dir $j '-지문검토')) -and "$(Read-Shared (Get-SetPath $dir $j ''))" -match '^\s*□ 세트 v\d+ — 사용자 직접 수정') { $j-- }
        if ($j -lt $k -and (Test-SetReviewed $dir $j)) {
          $bp = Get-ViewParts "$(Read-Shared (Get-SetPath $dir $j ''))"
          $o.reviewP = "$(Read-Shared (Get-SetPath $dir $j '-지문검토'))"; $o.reviewI = "$(Read-Shared (Get-SetPath $dir $j '-문항검토'))"
          if (-not $o.proofX) { $o.proofX = "$(Read-Shared (Get-SetPath $dir $j '-문장검토'))" }
          $pp = Get-Proposal $o.reviewP; $ip = Get-Proposal $o.reviewI
          $q = @{ src = "세트 v$j"; passage = $bp.passage; items = $bp.items; answers = $bp.answers; proposalP = $(if ($pp) { (Get-ViewParts "[지문]`n$pp").passage } else { '' }); proposalI = ''; proposalA = '' }
          if ($ip) { $x = Get-ViewParts "[문항]`n$ip"; $q.proposalI = $x.items; $q.proposalA = $x.answers }
          $o.base = $q
        }
      } elseif ($stage -eq 'items') {
        $vp = Get-ViewParts "$(Read-Shared (Join-Path $dir '지문과문항.md'))"
        $o.passage = $(if ($vp.passage) { $vp.passage } else { Get-Section "$(Read-Shared (Join-Path $dir '최종지문_원본.md'))" '2' })
        $li = Get-LatestFile $dir '문항v*-제작.md'
        if ($li) { $raw = "$(Read-Shared $li.FullName)"; $o.items = (Get-Section $raw '2') -replace '(?m)^```.*$', ''; $o.items = $o.items.Trim(); $o.answers = Get-AnswerLine $raw; $o.src = "승인된 지문 · 문항 $(($li.BaseName -split '-')[0])"; $o.proofX = "$(Read-Shared (Join-Path $dir ($li.Name -replace '-제작\.md$', '-문장검토.md')))" } else { $o.src = '승인된 지문 (문항은 아직 없음)' }
      } else {
        $vp = Get-ViewParts "$(Read-Shared (Join-Path $dir '최종_지문과문항.md'))"
        $o.passage = $vp.passage; $o.items = $vp.items; $o.answers = $vp.answers; $o.src = '최종본'
        $lf = Get-LatestFile $dir '최종검토v*.md'; $o.reviewF = $(if ($lf) { "$(Read-Shared $lf.FullName)" } else { '' })
      }
      Send-Json $ctx $o; return
    }
    '/api/edit/save' {
      $dir = Resolve-Job "$($b.job)"
      if (-not $dir) { Send-Json $ctx @{ error = '작업 폴더를 찾지 못했습니다.' } 400; return }
      if ((Get-RunPid $dir) -ne 0) { Send-Json $ctx @{ error = '작업이 다시 진행 중이라 저장하지 않았습니다. [■ 정지] 뒤에 다시 고쳐 주세요.' } 400; return }
      $stage = Get-EditStage $dir
      if ($stage -ne "$($b.stage)") { Send-Json $ctx @{ error = "고치는 동안 단계가 바뀌었습니다($($b.stage) → $stage). 창을 닫고 다시 [✎ 직접 수정]을 눌러 주세요." } 400; return }
      $np = Get-Norm $b.passage; $ni = Get-Norm $b.items; $na = ("$($b.answers)").Trim()
      if (-not $np) { Send-Json $ctx @{ error = '지문이 비어 있습니다.' } 400; return }
      $changed = $false; $msg = ''
      if ($stage -eq 'set') {
        $k = (Get-SetVersions $dir)[-1]
        $vp = Get-ViewParts "$(Read-Shared (Get-SetPath $dir $k ''))"
        $pc = Add-UserEdit $dir "지문 직접 수정 (검토 모드 · 세트 v$k)" $vp.passage $np $false
        $ic = Add-UserEdit $dir "문항 직접 수정 (검토 모드 · 세트 v$k)" $vp.items $ni $true
        $ac = $na -ne $vp.answers
        if ($ac) { [IO.File]::AppendAllText((Join-Path $dir '사용자수정.md'), "## [$(Get-Date -Format 'MM-dd HH:mm')] 정답 직접 수정 (검토 모드 · 세트 v$k)`n- 고치기 전: $($vp.answers)`n- 고친 뒤: $na`n`n", $utf8) }
        if ($pc -or $ic -or $ac) {
          $changed = $true
          # 아직 검토 전인 세트는 그 자리에 덮어쓰고, 검토가 끝난 세트는 새 판으로 남긴다
          $nk = $(if (Test-Path -LiteralPath (Get-SetPath $dir $k '-지문검토')) { $k + 1 } else { $k })
          $t = Join-ViewParts "□ 세트 v$nk — 사용자 직접 수정$(if ($nk -gt $k) { " (세트 v$k 을 고친 판)" })" $np $ni $na
          Write-Utf8 (Get-SetPath $dir $nk '') $t; Write-Utf8 (Join-Path $dir '지문과문항.md') $t
          Add-Log $dir "사용자가 세트를 직접 고침 → 세트 v$nk ($(@($(if ($pc) { '지문' }), $(if ($ic -or $ac) { '문항' }) | Where-Object { $_ }) -join '·'))"
          $msg = "세트 v$nk 로 저장했습니다."
        }
        $ai = Join-Path $dir 'AI수정요청.txt'; if ($changed -and (Test-Path -LiteralPath $ai)) { Remove-Item -LiteralPath $ai -Force; Add-Log $dir 'AI 수정 요청을 거둠 (사용자가 직접 고침)' }
      } elseif ($stage -eq 'passage') {
        $lv = Get-LatestFile $dir 'v*-집필.md'; $raw = "$(Read-Shared $lv.FullName)"
        $n = [int]([regex]::Match($lv.Name, '\d+').Value)
        if (Add-UserEdit $dir "지문 직접 수정 (지문 단계 · v$n → v$($n + 1))" (Get-Section $raw '2') $np $false) {
          $x = Set-Section $raw '2' $np; if (-not $x) { $x = $raw + "`n`n### 2. 지문 본문`n$np`n" }
          $same = ($raw -match '^\s*## \[사용자 직접 수정') -and -not (Test-Path -LiteralPath (Join-Path $dir ('v{0:D2}-검토.md' -f $n)))
          $tn = $(if ($same) { $n } else { $n + 1 })
          $hd = $(if ($same) { [regex]::Match($raw, '^\s*## \[사용자 직접 수정[^\n]*').Value.Trim() } else { "## [사용자 직접 수정 — v$tn] 지문 v$n 을 사용자가 직접 고친 판" })
          $x = [regex]::Replace($x, '(?s)^\s*## \[사용자 직접 수정[^\n]*\n+', '')
          Write-Utf8 (Join-Path $dir ('v{0:D2}-집필.md' -f $tn)) ("$hd`n`n" + $x)
          Write-Utf8 (Join-Path $dir '지문과문항.md') (Join-ViewParts "□ 작업 중 — 지문 v$tn (사용자 직접 수정, 검토 전)" $np '' '')
          Add-Log $dir "사용자가 지문을 직접 고침 → 지문 v$tn (다음 검토는 고친 내용까지 포함)"
          $changed = $true; $msg = "지문 v$tn 로 저장했습니다."
        }
      } else {
        $isFinal = $stage -eq 'final'
        $ff = Join-Path $dir $(if ($isFinal) { '최종_지문과문항.md' } else { '지문과문항.md' })
        $vp = Get-ViewParts "$(Read-Shared $ff)"
        $li = Get-LatestFile $dir '문항v*-제작.md'
        $oldP = $(if ($vp.passage) { $vp.passage } else { Get-Section "$(Read-Shared (Join-Path $dir '최종지문_원본.md'))" '2' })
        $oldI = $(if ($isFinal) { $vp.items } elseif ($li) { ((Get-Section "$(Read-Shared $li.FullName)" '2') -replace '(?m)^```.*$', '').Trim() } else { '' })
        $oldA = $(if ($isFinal) { $vp.answers } elseif ($li) { Get-AnswerLine "$(Read-Shared $li.FullName)" } else { '' })
        $where = $(if ($isFinal) { '최종본' } else { '문항 단계' })
        $pc = Add-UserEdit $dir "지문 직접 수정 ($where)" $oldP $np $false
        $ic = Add-UserEdit $dir "문항 직접 수정 ($where)" $oldI $ni $true
        $ac = $na -ne $oldA
        if ($ac) { [IO.File]::AppendAllText((Join-Path $dir '사용자수정.md'), "## [$(Get-Date -Format 'MM-dd HH:mm')] 정답 직접 수정 ($where)`n- 고치기 전: $oldA`n- 고친 뒤: $na`n`n", $utf8) }
        if ($pc -or $ic -or $ac) {
          $changed = $true
          if ($pc) { Set-ApprovedPassage $dir $np }
          $iv = 0
          if ($li) { $iv = New-UserItemVersion $dir $(if ($ic) { $ni } else { '' }) $(if ($ac) { $na } else { '' }) "${where}에서 고침" }
          if ($isFinal) {
            $head = $(if ($vp.head -match '사용자 수정') { $vp.head } else { "$($vp.head) · 사용자 수정" })
            $t = Join-ViewParts $head $np $ni $na
            Write-Utf8 $ff $t; Write-Utf8 (Join-Path $dir '지문과문항.md') $t
            Add-Log $dir "사용자가 최종본을 직접 고침$(if ($iv) { " (문항 v$iv 로도 저장)" }) — 최종 검토 전 상태가 됨"
            $msg = '최종본을 저장했습니다.'
          } else {
            Write-Utf8 (Join-Path $dir '지문과문항.md') (Join-ViewParts "□ 작업 중 — 승인 지문 · 문항$(if ($iv) { " v$iv" }) (사용자 직접 수정, 검토 전)" $np $ni $na)
            Add-Log $dir "사용자가 $(@($(if ($pc) { '지문' }), $(if ($ic -or $ac) { '문항' }) | Where-Object { $_ }) -join '·')을 직접 고침$(if ($iv) { " → 문항 v$iv (블라인드 풀이·문항 검토를 고친 내용으로 다시 함)" } else { ' (승인된 지문을 바꿈 — 문항 제작에 반영)' })"
            $msg = "저장했습니다$(if ($iv) { " (문항 v$iv)" })."
          }
        }
      }
      $ep = Join-Path $dir 'EDIT_PAUSED'; $wasPaused = (Test-Path -LiteralPath $ep) -and -not [bool]$b.quiet   # quiet: [반영]은 저장만 하고 작업을 다시 시작하지 않는다
      if ($wasPaused) { Remove-Item -LiteralPath $ep -Force }
      $go = [bool]$b.review -or $wasPaused
      if ($stage -eq 'final' -and [bool]$b.review -and -not $changed -and -not (Test-FinalStale $dir)) { $rf = Join-Path $dir '최종검토_기준.txt'; if (Test-Path -LiteralPath $rf) { Remove-Item -LiteralPath $rf -Force } }
      if ($go) { Start-Loop $dir $true $b; $msg += $(if ($stage -eq 'final') { ' 최종 검토를 시작합니다.' } elseif ($stage -eq 'set') { ' 고친 세트를 지문 검토·문항 검토로 다시 검토합니다.' } else { ' 고친 내용까지 포함해 검토를 이어 갑니다.' }) }
      elseif (-not $changed) { $msg = '바뀐 내용이 없습니다.' }
      Send-Json $ctx @{ ok = $true; changed = $changed; started = $go; msg = $msg.Trim() }; return
    }
    '/api/edit/cancel' {
      $dir = Resolve-Job "$($b.job)"
      if (-not $dir) { Send-Json $ctx @{ error = '작업 폴더를 찾지 못했습니다.' } 400; return }
      $ep = Join-Path $dir 'EDIT_PAUSED'; $resumed = $false
      if ((Test-Path -LiteralPath $ep) -and (Get-RunPid $dir) -eq 0) {
        Remove-Item -LiteralPath $ep -Force
        Add-Log $dir '직접 수정 취소 — 멈췄던 곳부터 이어서 진행'
        Start-Loop $dir $true $b; $resumed = $true
      }
      Send-Json $ctx @{ ok = $true; resumed = $resumed }; return
    }
    '/api/review/decide' {
      $dir = Resolve-Job "$($b.job)"
      if (-not $dir -or -not (Test-ReviewMode $dir)) { Send-Json $ctx @{ error = '검토 모드 작업이 아닙니다.' } 400; return }
      if ((Get-RunPid $dir) -ne 0) { Send-Json $ctx @{ error = '작업이 진행 중입니다.' } 400; return }
      if (Test-Path -LiteralPath (Join-Path $dir '최종_지문과문항.md')) { Send-Json $ctx @{ error = '이미 최종본으로 확정했습니다. 최종본은 [직접 수정]·[최종 검토 요청]으로 다룹니다.' } 400; return }
      $ks = Get-SetVersions $dir; if (-not $ks.Count) { Send-Json $ctx @{ error = '세트가 없습니다.' } 400; return }
      $k = $ks[-1]; $act = "$($b.action)"
      $ep = Join-Path $dir 'EDIT_PAUSED'; if (Test-Path -LiteralPath $ep) { Remove-Item -LiteralPath $ep -Force }
      Save-Requirement $dir $b
      switch ($act) {
        'ai' {
          if (-not (Test-SetReviewed $dir $k)) { Send-Json $ctx @{ error = "세트 v$k 은 아직 검토 전입니다. 먼저 검토해야 AI가 피드백대로 고칠 수 있습니다." } 400; return }
          Write-Utf8 (Join-Path $dir 'AI수정요청.txt') "세트 v$k 피드백으로 수정 ($(Get-Date -Format 'MM-dd HH:mm'))"
          Add-Log $dir "사용자가 AI 수정을 고름 — 세트 v$k 피드백으로 지문 제작자·문항 제작자가 고친 세트 v$($k + 1)을 만든 뒤 다시 검토"
          Start-Loop $dir $true $b
          Send-Json $ctx @{ ok = $true; started = $true; msg = "AI가 세트 v$k 피드백대로 고친 세트 v$($k + 1)을 만듭니다. 고친 뒤 다시 검토하고 멈춥니다." }; return
        }
        'review' {
          if (Test-SetReviewed $dir $k) { Move-SetReviews $dir $k; Add-Log $dir "세트 v$k 을 다시 검토함 (이전 검토는 이전검토 폴더에 보관)" }
          Start-Loop $dir $true $b
          Send-Json $ctx @{ ok = $true; started = $true; msg = "세트 v$k 검토를 시작합니다 (지문 검토 ‖ 문항 검토 동시 진행)." }; return
        }
        'finalize' {
          $vp = Get-ViewParts "$(Read-Shared (Get-SetPath $dir $k ''))"
          $t = Join-ViewParts "■ 최종본 — 세트 v$k 확정 (검토 모드)" $vp.passage $vp.items $vp.answers
          Write-Utf8 (Join-Path $dir '최종_지문과문항.md') $t; Write-Utf8 (Join-Path $dir '지문과문항.md') $t
          $ai = Join-Path $dir 'AI수정요청.txt'; if (Test-Path -LiteralPath $ai) { Remove-Item -LiteralPath $ai -Force }
          Add-Log $dir "사용자가 세트 v$k 을 최종본으로 확정 — 이후 자유 수정·최종 검토 가능"
          Send-Json $ctx @{ ok = $true; started = $false; msg = "세트 v$k 을 최종본으로 확정했습니다. 필요하면 [최종 검토 요청]으로 구조·지문·문항·형식을 한 번에 점검할 수 있습니다." }; return
        }
      }
      Send-Json $ctx @{ error = '알 수 없는 선택입니다.' } 400; return
    }
    '/api/rewind' {
      $dir = Resolve-Job "$($b.job)"
      if (-not $dir) { Send-Json $ctx @{ error = '작업 폴더를 찾지 못했습니다.' } 400; return }
      $opt = @((Get-RewindInfo $dir).options | Where-Object { $_.key -eq "$($b.target)" })
      if (-not $opt.Count) { Send-Json $ctx @{ error = '알 수 없는 선택입니다.' } 400; return }
      if (-not $opt[0].ok) { Send-Json $ctx @{ error = "$($opt[0].why)" } 400; return }
      # 진행 중이면 지금 단계를 바로 멈춘다(화면에서 확인을 받음)
      if ((Get-RunPid $dir) -ne 0) { Stop-Now $dir }
      Save-Requirement $dir $b
      try { $r = Invoke-Rewind $dir "$($b.target)" ([bool]$b.pause) } catch { Send-Json $ctx @{ error = "$($_.Exception.Message)" } 400; return }
      Start-Loop $dir $true $b
      Send-Json $ctx @{ ok = $true; started = $true; msg = $r.msg; archive = $r.archive }; return
    }
    '/api/final-review' {
      $dir = Resolve-Job "$($b.job)"
      if (-not $dir) { Send-Json $ctx @{ error = '작업 폴더를 찾지 못했습니다.' } 400; return }
      if ((Get-RunPid $dir) -ne 0) { Send-Json $ctx @{ error = '작업이 진행 중입니다.' } 400; return }
      if (-not (Test-Path -LiteralPath (Join-Path $dir '최종_지문과문항.md'))) { Send-Json $ctx @{ error = '아직 최종본이 없습니다. 문항이 승인된 뒤에 최종 검토를 할 수 있습니다.' } 400; return }
      $rf = Join-Path $dir '최종검토_기준.txt'; if (Test-Path -LiteralPath $rf) { Remove-Item -LiteralPath $rf -Force }
      Add-Log $dir '사용자가 최종 검토를 요청함'
      Start-Loop $dir $true $b
      Send-Json $ctx @{ ok = $true }; return
    }
    '/api/stop' {
      $dir = Resolve-Job "$($b.job)"
      if (-not $dir) { Send-Json $ctx @{ error = '작업 폴더를 찾지 못했습니다.' } 400; return }
      if ($b.now) { Stop-Now $dir }
      elseif ((Get-RunPid $dir) -ne 0) { New-Item -ItemType File -Force (Join-Path $dir 'STOP') | Out-Null; Add-Log $dir '정지 예약됨 — 지금 단계가 끝나면 멈춤' }
      Send-Json $ctx @{ ok = $true }; return
    }
    '/api/guide' {
      $key = "$($b.key)"; $area = "$($b.area)"
      if (-not $guides.Contains($key)) { Send-Json $ctx @{ error = '알 수 없는 지침입니다.' } 400; return }
      $text = "$($b.text)" -replace "`r`n", "`n"
      if (-not $text.Trim()) { Send-Json $ctx @{ error = '지침이 비어 있어 저장하지 않았습니다.' } 400; return }
      Initialize-GuideDefaults
      Backup-Guide $key $area
      Write-Utf8 (Join-Path $root (Get-GuideFile $key $area)) $text
      $miss = @($guides[$key].must | Where-Object { -not $text.Contains($_) })
      $o = Get-GuideInfo $key $area; $o.ok = $true
      if ($miss.Count) { $o.warn = "프로그램이 읽는 글귀(" + (($miss | ForEach-Object { "'$_'" }) -join ', ') + ")가 지침에서 빠졌습니다. 출력 형식이 바뀌면 루프가 결과를 못 읽을 수 있습니다." }
      Send-Json $ctx $o; return
    }
    '/api/guide-reset' {
      $key = "$($b.key)"; $area = "$($b.area)"
      if (-not $guides.Contains($key)) { Send-Json $ctx @{ error = '알 수 없는 지침입니다.' } 400; return }
      $file = Get-GuideFile $key $area; $def = Join-Path $guideDefault $file
      if (-not (Test-Path -LiteralPath $def)) { Send-Json $ctx @{ error = '기본값 파일이 없습니다.' } 400; return }
      Backup-Guide $key $area
      Copy-Item -LiteralPath $def -Destination (Join-Path $root $file) -Force
      $o = Get-GuideInfo $key $area; $o.ok = $true; $o.text = "$(Read-Shared (Join-Path $root $file))"
      Send-Json $ctx $o; return
    }
    '/api/open' {
      $dir = Resolve-Job "$($b.job)"; if (-not $dir) { $dir = $results }
      Start-Process explorer.exe "`"$dir`""
      Send-Json $ctx @{ ok = $true }; return
    }
    '/api/gichul-reload' {
      $src = "$($b.src)".Trim().Trim('"')
      if ($src) {
        if (-not (Test-Path -LiteralPath $src -PathType Container)) { Send-Json $ctx @{ error = "폴더를 찾지 못했습니다: $src" } 400; return }
        if (-not (Test-Path -LiteralPath $gichulDir)) { New-Item -ItemType Directory -Force $gichulDir | Out-Null }
        Write-Utf8 $gichulSrcFile $src
      } else { $src = Get-GichulSrc }
      $u = Update-Gichul $src $true
      if (-not $u.ok) { Send-Json $ctx @{ error = $u.error } 400; return }
      Send-Json $ctx @{ ok = $true; count = $u.result.count; problems = @($u.result.problems) }; return
    }
    '/api/proofread' {
      try { $id = Start-Proofread $b } catch { Send-Json $ctx @{ error = "$($_.Exception.Message)" } 400; return }
      Send-Json $ctx @{ ok = $true; id = $id; job = $(if (Resolve-Job "$($b.job)") { "$($b.job)" } else { '' }) }; return
    }
    '/api/chat' {
      $dir = Resolve-Job "$($b.job)"; $role = "$($b.role)"
      if (-not $dir -or -not $chatRoles.Contains($role)) { Send-Json $ctx @{ error = '대화할 작업을 찾지 못했습니다.' } 400; return }
      try { [void](Start-Chat $dir $role "$($b.text)" ([bool]$b.retry) $b) } catch { Send-Json $ctx @{ error = "$($_.Exception.Message)" } 400; return }
      Send-Json $ctx (Get-ChatView $dir $role); return
    }
    '/api/chat-end' {
      $dir = Resolve-Job "$($b.job)"; $role = "$($b.role)"
      if (-not $dir -or -not $chatRoles.Contains($role)) { Send-Json $ctx @{ error = '대화할 작업을 찾지 못했습니다.' } 400; return }
      try { $r = Stop-Chat $dir $role ([bool]$b.apply) $b } catch { Send-Json $ctx @{ error = "$($_.Exception.Message)" } 400; return }
      $r.ok = $true; Send-Json $ctx $r; return
    }
    '/api/proofread-local' {
      try { $id = Start-LocalProof $b } catch { Send-Json $ctx @{ error = "$($_.Exception.Message)" } 400; return }
      $job = $(if (Resolve-Job "$($b.job)") { "$($b.job)" } else { '' })
      $o = Get-Proofread $job $id; $o.ok = $true; $o.id = $id; $o.job = $job
      Send-Json $ctx $o; return
    }
    '/api/open-nara' {
      # 바른한글(나라 맞춤법 검사기)은 프로그램 접속을 막아 두었으므로(봇 확인) 기본 브라우저로 사이트만 연다
      Start-Process 'https://nara-speller.co.kr/speller/'
      Send-Json $ctx @{ ok = $true }; return
    }
    '/api/export' {
      $dir = Resolve-Job "$($b.job)"
      if (-not $dir) { Send-Json $ctx @{ error = '작업 폴더를 찾지 못했습니다.' } 400; return }
      $s = Get-ExportState $dir
      if ($s -and $s.state -eq 'running') { Send-Json $ctx @{ error = '이미 추출하는 중입니다.' } 400; return }
      if (-not ((Test-Path -LiteralPath (Join-Path $dir '최종_지문과문항.md')) -or (Test-Path -LiteralPath (Join-Path $dir '지문과문항.md')))) {
        Send-Json $ctx @{ error = '아직 문항이 없습니다. 문항 제작까지 끝난 뒤 추출해 주세요.' } 400; return
      }
      if ("$($b.kind)" -eq 'hs' -and -not ((Test-Path -LiteralPath (Join-Path $dir '최종_해설.md')) -or (Get-Versions $dir '해설v*-작성.md').Count)) {
        Send-Json $ctx @{ error = '아직 해설이 없습니다. 최종 검토 뒤 해설 작성(5단계)이 끝나면 추출할 수 있습니다.' } 400; return
      }
      try { Start-Export $dir $b } catch { Send-Json $ctx @{ error = "$($_.Exception.Message)" } 400; return }
      Send-Json $ctx @{ ok = $true }; return
    }
    '/api/template-del' {
      $name = "$($b.name)"; $kind = Get-TemplateKind "$($b.kind)"
      if ($name -eq 'OMEGA_독서' -or $name -eq '해설지') { Send-Json $ctx @{ error = '기본 양식은 지울 수 없습니다.' } 400; return }
      $d = Get-TemplateDir $name $kind
      if (-not $d) { Send-Json $ctx @{ error = '양식을 찾지 못했습니다.' } 404; return }
      Remove-Item -LiteralPath $d -Recurse -Force
      Send-Json $ctx @{ ok = $true }; return
    }
    '/api/export-open' {
      $dir = Resolve-Job "$($b.job)"
      if (-not $dir) { Send-Json $ctx @{ error = '작업 폴더를 찾지 못했습니다.' } 400; return }
      $out = Join-Path $dir '파일추출'
      $s = Get-ExportState $dir
      $target = switch ("$($b.what)") { 'hwp' { "$($s.hwp)" } 'pdf' { "$($s.pdf)" } default { $out } }
      # 이 작업의 파일추출 폴더 안 파일만 연다
      $full = $(try { [IO.Path]::GetFullPath($target) } catch { '' })
      if (-not $full -or -not $full.StartsWith([IO.Path]::GetFullPath($out), [StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path -LiteralPath $full)) {
        Send-Json $ctx @{ error = '파일을 찾지 못했습니다. 다시 추출해 주세요.' } 400; return
      }
      if ("$($b.what)" -eq 'folder') { Start-Process explorer.exe "`"$full`"" } else { Start-Process -FilePath $full }
      Send-Json $ctx @{ ok = $true }; return
    }
  }
  Send-Json $ctx @{ error = 'not found' } 404
}

function Invoke-Request($ctx) {
  $req = $ctx.Request
  if ($req.Url.Host -ne 'localhost' -and $req.Url.Host -ne '127.0.0.1') { Send-Json $ctx @{ error = 'host' } 403; return }
  $path = $req.Url.AbsolutePath
  if ($path.StartsWith('/api/')) { Invoke-Api $ctx; return }
  $file = $(if ($path -eq '/') { 'index.html' } else { $path.TrimStart('/') })
  if ($file -notmatch '^[\w.-]+$') { Send-Json $ctx @{ error = 'not found' } 404; return }
  $full = Join-Path $web $file
  if (-not (Test-Path -LiteralPath $full -PathType Leaf)) { Send-Json $ctx @{ error = 'not found' } 404; return }
  $ext = [IO.Path]::GetExtension($full).ToLower()
  Send-Bytes $ctx ([IO.File]::ReadAllBytes($full)) $(if ($mime.ContainsKey($ext)) { $mime[$ext] } else { 'application/octet-stream' })
}

Initialize-GuideDefaults
$listener = New-Object Net.HttpListener
$listener.Prefixes.Add("http://localhost:$Port/")
$listener.Start()
$lastHit = Get-Date
$task = $null
# 코드 바뀜 감시: 3초마다 server.ps1 수정 시각을 보고, 바뀐 뒤 3초 넘게 그대로이며 문법 오류가 없으면 다시 뜬다
$restart = $false; $nextCheck = Get-Date; $seenStamp = $codeStamp; $seenAt = Get-Date
function Test-CodeChanged {
  $now = Get-Date
  if ($now -lt $script:nextCheck) { return $false }
  $script:nextCheck = $now.AddSeconds(3)
  try { $t = (Get-Item -LiteralPath $selfPath).LastWriteTimeUtc.Ticks } catch { return $false }
  if ($t -eq $codeStamp) { return $false }
  if ($t -ne $script:seenStamp) { $script:seenStamp = $t; $script:seenAt = $now; return $false }
  if (($now - $script:seenAt).TotalSeconds -lt 3) { return $false }
  $errs = $null; $tok = $null
  [void][Management.Automation.Language.Parser]::ParseFile($selfPath, [ref]$tok, [ref]$errs)
  if ($errs -and $errs.Count) { $script:codeStamp = $t; return $false }   # 문법 오류면 옛 코드로 계속(다음 수정 때 다시 봄)
  return $true
}
try {
  while ($true) {
    if (-not $task) { $task = $listener.GetContextAsync() }
    if (-not $task.Wait(1000)) {
      if (((Get-Date) - $lastHit).TotalMinutes -ge $IdleMinutes) { break }
      if (Test-CodeChanged) { $restart = $true; break }
      continue
    }
    $ctx = $task.Result; $task = $null; $lastHit = Get-Date
    try { Invoke-Request $ctx }
    catch { Send-Json $ctx @{ error = "서버 오류: $($_.Exception.Message)" } 500 }
    if (Test-CodeChanged) { $restart = $true; break }
  }
} finally { $listener.Stop(); $listener.Close() }
if ($restart) {
  $a = '-NoProfile -ExecutionPolicy Bypass -STA -WindowStyle Hidden -File "{0}" -Port {1} -IdleMinutes {2}' -f $selfPath, $Port, $IdleMinutes
  Start-Process -FilePath powershell.exe -ArgumentList $a -WindowStyle Hidden
}
