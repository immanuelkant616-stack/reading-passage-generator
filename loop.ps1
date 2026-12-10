# 독서 지문 제작기 루프 (화면 ui.ps1이 실행한다. 직접 실행도 가능)
#   .\loop.ps1 -RunDir <작업 폴더> [-MaxRounds 5] [-Model opus] [-Effort low|medium|high|xhigh|max]
#   작업 폴더에는 소재.md, 샘플.md, 유형.txt가 있어야 한다.
#   1단계 구조: 구조설계자(a, 자료 탐색) ⇄ 집필자(b, 샘플 구조 분석 후 수용·거부), ACCEPT 나면 2단계로
#   2단계 지문: 집필자 ↔ 검토자, APPROVE 나면 3단계로
#   3단계 문항: 문항제작자 → 블라인드 풀이자 → 문항검토자, APPROVE 나면 4단계로
#   4단계 최종 검토: 최종검토자가 구조·지문·문항 기준과 형식(오타·비문)을 총점검, 형식 교정은 최종본에 바로 반영
#   사용자 직접 수정(화면): 사용자수정.md에 남고, 제작자·검토자에게 '유지할 사용자 수정'으로 넘어간다.
#   최종본이 마지막 최종 검토 뒤에 바뀌었으면(사용자 수정) 3단계를 건너뛰고 최종 검토만 한다.
#   검토 모드(검토모드.txt): 사용자가 가져온 세트(세트vNN.md)를 지문 검토 ‖ (블라인드 풀이 → 문항 검토)로 동시에 검토하고 멈춘다.
#     사용자가 'AI에게 수정 맡기기'(AI수정요청.txt)를 고르면 집필자·문항제작자가 피드백대로 고쳐 다음 세트를 만들고 다시 검토한 뒤 멈춘다.
#   어디까지 했는지는 작업 폴더의 파일로 판단하므로, 다시 실행하면 이어서 한다.
#   멈춤: 작업 폴더에 STOP 파일 → 진행 중인 단계를 마치고 멈춤
param(
  [Parameter(Mandatory = $true)][string]$RunDir,
  [switch]$Continue,
  [int]$MaxRounds = 5,
  [string]$Model = '',
  [string]$Effort = ''
)

$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding $false
$root = $PSScriptRoot
$stopFile = Join-Path $RunDir 'STOP'
$logFile = Join-Path $RunDir '진행기록.log'
$stateFile = Join-Path $RunDir '상태.txt'
$viewFile = Join-Path $RunDir '지문과문항.md'

function Get-RunPath([string]$name) { Join-Path $RunDir $name }
function Get-RolePath([string]$name) { Join-Path $root $name }
function Read-Utf8([string]$p) { if (Test-Path -LiteralPath $p) { [IO.File]::ReadAllText($p, $utf8) } else { '' } }
function Write-Utf8([string]$p, [string]$t) { [IO.File]::WriteAllText($p, $t, $utf8) }
function Write-Log([string]$m) { [IO.File]::AppendAllText($logFile, "[$(Get-Date -Format 'HH:mm:ss')] $m`r`n", $utf8) }
function Set-State([string]$s) { Write-Utf8 $stateFile "$s|$(Get-Date -Format o)" }
function Test-Stop { if (Test-Path -LiteralPath $stopFile) { Remove-Item -LiteralPath $stopFile -Force; return $true }; return $false }
function Stop-Run([string]$reason, [string]$logMsg) { Write-Log $logMsg; Set-State "종료|$reason" }
function NN([int]$n) { '{0:D2}' -f $n }
function Or-None([string]$t, [string]$none) { if ($t) { $t } else { $none } }

$claude = (Get-Command claude -ErrorAction SilentlyContinue).Source
if (-not $claude) { $claude = Join-Path $env:USERPROFILE '.local\bin\claude.exe' }

$webTools = 'WebSearch,WebFetch'

# claude 호출을 시작만 한다(기다리지 않음). 두 에이전트를 동시에 돌릴 때 쓴다.
#   $tools: '' = 도구 없음, 'WebSearch,WebFetch' = 자료 탐색 허용
function Start-Agent([string]$roleFile, [string]$inputText, [string]$tools = '') {
  $a = @('-p', '시스템 지시에 따라 아래 자료로 작업하라.', '--system-prompt-file', $roleFile)
  if ($tools) { $a += @('--tools', $tools, '--allowedTools', $tools) } else { $a += '--tools=' }
  $a += @('--strict-mcp-config', '--no-session-persistence')
  if ($Model) { $a += @('--model', $Model) }
  if ($Effort) { $a += @('--effort', $Effort) }
  $psi = New-Object Diagnostics.ProcessStartInfo $claude
  $psi.Arguments = ($a | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join ' '
  $psi.UseShellExecute = $false
  $psi.CreateNoWindow = $true
  $psi.RedirectStandardInput = $true
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.StandardOutputEncoding = $utf8
  $psi.StandardErrorEncoding = $utf8
  $psi.WorkingDirectory = $RunDir
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $p = [Diagnostics.Process]::Start($psi)
  $errTask = $p.StandardError.ReadToEndAsync()
  # PowerShell 5.1 파이프는 한글을 깨뜨리므로 표준 입력에 UTF-8로 직접 쓴다.
  $w = New-Object IO.StreamWriter($p.StandardInput.BaseStream, $utf8)
  $w.Write($inputText); $w.Close()
  return @{ P = $p; Out = $p.StandardOutput.ReadToEndAsync(); Err = $errTask; Sw = $sw }
}

function Wait-Agent($job) {
  $out = $job.Out.Result
  $job.P.WaitForExit(); $job.Sw.Stop()
  if ($job.P.ExitCode -ne 0 -or -not $out.Trim()) {
    throw "claude 호출 실패 (종료 코드 $($job.P.ExitCode)): $($out.Trim()) $($job.Err.Result.Trim())"
  }
  return @{ Text = $out.Trim(); Sec = [int]$job.Sw.Elapsed.TotalSeconds }
}

function Invoke-Agent([string]$roleFile, [string]$inputText, [string]$tools = '') {
  return Wait-Agent (Start-Agent $roleFile $inputText $tools)
}

# '### n.' 제목 아래 구역을 꺼낸다 (다음 '### 숫자.' 제목 전까지)
function Get-Section([string]$text, [string]$num) {
  $m = [regex]::Match($text, "(?s)###\s*$num\.[^\r\n]*\r?\n(.*?)(?=\r?\n###\s*\d+\.|\z)")
  if ($m.Success) { return ($m.Groups[1].Value -replace '(?m)^```.*$', '').Trim() } else { return '' }
}

# 지문 본문의 실제 글자 수: 공백 포함, 줄바꿈 제외
function Measure-Body([string]$body) {
  if (-not $body) { return '측정 불가(### 2. 지문 본문 구역을 찾지 못함)' }
  $count = { param($s) (($s -replace '[\r\n]', '').Trim()).Length }
  $k = [regex]::Match($body, '(?m)^\s*\(나\)')
  if ($k.Success) {
    $ga = ($body.Substring(0, $k.Index).Trim()) -replace '^\(가\)\s*', ''
    $na = ($body.Substring($k.Index).Trim()) -replace '^\(나\)\s*', ''
    $g = & $count $ga; $n = & $count $na
    return ('전체 {0:N0}자 ((가) {1:N0}자 / (나) {2:N0}자)' -f ($g + $n), $g, $n)
  }
  $paras = @($body -split '\r?\n\s*\r?\n' | Where-Object { $_.Trim() }).Count
  return ('전체 {0:N0}자, {1}문단' -f (& $count $body), $paras)
}

# 문단 구성 실측: 문단별 글자 수·문장 수와 첫머리 (샘플 구조 대조용)
#   문단은 빈 줄로 나누고, 빈 줄이 없으면 줄바꿈으로 나눈다. (가)·(나) 머리는 따로 표시한다.
function Get-ParaProfile([string]$text) {
  if (-not $text -or -not $text.Trim()) { return '(없음)' }
  $t = ($text -replace "`r`n", "`n").Trim()
  $blocks = if ($t -match "\n\s*\n") { $t -split "\n\s*\n" } else { $t -split "\n" }
  $rows = @(); $total = 0; $sents = 0; $label = ''; $i = 0
  # '■ 샘플 지문 — …' 머리(기출에서 고르기)는 문단으로 세지 않는다. 샘플 지문이 여럿이면 [샘플 n]을 붙인다
  $heads = @($blocks | Where-Object { $_.Trim() -match '^■\s*샘플 지문' }).Count
  $sn = 0; $pre = ''
  foreach ($b in $blocks) {
    $b = $b.Trim(); if (-not $b) { continue }
    if ($b -match '^■') {
      $first = ($b -split "\n")[0]
      if ($first -match '^■\s*샘플 지문') { $sn++; $pre = $(if ($heads -gt 1) { "[샘플 $sn] " } else { '' }); $label = ''; $i = 0 }
      $b = ($b -split "\n" | Select-Object -Skip 1) -join "`n"; $b = $b.Trim(); if (-not $b) { continue }
    }
    $m = [regex]::Match($b, '^\((가|나|다)\)\s*')
    if ($m.Success) { $label = "($($m.Groups[1].Value)) "; $i = 0; $b = $b.Substring($m.Length).Trim(); if (-not $b) { continue } }
    $flat = ($b -replace '\s*\n\s*', ' ').Trim()
    $len = $flat.Length
    $sc = [regex]::Matches($flat, '[.?!]["''\u201D\u2019\u300D\u300F)]*(?=\s|$)').Count; if ($sc -lt 1) { $sc = 1 }
    $i++; $total += $len; $sents += $sc
    $head = $flat.Substring(0, [Math]::Min(18, $flat.Length))
    $rows += ('- {0}{1}{2}문단: {3:N0}자, 문장 {4}개 — 「{5}…」' -f $pre, $label, $i, $len, $sc, $head)
  }
  $avg = if ($sents) { [int]($total / $sents) } else { 0 }
  return ("전체 {0:N0}자 · {1}문단 · 문장 {2}개(문장당 평균 {3}자)`n" -f $total, $rows.Count, $sents, $avg) + ($rows -join "`n")
}

function Get-Verdict([string]$review) {
  if ($review -match '(?i)Status\W{0,8}APPROVE') { return 'APPROVE' }
  if ($review -match '(?i)Status\W{0,8}REVISE') { return 'REVISE' }
  return '판정 불명'
}

# 샘플을 지문과 문항으로 나눈다.
#   문항 시작 = '1. 윗글…?'처럼 번호로 시작하고, 물음표가 있거나 몇 줄 안에 ① 선지가 오는 첫 줄
#   지문 앞뒤의 '[16~20] 다음 글을 읽고 물음에 답하시오.' 같은 머리 줄은 지문에서 뺀다.
function Split-Sample([string]$text) {
  $lines = @(("$text" -replace "`r`n", "`n") -split "`n")
  $start = -1
  for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -notmatch '^\s*\d{1,2}\s*[.．]\s*\S') { continue }
    $ok = $lines[$i] -match '[?？]'
    if (-not $ok) {
      for ($k = $i + 1; $k -lt [Math]::Min($lines.Count, $i + 10); $k++) { if ($lines[$k] -match '^\s*①') { $ok = $true; break } }
    }
    if ($ok) { $start = $i; break }
  }
  # 첫 문항 바로 위의 '■ 샘플 문항 — …' 머리(기출에서 고르기)는 문항 쪽에 붙인다
  if ($start -gt 0) {
    $k = $start - 1; while ($k -ge 0 -and -not $lines[$k].Trim()) { $k-- }
    if ($k -ge 0 -and $lines[$k] -match '^\s*■\s*샘플 문항') { $start = $k }
  }
  $pLines = @(); $items = ''
  if ($start -lt 0) { $pLines = $lines }
  else {
    if ($start -gt 0) { $pLines = $lines[0..($start - 1)] }
    $items = ($lines[$start..($lines.Count - 1)] -join "`n").Trim()
  }
  $pLines = @($pLines | Where-Object { $_ -notmatch '^\s*\[\s*\d{1,2}\s*[~∼～\-–]\s*\d{1,2}\s*\]' -and $_ -notmatch '^\s*■\s*샘플 문항' })
  $count = @($items -split "`n" | Where-Object { $_ -match '^\s*\d{1,2}\s*[.．]\s*\S' -and $_ -match '[?？]' }).Count
  return @{ Passage = ($pLines -join "`n").Trim(); Items = $items; Count = $count }
}

