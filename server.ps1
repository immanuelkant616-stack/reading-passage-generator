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
if (-not (Test-Path -LiteralPath $results)) { New-Item -ItemType Directory -Force $results | Out-Null }

$typeNames = @('자동', '주제 통합형 (가)·(나) — 6문항 세트', '단일 다관점 비교형 — 3~4문항 세트')
$models = @('', 'opus', 'sonnet', 'haiku')
$efforts = @('', 'low', 'medium', 'high', 'xhigh', 'max')
$phaseText = @{
  '구조설계' = '1단계 · 구조 v{0} 설계 중 (자료 탐색)'
  '구조설계분석' = '1단계 · 구조 v{0} 설계 중 (자료 탐색) · 지문 제작자는 샘플 구조 분석 중'
  '샘플분석' = '1단계 · 지문 제작자가 샘플 구조 분석 중'
  '구조검토' = '1단계 · 지문 제작자가 구조 v{0} 검토 중'
  '집필' = '2단계 · 지문 v{0} 집필 중'
  '검토' = '2단계 · 지문 v{0} 검토 중'
  '문항제작' = '3단계 · 문항 v{0} 제작 중'
  '블라인드풀이' = '3단계 · 문항 v{0} 블라인드 풀이 중'
  '문항검토' = '3단계 · 문항 v{0} 검토 중'
  '최종검토' = '4단계 · 최종 검토 v{0} 중 (구조·지문·문항·형식 총점검)'
  '세트검토' = '검토 모드 · 세트 v{0} 지문 검토 ‖ 문항 검토(블라인드 풀이 → 검토) 동시 진행 중'
  'AI지문수정' = '검토 모드 · AI가 피드백대로 지문 수정 중 → 세트 v{0}'
  'AI문항수정' = '검토 모드 · AI가 피드백대로 문항 수정 중 → 세트 v{0}'
  '해설작성' = '5단계 · 해설 v{0} 작성 중 (지문 해설·문단별 핵심·선지별 정답/오답 해설)'
  '해설검토' = '5단계 · 해설 v{0} 검토 중 (선지별 근거·판정 대조)'
}