function Get-StructVerdict([string]$review) {
  if ($review -match '(?i)Status\W{0,8}ACCEPT') { return 'ACCEPT' }
  if ($review -match '(?i)Status\W{0,8}REJECT') { return 'REJECT' }
  return '판정 불명'
}
# 구조 검토의 '### 3. 거부 사유' 번호 목록 수
function Get-ReasonCount([string]$review) { ([regex]::Matches((Get-Section $review '3'), '(?m)^\s*\d+\.')).Count }
# 샘플 구조 분석의 필수 조건(S1, S2 …) 수
function Get-ConditionCount([string]$analysis) { @([regex]::Matches((Get-Section $analysis '4'), '\bS\d+\b') | ForEach-Object { $_.Value } | Select-Object -Unique).Count }
# 자료 노트 출처 목록([1] …) 수
function Get-SourceCount([string]$design) { @([regex]::Matches($design, '(?m)^\s*[-*]?\s*[`*]*\[(\d+)\][^\r\n]*(https?://|—)') | ForEach-Object { $_.Groups[1].Value } | Select-Object -Unique).Count }

function Get-MustFixCount([string]$review) {
  $m = [regex]::Match($review, '(?s)###\s*\d+\.\s*Must-Fix[^\r\n]*\r?\n(.*?)(?=\r?\n###\s*\d+\.|\z)')
  if (-not $m.Success) { return '?' }
  return ([regex]::Matches($m.Groups[1].Value, '(?m)^\s*\d+\.')).Count
}

function Get-ItemCount([string]$itemOut) {
  @((Get-Section $itemOut '2') -split "`n" | Where-Object { $_ -match '^\s*\**\s*\d{1,2}\s*[.．]\s*\S' -and $_ -match '[?？]' }).Count
}

function Get-Answers([string]$itemOut) {
  $m = [regex]::Match((Get-Section $itemOut '1'), '(?m)정답 분포\**\s*[:：]\s*\**\s*(.+)$')
  if ($m.Success) { return $m.Groups[1].Value.Trim() } else { return '' }
}

# 문항 출제자의 '지문 표지 추가 제안'을 지문에 반영한다.
#   형식: - ⓐ | 찾을 구절: 「…」 | 표지 대상: 「…」
function Apply-Markers([string]$passage, [string]$itemOut) {
  $sec = Get-Section $itemOut '1'
  $ms = [regex]::Matches($sec, '([ⓐ-ⓩ㉠-㉯])\s*\|\s*찾을\s*구절\s*[:：]\s*「([^」]+)」\s*\|\s*표지\s*대상\s*[:：]\s*「([^」]+)」')
  $p = $passage; $log = @()
  foreach ($m in $ms) {
    $mk = $m.Groups[1].Value; $phrase = $m.Groups[2].Value; $target = $m.Groups[3].Value
    if ($p.Contains("$mk<")) { $log += "${mk}: 이미 지문에 있음(건너뜀)"; continue }
    $i = $p.IndexOf($phrase)
    if ($i -lt 0) { $log += "${mk}: 실패 — 찾을 구절 「$phrase」을 지문에서 찾지 못함"; continue }
    if ($p.IndexOf($phrase, $i + 1) -ge 0) { $log += "${mk}: 실패 — 찾을 구절 「$phrase」이 지문에 여러 번 나옴(더 길게 지정 필요)"; continue }
    $j = $phrase.IndexOf($target)
    if ($j -lt 0) { $log += "${mk}: 실패 — 표지 대상 「$target」이 찾을 구절 안에 없음"; continue }
    $newPhrase = $phrase.Substring(0, $j) + "$mk<$target>" + $phrase.Substring($j + $target.Length)
    $p = $p.Substring(0, $i) + $newPhrase + $p.Substring($i + $phrase.Length)
    $log += "${mk}: 「$target」에 표지 반영"
  }
  if ($ms.Count -eq 0) { $log = @('추가 표지 제안 없음') }
  return @{ Text = $p; Log = ($log -join "`n") }
}

function Get-Norm([string]$t) { ("$t" -replace "`r`n", "`n").Trim() }
function Get-TextHash([string]$t) {
  $sha = [Security.Cryptography.SHA256]::Create()
  return (-join ($sha.ComputeHash($utf8.GetBytes((Get-Norm $t))) | ForEach-Object { $_.ToString('x2') }))
}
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
function Get-ItemTotal([string]$items) { @((Get-Norm $items) -split "`n" | Where-Object { $_ -match '^\s*\**\s*\d{1,2}\s*[.．]\s*\S' -and $_ -match '[?？]' }).Count }
function Test-UserVersion([string]$text) { return $text -match '^\s*## \[사용자 직접 수정' }

# 화면 맨 왼쪽 '지문·문항' 칸에 보이는 정리본
function Write-View([string]$header, [string]$passage, [string]$items, [string]$answers) {
  $t = "$header`n`n[지문]`n`n$passage"
  if ($items) { $t += "`n`n[문항]`n`n$items" }
  if ($answers) { $t += "`n`n[정답] $answers" }
  Write-Utf8 $viewFile $t
  return $t
}

try {
  if (Test-Path -LiteralPath $stopFile) { Remove-Item -LiteralPath $stopFile -Force }
  Write-Utf8 (Get-RunPath 'pid.txt') "$PID"
  Set-State '준비|0'
  $topic = Read-Utf8 (Get-RunPath '소재.md')
  # 샘플에 문항이 섞여 있으면 떼어 낸다: 구조 설계·지문 집필·지문 검토에는 지문만, 문항은 3단계 문항 제작부터 쓴다
  $sp = Split-Sample (Read-Utf8 (Get-RunPath '샘플.md'))
  $sample = $sp.Passage; $sampleItems = $sp.Items
  foreach ($f in '샘플_지문.md', '샘플_문항.md') { $fp = Get-RunPath $f; if (Test-Path -LiteralPath $fp) { Remove-Item -LiteralPath $fp -Force } }
  if ($sampleItems) { Write-Utf8 (Get-RunPath '샘플_지문.md') $sample; Write-Utf8 (Get-RunPath '샘플_문항.md') $sampleItems }
  $format = (Read-Utf8 (Get-RunPath '유형.txt')).Trim()
  if (-not $format) { $format = '자동' }
  $reviewMode = Test-Path -LiteralPath (Get-RunPath '검토모드.txt')
  if (-not $topic.Trim()) { if ($reviewMode) { $topic = '(소재 입력 없음 — 검토할 지문의 소재를 따른다)' } else { throw '소재가 비어 있습니다.' } }
  $sampleProfile = if ($sample.Trim()) { Get-ParaProfile $sample } else { '(샘플 없음)' }
  if (-not $sample.Trim()) { $sample = '(제공되지 않음 — 평가원 기출의 일반 수준을 기준으로 한다)' }
  $maxText = if ($MaxRounds -gt 0) { "단계별 최대 $MaxRounds 회차" } else { '회차 제한 없음' }
  Write-Log "── 실행 (유형: $format, $maxText, 모델: $(Or-None $Model '기본'), 노력: $(Or-None $Effort '기본')) ──"
  Write-Log "샘플 실측: $(($sampleProfile -split "`n")[0])"
  if ($sampleItems) { Write-Log "샘플에서 문항 $($sp.Count)개를 떼어 냄 — 구조 설계·지문 집필에는 지문만 쓰고, 문항은 3단계 문항 제작부터 참고함 (샘플_지문.md · 샘플_문항.md)" }
  # 필수 요구 사항: 모든 제작·검토 에이전트에 최우선으로 준다. 지난 실행 뒤 바뀌었으면 지금 단계의 최근 판을 먼저 다시 검토한다
  $req = (Read-Utf8 (Get-RunPath '필수요구사항.md')).Trim()
  $reqSeenFile = Get-RunPath '필수요구사항_반영기준.md'
  $reqNew = [bool]$req -and ($req -ne (Read-Utf8 $reqSeenFile).Trim())
  Write-Utf8 $reqSeenFile $req
  $reqText = if ($req) { $req } else { '(없음)' }
  $reqW = "$reqText`n`n(제작자 규칙: 위 요구 사항은 사용자의 필수 지시로, 이 단계의 다른 모든 지침·샘플·직전 피드백보다 먼저 지킨다. 사실 정확성만 예외이며, 사실과 충돌하면 사실을 지키는 가장 가까운 방식으로 반영하고 그 이유를 개정 로그에 적는다. 개정 로그에 요구 사항별 반영 위치를 적는다.)"
  $reqR = "$reqText`n`n(검토자 규칙: 가장 먼저 위 요구 사항이 검토 대상에 모두 반영되었는지 항목별로 확인한다. 하나라도 반영되지 않았으면 Must-Fix(구조 검토에서는 거부 사유)의 맨 앞에 [필수 요구 사항 미반영]으로 무엇을 어떻게 고칠지 구체적으로 지시하고, 반영될 때까지 APPROVE·ACCEPT하지 않는다. 사실 정확성과 충돌하는 부분만 예외로 하고 그 이유를 적는다.)"
  $reqRI = "$reqR`n(문항 단계 추가 규칙: 지문은 이미 승인되어 고칠 수 없다. 지문 본문을 바꿔야 하는 요구 사항은 Must-Fix로 막지 말고 '지문 표지/미세 수정 권고'에 적는다.)"
  if ($req) { Write-Log "필수 요구 사항 적용$(if ($reqNew) { ' (새로 바뀜 — 지금 단계의 최근 판을 이 요구 사항으로 다시 검토한 뒤 수정)' }): $(($req -replace "`r?`n", ' / '))" }
  function Backup-Review([string]$path) {
    $d = Get-RunPath '이전검토'; New-Item -ItemType Directory -Force $d | Out-Null
    Copy-Item -LiteralPath $path -Destination (Join-Path $d ("{0}_{1}" -f (Get-Date -Format 'MMdd-HHmmss'), (Split-Path $path -Leaf))) -Force
  }

  # 사용자가 진행 중에 직접 고친 내용(화면 [✎ 직접 수정]) — 제작자는 유지, 검토자는 포함해서 검토
  $userEdits = (Read-Utf8 (Get-RunPath '사용자수정.md')).Trim()
  $ueW = ''; $ueR = ''
  if ($userEdits) {
    $ueW = "# 사용자 직접 수정 (유지)`n$userEdits`n`n(제작자 규칙: 위는 사용자가 진행 중에 직접 고친 내용이다. '고친 뒤' 내용은 그대로 유지한다. 검토 피드백이 이와 충돌하면 사용자 수정을 우선하고, 다른 부분을 고쳐 맞춘다. 사실 오류가 분명할 때만 고치고 개정 로그에 이유를 적는다.)`n`n"
    $ueR = "# 사용자 직접 수정 (사용자 의도 — 포함해서 검토)`n$userEdits`n`n(검토자 규칙: 위는 사용자가 진행 중에 직접 고친 내용이다. 사용자의 의도이므로 되돌리라고 지적하지 않는다. 고친 부분을 포함한 검토 대상 전체를 평소 기준대로 검토하고, 고친 부분 때문에 생긴 문제(분량·문단 연결·용어 일관성·문항의 근거·정답 시비·문항 수)는 다른 부분을 고치는 방식으로 해결하도록 지시한다. 사용자 수정 자체에 사실 오류·오타가 있으면 '[사용자 수정 확인 필요]'로만 적는다.)`n`n"
  }

  # 만들 문항 수: 필수 요구 사항·소재에 'N문항'이 있으면 그 수, 없으면 샘플 문항 수. 스크립트가 제작 결과를 세어 다르면 자동 REVISE
  $itemTarget = 0; $itemTargetWhy = ''
  $tm = [regex]::Match("$req`n$topic", '(\d{1,2})\s*(?:개\s*)?문항|문항\s*(?:수\s*)?[:：]?\s*(\d{1,2})\s*개')
  if ($tm.Success) { $itemTarget = [int]("$($tm.Groups[1].Value)$($tm.Groups[2].Value)"); $itemTargetWhy = '사용자 요청' }
  elseif ($sampleItems -and $sp.Count -gt 0) { $itemTarget = $sp.Count; $itemTargetWhy = '참고 샘플 문항 수' }
  $uc = 0; [void][int]::TryParse((Read-Utf8 (Get-RunPath '문항수_사용자.txt')).Trim(), [ref]$uc)
  if ($uc -gt 0) { $itemTarget = $uc; $itemTargetWhy = '사용자가 직접 고친 문항 수' }
  $itemRule = if ($itemTarget -gt 0) { "정확히 ${itemTarget}개 ($itemTargetWhy). 예외 없음 — 지문에 [A]·㉠ 같은 표지가 남는다는 이유로도 문항을 더하거나 빼지 않는다. 스크립트가 문항 본문의 문항 수를 세어, 다르면 풀이·검토 없이 자동 REVISE한다." } else { '(정해지지 않음 — 문항제작자.md 3절 표준 구성을 따른다)' }
  if ($reviewMode -and $itemTargetWhy -notlike '사용자*') {
    $ff0 = Get-RunPath '최종_지문과문항.md'
    $src0 = if (Test-Path -LiteralPath $ff0) { Read-Utf8 $ff0 } else { $l0 = @(Get-ChildItem -LiteralPath $RunDir -Filter '세트v*.md' | Where-Object { $_.Name -match '^세트v\d+\.md$' } | Sort-Object Name); if ($l0.Count) { Read-Utf8 $l0[-1].FullName } else { '' } }
    $c0 = Get-ItemTotal (Get-ViewParts $src0).items
    if ($c0 -gt 0) { $itemRule = "정확히 ${c0}개 (검토 모드 — 사용자가 가져온 세트의 문항 수). 문항을 더하거나 빼지 않는다." }
  }
  if ($itemTarget -gt 0) { Write-Log "문항 수 고정: ${itemTarget}개 ($itemTargetWhy)" }

  $approvedFile = Get-RunPath '최종지문_원본.md'
  # 이전 판(문항 단계가 없던 때)에서 승인된 작업: 최종지문.md의 버전으로 원본을 연결한다
  $oldFinal = Get-RunPath '최종지문.md'
  if (-not (Test-Path -LiteralPath $approvedFile) -and (Test-Path -LiteralPath $oldFinal)) {
    $ov = [regex]::Match((Read-Utf8 $oldFinal), 'v(\d+)').Groups[1].Value
    if ($ov) {
      $src = Get-RunPath "v$(NN ([int]$ov))-집필.md"
      if (Test-Path -LiteralPath $src) {
        Copy-Item -LiteralPath $src -Destination $approvedFile
        Write-Log "이전 판에서 승인된 지문 v$ov 을 문항 단계에 연결함"
      }
    }
  }
  $passageOk = Test-Path -LiteralPath $approvedFile
  $halt = $false

  # ════════ 검토 모드: 사용자가 가져온 지문·문항 세트 ════════
  if ($reviewMode -and -not (Test-Path -LiteralPath (Get-RunPath '최종_지문과문항.md'))) {
    $setList = @(Get-ChildItem -LiteralPath $RunDir -Filter '세트v*.md' | Where-Object { $_.Name -match '^세트v\d+\.md$' } | Sort-Object Name)
    if (-not $setList.Count) { throw '검토할 지문·문항(세트v01.md)이 없습니다.' }
    $k = [int]([regex]::Match($setList[-1].Name, '\d+').Value)
    $aiReq = Get-RunPath 'AI수정요청.txt'
    $rmNote = @"
# 검토 모드 안내
이 세트는 이 프로그램의 에이전트가 만든 것이 아니라 사용자가 가져온(다른 사람이 만든) 지문·문항이다. 구조 설계·집필 메타데이터·해설은 없다. 지침의 기준과 출력 형식은 그대로 따르되, '확정 구조' 대조는 참고 샘플(있으면)과 평가원 기출의 일반 구조를 기준으로 한다. 검토 결과는 사용자가 읽고 직접 고치거나 AI에게 수정을 맡기는 데 쓰인다. 지적은 위치와 고치는 방법을 구체적으로 쓴다.
출력 맨 끝에 반드시 아래 구역을 덧붙인다(구분 줄은 글자 그대로):
=== 수정 제안본 시작 ===
(Must-Fix를 모두, Should-Fix는 타당한 것만 반영해 고친 전체 본문. 고칠 것이 없으면 원문 그대로. 표지 ㉠<…>·ⓐ<…>·[A]…[/A]·<u>…</u>와 줄 모양은 유지)
=== 수정 제안본 끝 ===
"@
    while ($true) {
      $setPath = Get-RunPath "세트v$(NN $k).md"
      $set = Get-ViewParts (Read-Utf8 $setPath)
      $nPassage = $set.passage; $nItems = $set.items
      $prPath = Get-RunPath "세트v$(NN $k)-지문검토.md"; $irPath = Get-RunPath "세트v$(NN $k)-문항검토.md"; $svPath = Get-RunPath "세트v$(NN $k)-풀이.md"
      $needI = [bool]$nItems.Trim()
      $icnt = Get-ItemTotal $nItems
      $rmRule = if ($itemTargetWhy -eq '사용자 요청' -or $itemTargetWhy -eq '사용자가 직접 고친 문항 수') { $itemRule } elseif ($icnt -gt 0) { "정확히 ${icnt}개 (사용자가 가져온 세트의 문항 수). 문항을 더하거나 빼지 않는다." } else { '(문항 없음)' }
      # 필수 요구 사항이 바뀌었으면 최근 세트를 다시 검토한다
      if ($reqNew -and (Test-Path -LiteralPath $prPath) -and -not (Test-Path -LiteralPath $aiReq)) {
        foreach ($f in @($prPath, $irPath, $svPath)) { if (Test-Path -LiteralPath $f) { Backup-Review $f; Remove-Item -LiteralPath $f -Force } }
        $reqNew = $false
        Write-Log "필수 요구 사항으로 세트 v$k 를 다시 검토함 (이전 검토는 이전검토 폴더에 보관)"
      }
      $hasP = Test-Path -LiteralPath $prPath; $hasI = (-not $needI) -or (Test-Path -LiteralPath $irPath)
      $measureN = Measure-Body $nPassage
      if (-not $hasP -or -not $hasI) {
        if (Test-Stop) { Stop-Run '사용자가 정지함' "정지 요청으로 멈춤. (세트 v$k 검토는 '이어서 하기'로 진행)"; $halt = $true; break }
        Set-State "세트검토|$k"
        Write-Log "■ 검토 모드: 세트 v$k 검토 시작 — 지문 검토와 문항 검토(블라인드 풀이 → 문항 검토)를 동시에 진행"
        [void](Write-View "□ 세트 v$k — 지문·문항 검토 중" $nPassage $nItems $set.answers)
        $prevPR = if ($k -gt 1) { Read-Utf8 (Get-RunPath "세트v$(NN ($k - 1))-지문검토.md") } else { '' }
        $prevIR = if ($k -gt 1) { Read-Utf8 (Get-RunPath "세트v$(NN ($k - 1))-문항검토.md") } else { '' }
        $prIn = @"
# 현재 라운드
세트 v$k (검토 모드 — 검토 대상: 사용자가 가져온 지문)

$rmNote
(이 검토에서 제안본은 '지문 전체'다.)

# 지문 유형 지정
$format

# 소재
$topic

# 필수 요구 사항 (사용자 — 최우선, 가장 먼저 확인)
$reqR

$ueR# 참고 평가원 지문(샘플)
$sample

# 샘플 실측 (스크립트 계산: 공백 포함, 줄바꿈 제외)
$sampleProfile

# 실측 분량 (스크립트 계산: 공백 포함, 줄바꿈 제외, 표지 포함)
$measureN
$(Get-ParaProfile $nPassage)

# 검토 대상 지문 (세트 v$k)
$nPassage

# 이 지문에 딸린 문항 (참고 — 문항이 가리키는 표지·근거 문장 확인용)
$(Or-None $nItems '(없음)')

# 직전 지문 검토 의견
$(Or-None $prevPR '(없음 — 첫 검토)')
"@
        $jp = $null; $js = $null; $ji = $null; $errs = @(); $solve = ''
        if (-not $hasP) { $jp = Start-Agent (Get-RolePath '검토자.md') $prIn }
        if (-not $hasI) {
          if (Test-Path -LiteralPath $svPath) { $solve = Read-Utf8 $svPath }
          else { $js = Start-Agent (Get-RolePath '문항풀이자.md') "# 지문`n`n$nPassage`n`n# 문항`n`n$nItems" }
        }
        if ($js) {
          try { $rs = Wait-Agent $js; $solve = $rs.Text; Write-Utf8 $svPath $solve; Write-Log "세트 v$k 블라인드 풀이 완료 ($($rs.Sec)초)" } catch { $errs += "블라인드 풀이 — $($_.Exception.Message)" }
        }
        if (-not $hasI -and $solve) {
          Set-State "세트검토|$k"
          $irIn = @"
# 현재 라운드
세트 v$k (검토 모드 — 검토 대상: 사용자가 가져온 문항)

$rmNote
(이 검토에서 제안본은 '문항 전체'이고, 제안본 마지막 줄에 '[정답] 1번 ③ / 2번 ⑤ …' 형식으로 정답을 쓴다.)

# 필수 요구 사항 (사용자 — 최우선, 가장 먼저 확인)
$reqRI

# 확정 지문 (검토 대상 세트의 지문)
$nPassage

# 블라인드 풀이 결과 (정답·해설을 보지 않은 별도 풀이자)
$solve

# 문항 수 (고정)
$rmRule

# 참고 샘플 문항
$(Or-None $sampleItems '(없음 — 평가원 기출의 일반 출제 방식을 기준으로 한다)')

$ueR# 검토 대상 문항 (세트 v$k — 사용자가 가져온 문항, 해설 없음)
$nItems

# 출제자가 밝힌 정답
$(Or-None $set.answers '(없음 — 블라인드 풀이와 지문 근거로 판단한다)')

# 직전 문항 검토 의견
$(Or-None $prevIR '(없음 — 첫 검토)')
"@
          $ji = Start-Agent (Get-RolePath '문항검토자.md') $irIn
        }
        $pv = ''; $iv = ''
        if ($jp) {
          try { $r = Wait-Agent $jp; Write-Utf8 $prPath $r.Text; $pv = Get-Verdict $r.Text; Write-Log "세트 v$k 지문 검토 완료 ($($r.Sec)초) — 판정 $pv, Must-Fix $(Get-MustFixCount $r.Text)개" } catch { $errs += "지문 검토 — $($_.Exception.Message)" }
        }
        if ($ji) {
          try { $r = Wait-Agent $ji; Write-Utf8 $irPath $r.Text; $iv = Get-Verdict $r.Text; Write-Log "세트 v$k 문항 검토 완료 ($($r.Sec)초) — 판정 $iv, Must-Fix $(Get-MustFixCount $r.Text)개" } catch { $errs += "문항 검토 — $($_.Exception.Message)" }
        }
        if ($errs.Count) { throw ($errs -join ' / ') }
        continue
      }

      # 검토가 끝난 세트: AI 수정 요청이 있으면 고치고, 없으면 사용자 결정을 기다린다
      $pvd = Get-Verdict (Read-Utf8 $prPath); $ivd = if ($needI) { Get-Verdict (Read-Utf8 $irPath) } else { '문항 없음' }
      if (-not (Test-Path -LiteralPath $aiReq)) {
        [void](Write-View "□ 세트 v$k — 검토 완료 (지문 $pvd · 문항 $ivd) · 다음 행동을 고르세요" $nPassage $nItems $set.answers)
        Stop-Run "결정 대기 — 세트 v$k 검토 완료 (지문 $pvd · 문항 $ivd)" "세트 v$k 검토 완료 — 지문 $pvd · 문항 $ivd. 사용자 결정 대기 (직접 수정 / AI에게 수정 맡기기 / 이대로 확정)."
        $halt = $true; break
      }
      if (Test-Stop) { Stop-Run '사용자가 정지함' "정지 요청으로 멈춤. (AI 수정은 '이어서 하기'로 진행)"; $halt = $true; break }
      $k2 = $k + 1
      $pr = Read-Utf8 $prPath; $ir = if ($needI) { Read-Utf8 $irPath } else { '' }
      $solve = Read-Utf8 $svPath
      # 1) 지문 수정 (집필자)
      Set-State "AI지문수정|$k2"
      Write-Log "AI 수정: 세트 v$k 의 지문 검토 피드백으로 지문 수정 시작 (집필자)"
      $pwIn = @"
# 작업
검토 모드 수정 — 사용자가 가져온 기존 지문을 검토 피드백에 맞춰 고친다. 처음부터 새로 쓰지 말고 원래 지문의 구조와 문장을 최대한 살린다. 지문 검토의 Must-Fix는 모두, Should-Fix는 타당한 것만 반영하고, 문항 검토의 '지문 표지/미세 수정 권고'도 참고한다. 지문 속 표지(㉠<…>, ⓐ<…>, [A]…[/A], <u>…</u>)는 문항이 가리키므로 위치와 표기를 유지한다(피드백이 바꾸라고 한 경우만 예외). 출력은 지침의 출력 형식을 따르되 '### 2.' 구역에 고친 지문 전체를 쓰고, 개정 로그에 피드백별 반영 내용을 적는다.

# 이번 출력 버전
세트 v$k2

# 지문 유형 지정
$format

# 소재
$topic

# 필수 요구 사항 (사용자 — 최우선)
$reqW

$ueW# 참고 평가원 지문(샘플)
$sample

# 샘플 실측
$sampleProfile

# 고칠 지문 (세트 v$k)
$nPassage

# 실측 분량
$measureN
$(Get-ParaProfile $nPassage)

# 이 지문에 딸린 문항 (참고 — 문항의 표지·근거 문장을 함부로 없애지 않는다)
$(Or-None $nItems '(없음)')

# 지문 검토 피드백
$pr

# 문항 검토 피드백 (참고 — '지문 표지/미세 수정 권고' 위주)
$(Or-None $ir '(없음)')
"@
      $r = Invoke-Agent (Get-RolePath '집필자.md') $pwIn
      Write-Utf8 (Get-RunPath "세트v$(NN $k2)-지문수정.md") $r.Text
      $newP = Get-Section $r.Text '2'
      if (-not $newP) { $newP = $nPassage; Write-Log '집필자 출력에서 ### 2. 지문 본문을 찾지 못해 지문은 그대로 둠' }
      Write-Log "AI 지문 수정 완료 ($($r.Sec)초) — 실측 $(Measure-Body $newP)"
      # 2) 문항 수정 (문항 제작자)
      $newI = $nItems; $newA = $set.answers
      if ($needI) {
        if (Test-Stop) { Stop-Run '사용자가 정지함' '정지 요청으로 멈춤. (AI 문항 수정은 이어서 하기로 진행)'; $halt = $true; break }
        Set-State "AI문항수정|$k2"
        Write-Log 'AI 수정: 문항 검토 피드백과 고친 지문으로 문항 수정 시작 (문항 제작자)'
        $iwIn = @"
# 작업
검토 모드 수정 — 사용자가 가져온 기존 문항을 검토 피드백에 맞춰 고친다. 새로 출제하지 말고 원래 문항 설계(순서·유형·발문 방식)를 살린다. 문항 검토의 Must-Fix는 모두, Should-Fix는 타당한 것만 반영한다. 지문이 고쳐졌으면 각 문항의 근거 문장이 고친 지문에 그대로 있는지 확인해 맞춘다. 출력은 지침의 출력 형식 그대로('### 1.'의 정답 분포, '### 2.' 문항 본문)이다.

# 이번 출력 버전
세트 v$k2

# 지문 유형
$format

# 소재 및 사용자 요청
$topic

# 필수 요구 사항 (사용자 — 최우선)
$reqW

$ueW# 문항 수 (고정)
$rmRule

# 확정 지문 (AI가 고친 지문 — 본문 수정 불가, 표지 추가만 제안 가능)
$newP

# 고칠 문항 (세트 v$k)
$nItems

# 원래 정답
$(Or-None $set.answers '(없음)')

# 참고 샘플 문항
$(Or-None $sampleItems '(없음 — 평가원 기출의 일반 출제 방식을 따른다)')

# 블라인드 풀이 결과 (세트 v$k)
$(Or-None $solve '(없음)')

# 문항 검토 피드백
$ir
"@
        $r = Invoke-Agent (Get-RolePath '문항제작자.md') $iwIn
        Write-Utf8 (Get-RunPath "세트v$(NN $k2)-문항수정.md") $r.Text
        $x = Get-Section $r.Text '2'
        if ($x) { $newI = $x } else { Write-Log '문항 제작자 출력에서 ### 2. 문항 본문을 찾지 못해 문항은 그대로 둠' }
        $a2 = Get-Answers $r.Text; if ($a2) { $newA = $a2 }
        $mk = Apply-Markers $newP $r.Text; $newP = $mk.Text
        $c2 = Get-ItemTotal $newI
        Write-Log "AI 문항 수정 완료 ($($r.Sec)초) — 문항 ${c2}개, 정답: $(Or-None $newA '?') / 표지: $($mk.Log -replace "`n", '; ')$(if ($icnt -gt 0 -and $c2 -ne $icnt) { " · 주의: 문항 수가 ${icnt}개에서 ${c2}개로 바뀜" })"
      }
      Write-Utf8 (Get-RunPath "세트v$(NN $k2).md") (Write-View "□ 세트 v$k2 — AI 수정 (세트 v$k 피드백 반영)" $newP $newI $newA)
      Remove-Item -LiteralPath $aiReq -Force
      Write-Log "세트 v$k2 저장 (AI 수정) — 이어서 다시 검토"
      $k = $k2
    }
  }

  # ════════ 1단계: 구조 (구조 설계자 a ⇄ 지문 제작자 b) ════════
  #   a는 자료를 탐색해 구조를 짜고, b는 그동안 샘플 구조를 분석해 두었다가 그 기준으로 a의 구조를 수용·거부한다.
  $structFile = Get-RunPath '최종구조.md'
  $analysisFile = Get-RunPath '샘플구조분석.md'
  $hasSample = $sampleProfile -ne '(샘플 없음)'
  $structOk = Test-Path -LiteralPath $structFile
  # 구조 단계가 생기기 전에 시작된 작업(지문이 이미 있음)은 구조 단계를 건너뛴다
  $structSkip = $passageOk -or ((-not $structOk) -and @(Get-ChildItem -LiteralPath $RunDir -Filter 'v*-집필.md').Count -gt 0)
  if (-not $reviewMode -and -not $structOk -and -not $structSkip) {
    $analysis = Read-Utf8 $analysisFile
    $design = ''; $sreview = ''; $sround = 1; $needSReview = $false
    $lastS = Get-ChildItem -LiteralPath $RunDir -Filter '구조v*-설계.md' | Sort-Object Name | Select-Object -Last 1
    if ($lastS) {
      $n = [int]([regex]::Match($lastS.Name, '\d+').Value)
      $design = Read-Utf8 $lastS.FullName
      $rv = Get-RunPath "구조v$(NN $n)-검토.md"
      if (Test-Path -LiteralPath $rv) {
        $sreview = Read-Utf8 $rv
        if ($reqNew) { Backup-Review $rv; $sround = $n; $needSReview = $true; $reqNew = $false; Write-Log "필수 요구 사항으로 구조 v$n 을 다시 검토함 (이전 검토는 이전검토 폴더에 보관)" }
        else { $sround = $n + 1 }
      } else { $sround = $n; $needSReview = $true }
    }
    Write-Log "■ 1단계 구조: v$sround $(if ($needSReview) { '검토' } else { '설계' })부터"
    $noSampleNote = '(샘플 없음 — 평가원 기출 인문 지문의 일반 구조를 기준으로 한다)'
    $analysisIn = @"
# 작업
작업 A — 샘플 구조 분석

# 지문 유형 지정
$format

# 소재 (참고용 — 분석 대상은 샘플이다)
$topic

# 참고 평가원 지문(샘플)
$sample

# 샘플 실측 (스크립트 계산: 공백 포함, 줄바꿈 제외 — 문단은 빈 줄, 없으면 줄바꿈 기준)
$sampleProfile
"@
    $swritten = 0
    while ($true) {
      if (-not $needSReview) {
        if ($MaxRounds -gt 0 -and $swritten -ge $MaxRounds) {
          Stop-Run "구조 단계 최대 회차($MaxRounds) 도달 — [이어서 하기]로 계속" "구조 단계 최대 회차($MaxRounds)에 도달해 멈춤."
          $halt = $true; break
        }
        if (Test-Stop) { Stop-Run '사용자가 정지함' '정지 요청으로 멈춤.'; $halt = $true; break }

        $analysisNote = if (-not $hasSample) { $noSampleNote } elseif ($analysis) { $analysis } else { '(아직 없음 — 지문 제작자가 지금 동시에 분석하고 있다. 샘플의 큰 틀은 당신이 직접 파악하라)' }
        $in = @"
# 이번 출력 버전
v$sround

# 지문 유형 지정
$format

# 소재
$topic

# 필수 요구 사항 (사용자 — 최우선)
$reqW

# 참고 평가원 지문(샘플)
$sample

# 샘플 실측 (스크립트 계산: 공백 포함, 줄바꿈 제외 — 문단은 빈 줄, 없으면 줄바꿈 기준)
$sampleProfile

# 지문 제작자의 샘플 구조 분석
$analysisNote

# 직전 구조 출력
$(Or-None $design '(없음 — v1 첫 구조를 설계하라)')

# 지문 제작자의 구조 검토
$(Or-None $sreview '(없음)')
"@
        $designFile = Get-RunPath "구조v$(NN $sround)-설계.md"
        if ($hasSample -and -not $analysis) {
          # a의 구조 설계와 b의 샘플 구조 분석을 동시에 돌린다
          Set-State "구조설계분석|$sround"
          Write-Log "구조 v$sround 설계(자료 탐색) 시작 · 동시에 지문 제작자가 샘플 구조 분석 시작"
          $ja = Start-Agent (Get-RolePath '구조설계자.md') $in $webTools
          $jb = Start-Agent (Get-RolePath '집필자_구조검토.md') $analysisIn ''
          $r = $null; $rb = $null; $errs = @()
          try { $rb = Wait-Agent $jb } catch { $errs += "샘플 구조 분석 — $($_.Exception.Message)" }
          try { $r = Wait-Agent $ja } catch { $errs += "구조 설계 — $($_.Exception.Message)" }
          if ($rb) {
            $analysis = $rb.Text; Write-Utf8 $analysisFile $analysis
            Write-Log "샘플 구조 분석 완료 ($($rb.Sec)초) — 구조 일치 필수 조건 $(Get-ConditionCount $analysis)개"
          }
          if ($r) { Write-Utf8 $designFile $r.Text }
          if ($errs.Count) { throw ($errs -join ' / ') }
        } else {
          Set-State "구조설계|$sround"
          Write-Log "구조 v$sround 설계(자료 탐색) 시작"
          $r = Invoke-Agent (Get-RolePath '구조설계자.md') $in $webTools
        }
        $design = $r.Text
        Write-Utf8 $designFile $design
        Write-Log "구조 v$sround 설계 완료 ($($r.Sec)초) — 출처 $(Get-SourceCount $design)개"
        $swritten++
      }
      $needSReview = $false

      if (Test-Stop) { Stop-Run '사용자가 정지함' "정지 요청으로 멈춤. (구조 v$sround 검토는 '이어서 하기'로 진행)"; $halt = $true; break }

      if ($hasSample -and -not $analysis) {
        # 이어서 하기로 들어왔는데 샘플 분석이 없을 때
        Set-State "샘플분석|$sround"
        Write-Log "지문 제작자의 샘플 구조 분석 시작"
        $rb = Invoke-Agent (Get-RolePath '집필자_구조검토.md') $analysisIn ''
        $analysis = $rb.Text; Write-Utf8 $analysisFile $analysis
        Write-Log "샘플 구조 분석 완료 ($($rb.Sec)초) — 구조 일치 필수 조건 $(Get-ConditionCount $analysis)개"
      }

      Set-State "구조검토|$sround"
      Write-Log "구조 v$sround 검토 시작 (지문 제작자)"
      $in = @"
# 작업
작업 B — 구조 검토

# 현재 라운드
$sround (검토 대상: 구조 v$sround)

# 지문 유형 지정
$format

# 소재
$topic

# 필수 요구 사항 (사용자 — 최우선, 가장 먼저 확인)
$reqR

# 참고 평가원 지문(샘플)
$sample

# 샘플 실측 (스크립트 계산: 공백 포함, 줄바꿈 제외 — 문단은 빈 줄, 없으면 줄바꿈 기준)
$sampleProfile

# 당신의 샘플 구조 분석 (판단 기준)
$(if ($hasSample) { $analysis } else { $noSampleNote })

# 검토 대상 구조 설계 (구조 v$sround)
$design

# 당신의 직전 구조 검토
$(Or-None $sreview '(없음 — 첫 검토)')
"@
      $r = Invoke-Agent (Get-RolePath '집필자_구조검토.md') $in $webTools
      $sreview = $r.Text
      Write-Utf8 (Get-RunPath "구조v$(NN $sround)-검토.md") $sreview
      $sverdict = Get-StructVerdict $sreview
      Write-Log "구조 v$sround 검토 완료 ($($r.Sec)초) — 판정 $sverdict$(if ($sverdict -ne 'ACCEPT') { ", 거부 사유 $(Get-ReasonCount $sreview)개" })"

      if ($sverdict -eq 'ACCEPT') {
        Write-Utf8 $structFile ("# 확정 지문 구조 (구조 v$sround, ACCEPT)`n`n" + $design)
        Write-Log "구조 ACCEPT (v$sround). 2단계 지문 집필로 넘어감."
        $structOk = $true; break
      }
      $sround++
    }
  }

  # 지문 단계에 넘길 구조 자료
  $structure = if ($structOk) { (Read-Utf8 $structFile) } else { '' }
  $analysisText = Read-Utf8 $analysisFile
  $acceptNote = ''
  if ($structOk) {
    $lastSR = Get-ChildItem -LiteralPath $RunDir -Filter '구조v*-검토.md' | Sort-Object Name | Select-Object -Last 1
    if ($lastSR) { $acceptNote = Get-Section (Read-Utf8 $lastSR.FullName) '5' }
  }

  # ════════ 2단계: 지문 ════════
  if (-not $reviewMode -and -not $passageOk -and -not $halt) {
    $draft = ''; $body = ''; $review = ''; $measure = ''; $round = 1; $needReview = $false
    $last = Get-ChildItem -LiteralPath $RunDir -Filter 'v*-집필.md' | Sort-Object Name | Select-Object -Last 1
    if ($last) {
      $n = [int]([regex]::Match($last.Name, '\d+').Value)
      $draft = Read-Utf8 $last.FullName
      $body = Get-Section $draft '2'; $measure = Measure-Body $body
      $rv = Get-RunPath "v$(NN $n)-검토.md"
      if (Test-Path -LiteralPath $rv) {
        $review = Read-Utf8 $rv
        if ($reqNew) { Backup-Review $rv; $round = $n; $needReview = $true; $reqNew = $false; Write-Log "필수 요구 사항으로 지문 v$n 을 다시 검토함 (이전 검토는 이전검토 폴더에 보관)" }
        else { $round = $n + 1 }
      } else { $round = $n; $needReview = $true }
    }
    Write-Log "■ 2단계 지문: v$round $(if ($needReview) { '검토' } else { '집필' })부터"
    $written = 0
    while ($true) {
      if (-not $needReview) {
        if ($MaxRounds -gt 0 -and $written -ge $MaxRounds) {
          Stop-Run "지문 단계 최대 회차($MaxRounds) 도달 — [이어서 하기]로 계속" "지문 단계 최대 회차($MaxRounds)에 도달해 멈춤."
          $halt = $true; break
        }
        if (Test-Stop) { Stop-Run '사용자가 정지함' '정지 요청으로 멈춤.'; $halt = $true; break }

        Set-State "집필|$round"
        Write-Log "지문 v$round 집필 시작"
        $in = @"
# 이번 출력 버전
v$round

# 지문 유형 지정
$format

# 소재
$topic

# 필수 요구 사항 (사용자 — 최우선)
$reqW

# 참고 평가원 지문(샘플)
$sample

# 샘플 실측 (스크립트 계산: 공백 포함, 줄바꿈 제외 — 문단은 빈 줄, 없으면 줄바꿈 기준)
$sampleProfile

$ueW# 확정 지문 구조 (구조 설계자가 자료를 탐색해 짜고 당신이 수용한 설계)
$(Or-None $structure '(없음 — 구조 단계가 없던 이전 작업. 샘플 구조 추종 규칙만 따른다)')

# 당신의 샘플 구조 분석
$(Or-None $analysisText '(없음)')

# 구조 수용 때 넘긴 집필 시 보완 사항
$(Or-None $acceptNote '(없음)')

# 직전 Writer 출력
$(Or-None $draft '(없음 — v1 첫 지문을 설계·집필하라)')

# 직전 실측 분량
$(Or-None $measure '(없음)')
$(if ($body) { Get-ParaProfile $body })

# Reviewer 피드백
$(Or-None $review '(없음)')
"@
        $r = Invoke-Agent (Get-RolePath '집필자.md') $in
        $draft = $r.Text
        $body = Get-Section $draft '2'; $measure = Measure-Body $body
        Write-Utf8 (Get-RunPath "v$(NN $round)-집필.md") $draft
        [void](Write-View "□ 작업 중 — 지문 v$round (검토 전)" $body '' '')
        Write-Log "지문 v$round 집필 완료 ($($r.Sec)초) — 실측 $measure"
        $written++
      }
      $needReview = $false

      if (Test-Stop) { Stop-Run '사용자가 정지함' "정지 요청으로 멈춤. (지문 v$round 검토는 '이어서 하기'로 진행)"; $halt = $true; break }

      Set-State "검토|$round"
      Write-Log "지문 v$round 검토 시작"
      $in = @"
# 현재 라운드
$round (검토 대상: v$round)

# 지문 유형 지정
$format

# 소재
$topic

# 필수 요구 사항 (사용자 — 최우선, 가장 먼저 확인)
$reqR

# 참고 평가원 지문(샘플)
$sample

# 샘플 실측 (스크립트 계산: 공백 포함, 줄바꿈 제외 — 문단은 빈 줄, 없으면 줄바꿈 기준)
$sampleProfile

# 실측 분량 (스크립트 계산: 공백 포함, 줄바꿈 제외, 표지 포함)
$measure
$(Get-ParaProfile $body)

# 확정 지문 구조 (구조 설계자 작성 · Writer 수용, 자료 노트 포함)
$(Or-None $structure '(없음 — 구조 단계가 없던 이전 작업)')

$ueR# 검토 대상 Writer 출력 (v$round)
$draft

# 직전 검토 의견
$(Or-None $review '(없음 — 첫 검토)')
"@
      $r = Invoke-Agent (Get-RolePath '검토자.md') $in
      $review = $r.Text
      Write-Utf8 (Get-RunPath "v$(NN $round)-검토.md") $review
      $verdict = Get-Verdict $review
      Write-Log "지문 v$round 검토 완료 ($($r.Sec)초) — 판정 $verdict, Must-Fix $(Get-MustFixCount $review)개"

      if ($verdict -eq 'APPROVE') {
        Write-Utf8 $approvedFile $draft
        Write-Utf8 (Get-RunPath '최종지문.md') ("# 최종 지문 (v$round, APPROVE)`n# 실측: $measure`n`n" + $body)
        [void](Write-View "□ 지문 v$round 승인 — 문항 제작으로 넘어갑니다" $body '' '')
        Write-Log "지문 APPROVE (v$round). 3단계 문항 제작으로 넘어감."
        $passageOk = $true; break
      }
      [void](Write-View "□ 작업 중 — 지문 v$round ($verdict, 다음 회차에서 수정)" $body '' '')
      $round++
    }
  }

  # 최종본이 마지막 최종 검토 뒤에 바뀌었으면(사용자 수정 등) 문항 단계를 건너뛰고 최종 검토만 한다
  $finalFile = Get-RunPath '최종_지문과문항.md'
  $frBaseFile = Get-RunPath '최종검토_기준.txt'
  $finalStale = (Test-Path -LiteralPath $finalFile) -and ((Get-TextHash (Read-Utf8 $finalFile)) -ne (Read-Utf8 $frBaseFile).Trim())
  if ($finalStale -and -not $halt) { Write-Log '■ 최종본이 마지막 최종 검토 뒤에 바뀜 — 문항 단계는 건너뛰고 4단계 최종 검토만 진행' }

  # ════════ 3단계: 문항 ════════
  if (-not $reviewMode -and $passageOk -and -not $halt -and -not $finalStale) {
    $approved = Read-Utf8 $approvedFile
    $pv = [regex]::Match((Read-Utf8 (Get-RunPath '최종지문.md')), 'v(\d+)').Groups[1].Value
    $base = Get-Section $approved '2'
    $meta = Get-Section $approved '1'
    $itemOut = ''; $solve = ''; $ireview = ''; $marked = $base; $markLog = '(없음)'
    $iround = 1; $skipWrite = $false; $skipSolve = $false
    $lastI = Get-ChildItem -LiteralPath $RunDir -Filter '문항v*-제작.md' | Sort-Object Name | Select-Object -Last 1
    $prevItems = ''
    if (-not $lastI) {
      $arc = Get-ChildItem -LiteralPath $RunDir -Directory -Filter '되돌림_*' | Sort-Object Name | Select-Object -Last 1
      if ($arc) {
        $pf = Get-ChildItem -LiteralPath $arc.FullName -Filter '문항v*-제작.md' | Sort-Object Name | Select-Object -Last 1
        if ($pf) { $prevItems = Get-Section (Read-Utf8 $pf.FullName) '2'; if (-not $prevItems) { $prevItems = Read-Utf8 $pf.FullName }; Write-Log "지문을 고치기 전 문항($($arc.Name)\$($pf.Name))을 참고로 넘김" }
      }
    }
    if ($lastI) {
      $n = [int]([regex]::Match($lastI.Name, '\d+').Value)
      $itemOut = Read-Utf8 $lastI.FullName
      if (Test-UserVersion $itemOut) { $marked = $base; $markLog = '(사용자 직접 수정판 — 지문의 표지는 사용자가 고친 그대로 둠)' }
      else { $mk = Apply-Markers $base $itemOut; $marked = $mk.Text; $markLog = $mk.Log }
      $sv = Get-RunPath "문항v$(NN $n)-풀이.md"; $rv = Get-RunPath "문항v$(NN $n)-검토.md"
      if ((Test-Path -LiteralPath $rv) -and $reqNew) {
        Backup-Review $rv; $ireview = Read-Utf8 $rv; $iround = $n; $skipWrite = $true; $reqNew = $false
        if (Test-Path -LiteralPath $sv) { $solve = Read-Utf8 $sv; $skipSolve = $true }
        Write-Log "필수 요구 사항으로 문항 v$n 을 다시 검토함 (이전 검토는 이전검토 폴더에 보관)"
      }
      elseif (Test-Path -LiteralPath $rv) { $solve = Read-Utf8 $sv; $ireview = Read-Utf8 $rv; $iround = $n + 1 }
      elseif (Test-Path -LiteralPath $sv) { $solve = Read-Utf8 $sv; $iround = $n; $skipWrite = $true; $skipSolve = $true }
      else { $iround = $n; $skipWrite = $true }
    }
    Write-Log "■ 3단계 문항: v$iround $(if ($skipSolve) { '검토' } elseif ($skipWrite) { '블라인드 풀이' } else { '제작' })부터"
    $iwritten = 0
    while ($true) {
      if (-not $skipWrite) {
        if ($MaxRounds -gt 0 -and $iwritten -ge $MaxRounds) {
          Stop-Run "문항 단계 최대 회차($MaxRounds) 도달 — [이어서 하기]로 계속" "문항 단계 최대 회차($MaxRounds)에 도달해 멈춤."
          $halt = $true; break
        }
        if (Test-Stop) { Stop-Run '사용자가 정지함' '정지 요청으로 멈춤.'; $halt = $true; break }

        Set-State "문항제작|$iround"
        Write-Log "문항 v$iround 제작 시작"
        $in = @"
# 이번 출력 버전
v$iround

# 지문 유형
$format

# 소재 및 사용자 요청
$topic

# 필수 요구 사항 (사용자 — 최우선)
$reqW

# 문항 수 (고정)
$itemRule

$ueW# 확정 지문 (표지 반영본 — 본문 수정 불가, 표지 추가만 제안 가능)
$marked

# 지문 설계 메타데이터
$meta

# 참고 샘플 지문
$sample

# 참고 샘플 문항 (사용자가 샘플과 함께 준 평가원 문항 — 지문 단계에서는 쓰지 않고 문항 제작부터 참고한다)
$(Or-None $sampleItems '(없음 — 평가원 기출의 일반 출제 방식을 따른다)')

# 직전 Item Writer 출력
$(Or-None $itemOut '(없음 — v1 첫 문항 세트를 출제하라)')
$(if ($prevItems -and -not $itemOut) { "`n# 지문을 고치기 전에 만들었던 문항 (참고 — 지문이 필수 요구 사항으로 바뀌었다. 바뀐 지문에 맞게 다시 만들되, 여전히 유효한 문항 설계는 살린다)`n$prevItems`n" })

# 직전 표지 반영 결과
$markLog

# 직전 블라인드 풀이 결과 (해설을 보지 않은 풀이자)
$(Or-None $solve '(없음)')

# Item Reviewer 피드백
$(Or-None $ireview '(없음)')
"@
        $r = Invoke-Agent (Get-RolePath '문항제작자.md') $in
        $itemOut = $r.Text
        Write-Utf8 (Get-RunPath "문항v$(NN $iround)-제작.md") $itemOut
        $mk = Apply-Markers $base $itemOut; $marked = $mk.Text; $markLog = $mk.Log
        [void](Write-View "□ 작업 중 — 지문 v$pv 승인 · 문항 v$iround (검토 전)" $marked (Get-Section $itemOut '2') (Get-Answers $itemOut))
        Write-Log "문항 v$iround 제작 완료 ($($r.Sec)초) — 정답: $(Or-None (Get-Answers $itemOut) '?') / 표지: $($markLog -replace "`n", '; ')"
        $iwritten++
      }

      # 문항 수 검사(스크립트): 정해진 수와 다르면 풀이·검토 없이 REVISE
      $icount = Get-ItemCount $itemOut
      if ($itemTarget -gt 0 -and $icount -ne $itemTarget) {
        $solve = ''
        $ireview = @"
## [Item Reviewer Feedback - 대상: v$iround] (스크립트 자동 판정)

### 1. 최종 판정
- **Status**: REVISE
- 문항 수가 정해진 수와 달라 블라인드 풀이·검토를 하지 않았다.

### 4. Must-Fix (필수 수정 사항)
1. **[문항 수 불일치]** 문항 본문에 문항이 ${icount}개 있다. 정해진 문항 수는 정확히 ${itemTarget}개($itemTargetWhy)다. 예외는 없다. 참고 샘플 문항의 같은 순번 문항과 유사한 유형으로 ${itemTarget}개를 다시 구성하라. 지문의 [A]·㉠ 등 표지는 그 유형의 문항 안에서 자연스럽게 쓸 수 있으면 쓰고, 아니면 쓰지 않아도 된다(표지 때문에 문항을 더하지 않는다).
"@
        Write-Utf8 (Get-RunPath "문항v$(NN $iround)-검토.md") $ireview
        Write-Log "문항 v$iround 문항 수 ${icount}개 ≠ 정해진 ${itemTarget}개 — 풀이·검토 없이 자동 REVISE"
        [void](Write-View "□ 작업 중 — 지문 v$pv 승인 · 문항 v$iround (문항 수 불일치, 다음 회차에서 수정)" $marked (Get-Section $itemOut '2') (Get-Answers $itemOut))
        $skipWrite = $false; $skipSolve = $false
        $iround++
        continue
      }

      if (-not $skipSolve) {
        if (Test-Stop) { Stop-Run '사용자가 정지함' "정지 요청으로 멈춤. (문항 v$iround 풀이·검토는 '이어서 하기'로 진행)"; $halt = $true; break }
        Set-State "블라인드풀이|$iround"
        Write-Log "문항 v$iround 블라인드 풀이 시작"
        $in = "# 지문`n`n$marked`n`n# 문항`n`n$(Get-Section $itemOut '2')"
        $r = Invoke-Agent (Get-RolePath '문항풀이자.md') $in
        $solve = $r.Text
        Write-Utf8 (Get-RunPath "문항v$(NN $iround)-풀이.md") $solve
        Write-Log "문항 v$iround 블라인드 풀이 완료 ($($r.Sec)초)"
      }
      $skipWrite = $false; $skipSolve = $false

      if (Test-Stop) { Stop-Run '사용자가 정지함' "정지 요청으로 멈춤. (문항 v$iround 검토는 '이어서 하기'로 진행)"; $halt = $true; break }
      Set-State "문항검토|$iround"
      Write-Log "문항 v$iround 검토 시작"
      $in = @"
# 현재 라운드
$iround (검토 대상: 문항 v$iround)

# 필수 요구 사항 (사용자 — 최우선, 가장 먼저 확인)
$reqRI

# 확정 지문 (표지 반영본)
$marked

# 지문 설계 메타데이터
$meta

# 블라인드 풀이 결과 (출제자 해설을 보지 않은 별도 풀이자)
$solve

# 표지 반영 결과
$markLog

# 문항 수 (고정)
$itemRule

# 참고 샘플 문항 (사용자가 샘플과 함께 준 평가원 문항 — 출제 방식·발문·선지 구성·난도의 기준)
$(Or-None $sampleItems '(없음 — 평가원 기출의 일반 출제 방식을 기준으로 한다)')

$ueR# 검토 대상 Item Writer 출력 (v$iround)
$itemOut

# 직전 검토 의견
$(Or-None $ireview '(없음 — 첫 검토)')
"@
      $r = Invoke-Agent (Get-RolePath '문항검토자.md') $in
      $ireview = $r.Text
      Write-Utf8 (Get-RunPath "문항v$(NN $iround)-검토.md") $ireview
      $verdict = Get-Verdict $ireview
      Write-Log "문항 v$iround 검토 완료 ($($r.Sec)초) — 판정 $verdict, Must-Fix $(Get-MustFixCount $ireview)개"

      if ($verdict -eq 'APPROVE') {
        $final = Write-View "■ 최종본 — 지문 v$pv 승인 · 문항 v$iround 승인" $marked (Get-Section $itemOut '2') (Get-Answers $itemOut)
        Write-Utf8 (Get-RunPath '최종_지문과문항.md') $final
        Write-Log "문항 APPROVE (v$iround). 최종_지문과문항.md 저장. 4단계 최종 검토로 넘어감."
        $finalStale = $true
        break
      }
      [void](Write-View "□ 작업 중 — 지문 v$pv 승인 · 문항 v$iround ($verdict, 다음 회차에서 수정)" $marked (Get-Section $itemOut '2') (Get-Answers $itemOut))
      $iround++
    }
  }

  # ════════ 4단계: 최종 검토 ════════
  #   구조·지문·문항 기준을 최종 세트에 다시 적용하고 오타·비문 등 형식까지 본다. 형식 교정본(### 6.)은 최종본에 바로 반영.
  if ($finalStale -and -not $halt) {
    if (Test-Stop) { Stop-Run '사용자가 정지함' "정지 요청으로 멈춤. (최종 검토는 '이어서 하기'로 진행)"; $halt = $true }
  }
  if ($finalStale -and -not $halt) {
    $fround = @(Get-ChildItem -LiteralPath $RunDir -Filter '최종검토v*.md').Count + 1
    Set-State "최종검토|$fround"
    Write-Log "최종 검토 v$fround 시작 (구조·지문·문항 기준 재적용 + 오타·비문 등 형식 점검)"
    $finalText = Read-Utf8 $finalFile
    $fp = Get-ViewParts $finalText
    $lastIt = Get-ChildItem -LiteralPath $RunDir -Filter '문항v*-제작.md' | Sort-Object Name | Select-Object -Last 1
    $itemFull = if ($lastIt) { Read-Utf8 $lastIt.FullName } else { '' }
    $metaF = Get-Section (Read-Utf8 $approvedFile) '1'
    $prevFr = Get-ChildItem -LiteralPath $RunDir -Filter '최종검토v*.md' | Sort-Object Name | Select-Object -Last 1
    $guideRef = ''
    foreach ($g in @(@('구조 검토 기준', '집필자_구조검토.md'), @('지문 검토 기준', '검토자.md'), @('문항 검토 기준', '문항검토자.md'))) {
      $guideRef += "`n## [$($g[0])] ($($g[1]))`n$(Read-Utf8 (Get-RolePath $g[1]))`n"
    }
    $in = @"
# 이번 출력 버전
최종 검토 v$fround

# 지문 유형
$format

# 소재 및 사용자 요청
$topic

# 필수 요구 사항 (사용자 — 최우선, 가장 먼저 확인)
$reqR

$(if ($userEdits) { $ueR } else { "# 사용자 직접 수정`n(없음)`n" })
# 문항 수 (고정)
$itemRule

# 검토 대상 최종본 (지문과문항 — 이 모양 그대로 ### 6. 교정본을 쓴다)
$finalText

# 지문 설계 메타데이터
$(Or-None $metaF '(없음)')

# 확정 지문 구조
$(Or-None $structure '(없음 — 구조 단계가 없던 이전 작업)')

# 샘플 구조 분석
$(Or-None $analysisText '(없음)')

# 참고 평가원 지문(샘플)
$sample

# 샘플 실측
$sampleProfile

# 최종본 지문 실측 (스크립트 계산)
$(Measure-Body $fp.passage)
$(Get-ParaProfile $fp.passage)

# 참고 샘플 문항
$(Or-None $sampleItems '(없음)')

# 마지막 문항 제작자 출력 (정답·해설 근거 확인용)
$(Or-None $itemFull '(없음)')

# 직전 최종 검토
$(if ($prevFr) { Read-Utf8 $prevFr.FullName } else { '(없음 — 첫 최종 검토)' })

# 참고: 각 단계 검토 지침 (최종본에 총체적으로 다시 적용할 기준)
$guideRef
"@
    $r = Invoke-Agent (Get-RolePath '최종검토자.md') $in
    $frText = $r.Text
    Write-Utf8 (Get-RunPath "최종검토v$(NN $fround).md") $frText
    $fv = if ($frText -match '(?i)Status\W{0,8}PASS') { 'PASS' } elseif ($frText -match '(?i)Status\W{0,8}FLAG') { 'FLAG' } else { '판정 불명' }
    $fixN = ([regex]::Matches((Get-Section $frText '5'), '(?m)^\s*\d+\.')).Count
    $issueN = ([regex]::Matches((Get-Section $frText '7'), '(?m)^\s*\d+\.')).Count
    # 교정본 반영: 지문·문항이 있고, 문항 수·정답이 그대로일 때만
    $cor = Get-ViewParts (Get-Section $frText '6')
    $applied = '교정본 없음'
    if ($cor.passage -and $cor.items) {
      if ((Get-ItemTotal $cor.items) -ne (Get-ItemTotal $fp.items)) { $applied = "교정본 반영 안 함 — 문항 수가 달라짐($(Get-ItemTotal $fp.items)→$(Get-ItemTotal $cor.items))" }
      elseif ($cor.answers -and $fp.answers -and (($cor.answers -replace '\s', '') -ne ($fp.answers -replace '\s', ''))) { $applied = "교정본 반영 안 함 — 정답이 달라짐($($fp.answers) → $($cor.answers))" }
      elseif ((Get-Norm $cor.passage) -eq (Get-Norm $fp.passage) -and (Get-Norm $cor.items) -eq (Get-Norm $fp.items)) { $applied = '교정할 형식 오류 없음' }
      else {
        $head = ($fp.head -replace '\s*·\s*최종 검토[^·]*$', '') + " · 최종 검토 v$fround 교정 반영"
        $ans = if ($fp.answers) { $fp.answers } else { $cor.answers }
        $finalText = Write-View $head $cor.passage $cor.items $ans
        Write-Utf8 $finalFile $finalText
        $applied = '형식 교정본을 최종본에 반영함'
      }
    }
    Write-Utf8 $frBaseFile (Get-TextHash (Read-Utf8 $finalFile))
    Write-Log "최종 검토 v$fround 완료 ($($r.Sec)초) — 판정 $fv, 형식 교정 ${fixN}건, 내용상 남은 문제 ${issueN}건 · $applied"
    $doneMsg = if ($fv -eq 'PASS') { "모든 단계 완료 — 최종 검토 v$fround 통과" } else { "모든 단계 완료 — 최종 검토 v$fround 에서 내용상 확인할 문제 ${issueN}건 (최종 검토 탭 참고)" }
    Stop-Run $doneMsg "모든 단계 완료. $doneMsg"
  } elseif (-not $halt -and (Test-Path -LiteralPath $finalFile)) {
    Stop-Run '모든 단계 완료' '모든 단계 완료 (최종본이 바뀌지 않아 최종 검토를 다시 하지 않음).'
  }
} catch {
  Write-Log "오류: $($_.Exception.Message)"
  Set-State "종료|오류: $($_.Exception.Message -replace '[\r\n|]', ' ')"
  exit 1
}