# 화면에서 고칠 수 있는 지침 파일. must: 프로그램이 읽는 글귀(지우면 경고)
$guides = [ordered]@{
  sd = @{ file = '구조설계자.md'; title = '구조 설계 지침 (자료 탐색·구조 설계)'; must = @() }
  sr = @{ file = '집필자_구조검토.md'; title = '구조 검토 지침 (지문 제작자의 샘플 분석·수용/거부)'; must = @('작업 A', '작업 B', 'Status', 'ACCEPT', 'REJECT') }
  pw = @{ file = '집필자.md'; title = '지문 제작 지침'; must = @('### 2.') }
  pr = @{ file = '검토자.md'; title = '지문 검토 지침'; must = @('Status') }
  iw = @{ file = '문항제작자.md'; title = '문항 제작 지침'; must = @('### 2.', '정답 분포', '찾을 구절') }
  ir = @{ file = '문항검토자.md'; title = '문항 검토 지침'; must = @('Status') }
  solve = @{ file = '문항풀이자.md'; title = '블라인드 풀이 지침'; must = @() }
  fr = @{ file = '최종검토자.md'; title = '최종 검토 지침 (구조·지문·문항·형식 총점검)'; must = @('Status', '### 6.', '[지문]', '[문항]') }
  hw = @{ file = '해설작성자.md'; title = '해설 작성 지침 (회사 해설지 문체·구성)'; must = @('### 2.', '【분야】', '【세트 제목】', '【지문 해설】', '【문단별 핵심】', '【문항', '【출제 의도】', '【정답 해설】', '【오답 해설】') }
  hr = @{ file = '해설검토자.md'; title = '해설 검토 지침'; must = @('Status', 'Must-Fix') }
}
$guideBackup = Join-Path $root '지침백업'
$guideDefault = Join-Path $guideBackup '기본'
# 기출에서 고르기: 평가원 기출 폴더(인문·사회·과학)를 읽어 만든 목록 (기출색인.py)
$gichulDir = Join-Path $root '기출'
$gichulIndex = Join-Path $gichulDir '목록.json'
$gichulSigFile = Join-Path $gichulDir '목록.sig'
$gichulSrcFile = Join-Path $gichulDir '원본폴더.txt'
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
  if (-not (Test-Path -LiteralPath $src -PathType Container)) { return '' }
  $fs = @(Get-ChildItem -LiteralPath $src -Recurse -File | Where-Object { $_.Name -notlike '~$*' -and $_.Name -match '\.(docx|md)$' })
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
  $gap = 2; [void][int]::TryParse("$($b.gap)", [ref]$gap); $gap = [Math]::Max(0, [Math]::Min(12, $gap))
  $cover = ("$($b.cover)" -replace '["\r\n]', ' ').Trim()
  $out = Join-Path $dir '파일추출'
  if (-not (Test-Path -LiteralPath $out)) { New-Item -ItemType Directory -Force $out | Out-Null }
  $kind = $(if ("$($b.kind)" -eq 'hs') { 'hs' } else { 'q' })
  Write-Utf8 (Join-Path $out '상태.json') ((@{ state = 'running'; step = '시작하는 중'; pid = 0; kind = $kind; at = (Get-Date -Format 's') } | ConvertTo-Json -Compress))
  $list = @((Join-Path $root '파일추출.py'), '--job', $dir, '--start', "$start", '--gap', "$gap", '--kind', $kind)
  if ($cover) { $list += @('--cover', $cover) }
  $psi = New-Object Diagnostics.ProcessStartInfo $py.Exe, ($py.Pre + ' ' + (Format-PyArgs $list))
  $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
  [void][Diagnostics.Process]::Start($psi)
  Add-Log $dir "한글 파일 추출 시작 ($(if ($kind -eq 'hs') { 'OMEGA 국어 해설지 양식' } else { 'OMEGA 독서 문제지 양식' }), $start 번부터)"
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
# '### n.' 구역의 내용을 바꾼다 (없으면 $null)
function Set-Section([string]$text, [string]$num, [string]$body) {
  $rx = New-Object Text.RegularExpressions.Regex ("(?s)(###\s*$num\.[^\r\n]*\r?\n)(.*?)(?=\r?\n###\s*\d+\.|\z)")
  $m = $rx.Match($text); if (-not $m.Success) { return $null }
  return $text.Substring(0, $m.Groups[2].Index) + $body + "`n" + $text.Substring($m.Groups[2].Index + $m.Groups[2].Length)
}
function Get-AnswerLine([string]$itemOut) {
  $m = [regex]::Match((Get-Section $itemOut '1'), '(?m)정답 분포\**\s*[:：]\s*\**\s*(.+)$')
  if ($m.Success) { return $m.Groups[1].Value.Trim() } else { return '' }
}
function Get-ItemTotal([string]$items) { @((Get-Norm $items) -split "`n" | Where-Object { $_ -match '^\s*\**\s*\d{1,2}\s*[.．]\s*\S' -and $_ -match '[?？]' }).Count }
function Get-LatestFile([string]$dir, [string]$filter) { Get-ChildItem -LiteralPath $dir -Filter $filter -File | Sort-Object Name | Select-Object -Last 1 }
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
  foreach ($sfx in '-지문검토', '-문항검토', '-풀이') {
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
  $m = [regex]::Match("$text", "(?s)###\s*$num\.[^\r\n]*\r?\n(.*?)(?=\r?\n###\s*\d+\.|\z)")
  if ($m.Success) { return $m.Groups[1].Value.Trim() } else { return "$text" }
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
function Get-Jobs {
  $out = New-Object Collections.ArrayList
  foreach ($d in @(Get-ChildItem -LiteralPath $results -Directory | Sort-Object Name -Descending)) {
    $m = [regex]::Match($d.Name, '^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})\d{2}_(.*)$')
    $label = $(if ($m.Success) { "$($m.Groups[2].Value)-$($m.Groups[3].Value) $($m.Groups[4].Value):$($m.Groups[5].Value) · $($m.Groups[6].Value.Trim(""' "))" } else { $d.Name })
    $status = '멈춤'
    $run = (Get-RunPid $d.FullName) -ne 0
    if ($run) { $status = '진행 중' }
    elseif (Test-Path -LiteralPath (Join-Path $d.FullName '최종_지문과문항.md')) { $status = $(if (Test-FinalStale $d.FullName) { '최종 검토 전' } elseif (Test-HsStale $d.FullName) { '해설 전' } else { '완료' }) }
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
  $sPhase = @('구조설계', '구조설계분석', '샘플분석', '구조검토') -contains $st.phase

  # 상태 문구
  $kind = 'idle'; $text = '대기 중'
  if ($phaseText.ContainsKey($st.phase)) {
    if ($running) { $kind = 'run'; $text = ($phaseText[$st.phase] -f $st.cur) + '…' }
    else { $kind = 'warn'; $text = '멈춤 — 작업이 중간에 끊겼습니다. [이어서 하기]로 계속할 수 있습니다.' }
  } elseif ($st.phase -eq '준비') { $kind = $(if ($running) { 'run' } else { 'warn' }); $text = $(if ($running) { '준비 중…' } else { '멈춤 — 시작 직후 끊겼습니다. [이어서 하기]로 계속할 수 있습니다.' }) }
  elseif ($st.phase -eq '종료') { $kind = 'stop'; $text = "멈춤 — $($st.cur)" }
  $frOk = $final -and -not (Test-FinalStale $dir)
  $hsPend = $frOk -and (Test-HsStale $dir)
  if ($final -and -not $running) {
    if ($frOk -and -not $hsPend) { $kind = 'done' }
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
  $hsOk = $frOk -and -not $hsPend -and (Test-Path -LiteralPath (Join-Path $dir '최종_해설.md'))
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
    $sd = $(if ($running -and $sPhase) { '(구조 설계자가 소재 자료를 탐색하며 구조 v1을 짜는 중입니다…)' } elseif ($sLegacy) { '(이 작업은 구조 설계 단계가 생기기 전에 시작되어 구조 설계가 없습니다)' } else { '(아직 구조 설계가 없습니다)' })
    $sr = $(if ($sLegacy) { '(구조 설계가 없는 이전 작업입니다)' } else { '(아직 구조 검토가 없습니다)' })
  }
  $sa = "$(Read-Shared (Join-Path $dir '샘플구조분석.md'))"
  $sItems = "$(Read-Shared (Join-Path $dir '샘플_문항.md'))"
  if ($sa -and $sItems) {
    $n = @($sItems -split "`r?`n" | Where-Object { $_ -match '^\s*\d{1,2}\s*[.．]\s*\S' -and $_ -match '[?？]' }).Count
    $sa = "※ 샘플에 함께 들어 있던 문항 $($n)개는 떼어 내고 지문만 분석했습니다. 떼어 낸 문항은 3단계 문항 제작부터 참고합니다 (결과 폴더의 샘플_문항.md).`n`n" + $sa
  }
  if (-not $sa) {
    $smp = "$(Read-Shared (Join-Path $dir '샘플.md'))"
    $sa = $(if ($running -and @('구조설계분석', '샘플분석') -contains $st.phase) { '(지문 제작자가 샘플 구조를 분석하는 중입니다… 이 분석이 구조를 수용·거부하는 기준이 됩니다)' } elseif ($sLegacy) { '(구조 설계가 없는 이전 작업입니다)' } elseif (-not $smp.Trim()) { '(샘플이 없어 분석하지 않았습니다. 구조는 평가원 기출의 일반 구조를 기준으로 검토합니다)' } else { '(아직 샘플 구조 분석이 없습니다)' })
  }

  # 지문 제작·검토
  $pv = Pick $pvs $wantP; $pw = ''; $pr = ''
  if ($pv) {
    $nn = '{0:D2}' -f $pv
    $pw = "$(Read-Shared (Join-Path $dir "v$nn-집필.md"))"
    $pr = "$(Read-Shared (Join-Path $dir "v$nn-검토.md"))"
    if (-not $pr) { $pr = $(if ($running -and $st.phase -eq '검토' -and $st.cur -eq "$pv") { "(지문 v$pv 검토 중입니다…)" } else { "(지문 v$pv 은 아직 검토 전입니다)" }) }
  } else {
    $pw = $(if ($running -and $st.phase -eq '집필') { '(지문 v1을 쓰는 중입니다…)' } elseif (-not $sOk -and -not $sLegacy) { '(구조 설계를 지문 제작자가 수용하면 지문 집필이 시작됩니다)' } else { '(아직 지문이 없습니다)' })
    $pr = '(아직 검토 의견이 없습니다)'
  }

  # 문항 제작·검토(+블라인드 풀이)
  $iv = Pick $ivs $wantI; $iw = ''; $ir = ''; $solve = ''
  if ($iv) {
    $nn = '{0:D2}' -f $iv
    $iw = "$(Read-Shared (Join-Path $dir "문항v$nn-제작.md"))"
    $ir = "$(Read-Shared (Join-Path $dir "문항v$nn-검토.md"))"
    $solve = "$(Read-Shared (Join-Path $dir "문항v$nn-풀이.md"))"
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
  if ($final -and -not $frOk) { $resume = 7 }
  elseif ($hsPend) { $resume = 8; if ($hvs.Count -and -not (& $has ('해설v{0:D2}-검토.md' -f $hvs[-1]))) { $resume = 9 } }

  # 검토 모드: 지문·문항 탭에 세트별 검토·AI 수정 결과를 보여 준다
  $rm = Test-ReviewMode $dir; $decide = ''; $setV = 0; $rmInfo = $null
  if ($rm) {
    $ks = Get-SetVersions $dir; $setV = $(if ($ks.Count) { $ks[-1] } else { 0 })
    $pvs = $ks; $ivs = $ks; $sLegacy = $false
    $sd = '(검토 모드 — 사용자가 가져온 지문·문항을 검토하므로 구조 설계 단계가 없습니다)'; $sr = $sd; $sa = $sd
    $pv = Pick $ks $wantP; $iv = Pick $ks $wantI
    $none = { param($k) "(세트 v$k 은 사용자가 넣거나 직접 고친 판이라 AI 수정 기록이 없습니다)" }
    if ($pv) {
      $pw = "$(Read-Shared (Get-SetPath $dir $pv '-지문수정'))"; if (-not $pw) { $pw = & $none $pv }
      $pr = "$(Read-Shared (Get-SetPath $dir $pv '-지문검토'))"
      if (-not $pr) { $pr = $(if ($running -and $st.phase -eq '세트검토' -and $st.cur -eq "$pv") { "(세트 v$pv 지문 검토 중입니다… 문항 검토와 동시에 진행합니다)" } else { "(세트 v$pv 은 아직 지문 검토 전입니다)" }) }
    }
    if ($iv) {
      $iw = "$(Read-Shared (Get-SetPath $dir $iv '-문항수정'))"; if (-not $iw) { $iw = & $none $iv }
      $ir = "$(Read-Shared (Get-SetPath $dir $iv '-문항검토'))"; $solve = "$(Read-Shared (Get-SetPath $dir $iv '-풀이'))"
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
          $text = "세트 v$setV 검토 완료 — 지문 $(Or-Dash $rmInfo.pVerdict)$(if ($rmInfo.hasItems) { " · 문항 $(Or-Dash $rmInfo.iVerdict)" }). 피드백을 보고 [직접 수정] · [AI에게 수정 맡기기] · [이대로 확정] 중에서 고르세요."
        } elseif (-not $reviewed -and $st.phase -ne '준비' -and $st.phase -notlike '*수정' -and $kind -ne 'warn') {
          $decide = 'unreviewed'; $kind = 'decide'
          $text = "세트 v$setV 은 아직 검토 전입니다. [검토 시작]을 누르거나 [이대로 확정]할 수 있습니다." + $(if ($st.phase -eq '종료' -and $st.cur -like '오류*') { " (직전 오류: $($st.cur))" } else { '' })
        }
      }
    }
  }

  return @{
    job = (Split-Path $dir -Leaf); running = $running; stopRequested = $stopReq; resume = $resume
    phase = $st.phase; cur = $st.cur; statusKind = $kind; statusText = $text
    elapsed = $(if ($running -and $st.since) { Format-Elapsed $st.since } else { '' })
    svs = $svs; pvs = $pvs; ivs = $ivs; sv = $sv; pv = $pv; iv = $iv; sApproved = $sOk; sLegacy = $sLegacy; pApproved = $pOk; final = $final; frOk = $frOk; frs = $frs; fr = $fr; userEdits = $ue
    hvs = $hvs; hv = $hv; hw = $hw; hr = $hr; hsOk = $hsOk; hsPending = $hsPend; hasHs = ((Test-Path -LiteralPath (Join-Path $dir '최종_해설.md')) -or $hvs.Count -gt 0)
    editStage = (Get-EditStage $dir); editPaused = (Test-Path -LiteralPath (Join-Path $dir 'EDIT_PAUSED'))
    reviewMode = $rm; decide = $decide; rm = $rmInfo
    view = "$view"; sd = $sd; sr = $sr; sa = $sa; pw = $pw; pr = $pr; iw = $iw; ir = $ir; solve = $solve
    canExport = ($final -or (Test-Path -LiteralPath (Join-Path $dir '지문과문항.md'))); exp = (Get-ExportState $dir)
    log = "$(Read-Shared (Join-Path $dir '진행기록.log'))"
  }
}

# ── 작업 시작·멈춤 ─────────────────────────────────────────
function Save-Inputs([string]$dir, $b) {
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
  return @{
    topic = "$(Read-Shared (Join-Path $dir '소재.md'))"; sample = "$(Read-Shared (Join-Path $dir '샘플.md'))"
    req = "$(Read-Shared (Join-Path $dir '필수요구사항.md'))"
    type = $(if ($ty -like '주제*') { 1 } elseif ($ty -like '단일*') { 2 } else { 0 })
  }
}
function Start-Loop([string]$dir, [bool]$cont, $b) {
  $max = 5; [void][int]::TryParse("$($b.maxRounds)", [ref]$max); $max = [math]::Max(0, [math]::Min(99, $max))
  $model = "$($b.model)"; if ($models -notcontains $model) { $model = '' }
  $stop = Join-Path $dir 'STOP'; if (Test-Path -LiteralPath $stop) { Remove-Item -LiteralPath $stop -Force }
  $a = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -RunDir "{1}" -MaxRounds {2}' -f (Join-Path $root 'loop.ps1'), $dir, $max
  if ($model) { $a += " -Model $model" }
  $effort = "$($b.effort)"; if ($efforts -notcontains $effort) { $effort = '' }
  if ($effort) { $a += " -Effort $effort" }
  if ($cont) { $a += ' -Continue' }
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
  foreach ($k in $guides.Keys) {
    $src = Join-Path $root $guides[$k].file; $dst = Join-Path $guideDefault $guides[$k].file
    if ((Test-Path -LiteralPath $src) -and -not (Test-Path -LiteralPath $dst)) { Copy-Item -LiteralPath $src -Destination $dst }
  }
}
function Get-GuideInfo([string]$key) {
  $g = $guides[$key]; $p = Join-Path $root $g.file
  $mod = $(if (Test-Path -LiteralPath $p) { (Get-Item -LiteralPath $p).LastWriteTime.ToString('MM-dd HH:mm') } else { '' })
  return @{ key = $key; file = $g.file; title = $g.title; modified = $mod; hasDefault = (Test-Path -LiteralPath (Join-Path $guideDefault $g.file)) }
}
function Backup-Guide([string]$key) {
  $g = $guides[$key]; $p = Join-Path $root $g.file
  if (-not (Test-Path -LiteralPath $p)) { return }
  if (-not (Test-Path -LiteralPath $guideBackup)) { New-Item -ItemType Directory -Force $guideBackup | Out-Null }
  $name = [IO.Path]::GetFileNameWithoutExtension($g.file) + '_' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.md'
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
      '/api/hello' { Send-Json $ctx @{ ok = $true; app = 'dokseo'; pid = $PID; code = "$codeStamp"; review = $true }; return }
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
      '/api/guides' { Send-Json $ctx @{ guides = @($guides.Keys | ForEach-Object { Get-GuideInfo $_ }) }; return }
      '/api/guide' {
        $key = "$($q['key'])"
        if (-not $guides.Contains($key)) { Send-Json $ctx @{ error = '알 수 없는 지침입니다.' } 404; return }
        $o = Get-GuideInfo $key
        $o.text = "$(Read-Shared (Join-Path $root $guides[$key].file))"
        Send-Json $ctx $o; return
      }
    }
    Send-Json $ctx @{ error = 'not found' } 404; return
  }
  if ($req.HttpMethod -ne 'POST') { Send-Json $ctx @{ error = 'method' } 405; return }
  # 다른 웹 페이지가 몰래 버튼을 누르지 못하게, 이 화면만 붙이는 머리글을 확인한다
  if ($req.Headers['X-Dokseo'] -ne '1') { Send-Json $ctx @{ error = 'forbidden' } 403; return }
  $b = Read-Body $req
  switch ($path) {
    '/api/start' {
      $topic = "$($b.topic)".Trim()
      $setP = $(if ($b.set) { Get-Norm $b.set.passage } else { '' })
      if (-not $topic -and -not $setP) { Send-Json $ctx @{ error = '① 소재를 먼저 입력해 주세요. (검토할 지문·문항을 넣었다면 소재 없이 시작할 수 있습니다)' } 400; return }
      $first = $(if ($topic) { ($topic -split "`r?`n")[0] } else { '검토_' + (($setP -split "`n" | Where-Object { $_.Trim() -and $_.Trim() -notmatch '^[\(\[]\s*[가-힣]\s*[\)\]]$' } | Select-Object -First 1) -replace '[㉠-㉻ⓐ-ⓩⒶ-Ⓩ<>\[\]/]', '') })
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
      if ((Test-ReviewMode $dir) -and -not (Test-Path -LiteralPath (Join-Path $dir '최종_지문과문항.md')) -and -not $reqChanged) {
        $ks = Get-SetVersions $dir
        if ($ks.Count -and (Test-SetReviewed $dir $ks[-1]) -and -not (Test-Path -LiteralPath (Join-Path $dir 'AI수정요청.txt'))) {
          Send-Json $ctx @{ decide = "세트 v$($ks[-1]) 검토가 끝났습니다. 다음에 할 일을 고르세요.`n`n• 직접 수정: 피드백과 수정 제안본을 보며 내가 고칩니다. 저장하면 다시 검토합니다.`n• AI에게 수정 맡기기: 지문 제작자·문항 제작자가 피드백대로 고친 세트 v$($ks[-1] + 1)을 만들고, 다시 검토한 뒤 멈춥니다.`n• 이대로 확정: 세트 v$($ks[-1])을 최종본으로 정합니다(이후 자유 수정·최종 검토 가능)." }; return
        }
      }
      $force = [bool]$b.force
      if ("$($b.reopen)" -eq 'passage' -and $passageApproved) { Reopen-Passage $dir; $force = $true }
      elseif ("$($b.reopen)" -eq 'items') { $force = $true }
      $ep = Join-Path $dir 'EDIT_PAUSED'; if (Test-Path -LiteralPath $ep) { Remove-Item -LiteralPath $ep -Force }
      $hsOnly = (Test-HsStale $dir) -and -not $reqChanged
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
      } elseif ($stage -eq 'items') {
        $vp = Get-ViewParts "$(Read-Shared (Join-Path $dir '지문과문항.md'))"
        $o.passage = $(if ($vp.passage) { $vp.passage } else { Get-Section "$(Read-Shared (Join-Path $dir '최종지문_원본.md'))" '2' })
        $li = Get-LatestFile $dir '문항v*-제작.md'
        if ($li) { $raw = "$(Read-Shared $li.FullName)"; $o.items = (Get-Section $raw '2') -replace '(?m)^```.*$', ''; $o.items = $o.items.Trim(); $o.answers = Get-AnswerLine $raw; $o.src = "승인된 지문 · 문항 $(($li.BaseName -split '-')[0])" } else { $o.src = '승인된 지문 (문항은 아직 없음)' }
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
      $ep = Join-Path $dir 'EDIT_PAUSED'; $wasPaused = Test-Path -LiteralPath $ep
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
      $key = "$($b.key)"
      if (-not $guides.Contains($key)) { Send-Json $ctx @{ error = '알 수 없는 지침입니다.' } 400; return }
      $text = "$($b.text)" -replace "`r`n", "`n"
      if (-not $text.Trim()) { Send-Json $ctx @{ error = '지침이 비어 있어 저장하지 않았습니다.' } 400; return }
      Initialize-GuideDefaults
      Backup-Guide $key
      Write-Utf8 (Join-Path $root $guides[$key].file) $text
      $miss = @($guides[$key].must | Where-Object { -not $text.Contains($_) })
      $o = Get-GuideInfo $key; $o.ok = $true
      if ($miss.Count) { $o.warn = "프로그램이 읽는 글귀(" + (($miss | ForEach-Object { "'$_'" }) -join ', ') + ")가 지침에서 빠졌습니다. 출력 형식이 바뀌면 루프가 결과를 못 읽을 수 있습니다." }
      Send-Json $ctx $o; return
    }
    '/api/guide-reset' {
      $key = "$($b.key)"
      if (-not $guides.Contains($key)) { Send-Json $ctx @{ error = '알 수 없는 지침입니다.' } 400; return }
      $def = Join-Path $guideDefault $guides[$key].file
      if (-not (Test-Path -LiteralPath $def)) { Send-Json $ctx @{ error = '기본값 파일이 없습니다.' } 400; return }
      Backup-Guide $key
      Copy-Item -LiteralPath $def -Destination (Join-Path $root $guides[$key].file) -Force
      $o = Get-GuideInfo $key; $o.ok = $true; $o.text = "$(Read-Shared (Join-Path $root $guides[$key].file))"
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
      Start-Export $dir $b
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
