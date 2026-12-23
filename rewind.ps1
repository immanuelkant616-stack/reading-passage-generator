# 최종본·지문·문항을 앞 단계로 되돌리는 공통 함수.
#   server.ps1([↺ 단계 다시 하기]·채팅)과 loop.ps1(최종 검토 지적을 제작자에게 돌려보내기)이 함께 읽는다.
#   부르는 쪽에 Read-Shared·Write-Utf8·Get-Section이 먼저 있어야 한다.
$rwGroups = @{
  struct  = '^(구조v\d+-.+\.md|최종구조\.md)$'
  passage = '^(v\d+-.+\.md|최종지문\.md|최종지문_원본\.md)$'
  items   = '^문항v\d+-.+\.md$'
  final   = '^(최종_지문과문항\.md|최종검토v\d+\.md|최종검토_기준\.txt)$'
  hs      = '^(해설v\d+-.+\.md|최종_해설\.md|해설_기준\.txt)$'
  edits   = '^사용자수정\.md$'
}
$rwMarkRx = '([ⓐ-ⓩ㉠-㉯])\s*\|\s*찾을\s*구절\s*[:：]\s*「([^」]+)」\s*\|\s*표지\s*대상\s*[:：]\s*「([^」]+)」'
function New-RewindArchive([string]$dir, [string]$key, [string]$title) {
  $stamp = Get-Date -Format 'MMdd-HHmmss'
  $arc = Join-Path $dir "되돌림_$stamp"; $i = 1
  while (Test-Path -LiteralPath $arc) { $i++; $arc = Join-Path $dir "되돌림_${stamp}_$i" }
  New-Item -ItemType Directory -Force $arc | Out-Null
  Write-Utf8 (Join-Path $arc '되돌림_사유.txt') "$key`n$title ($(Get-Date -Format 'yyyy-MM-dd HH:mm'))"
  return $arc
}
# $groups·$names 파일은 보관 폴더로 옮기고, $copy 파일은 복사만 한다(그 자리에서 고쳐 쓸 파일)
function Move-RewindFiles([string]$dir, [string]$arc, [string[]]$groups, [string[]]$names, [string[]]$copy) {
  $n = 0
  foreach ($f in @(Get-ChildItem -LiteralPath $dir -File)) {
    if ($copy -contains $f.Name) { Copy-Item -LiteralPath $f.FullName -Destination (Join-Path $arc $f.Name) -Force; continue }
    $hit = $names -contains $f.Name
    foreach ($g in $groups) { if ($f.Name -match $rwGroups[$g]) { $hit = $true } }
    if ($hit) { Move-Item -LiteralPath $f.FullName -Destination (Join-Path $arc $f.Name) -Force; $n++ }
  }
  return $n
}
# 지문 단계에서 붙은 표지 글자(승인된 지문 판에 있던 것). 그 밖의 ㉠<…>·ⓐ<…> 표지는 문항 단계에서 붙은 것으로 본다
function Get-PassageMarkerChars([string]$dir) {
  $pv = [regex]::Match("$(Read-Shared (Join-Path $dir '최종지문.md'))", 'v(\d+)').Groups[1].Value
  $f = $(if ($pv) { Join-Path $dir ('v{0:D2}-집필.md' -f [int]$pv) } else { '' })
  if (-not $f -or -not (Test-Path -LiteralPath $f)) { return '㉠㉡㉢㉣㉤㉥㉦㉧㉨㉩㉪㉫㉬㉭㉮㉯' }
  return (-join @([regex]::Matches((Get-Section "$(Read-Shared $f)" '2'), '([ⓐ-ⓩ㉠-㉯])<') | ForEach-Object { $_.Groups[1].Value }))
}
# 지문에서 문항 단계 표지를 떼고, loop의 Apply-Markers가 같은 자리에 다시 붙일 '찾을 구절' 줄을 만든다.
# 구절은 앞 표지까지 붙은 중간본에서 한 번만 나오고, 구절 안에서 표지 대상이 처음 나오는 곳이 그 자리가 되게 잡는다.
function Split-ItemMarkers([string]$p, [string]$keep) {
  $sb = New-Object Text.StringBuilder; $last = 0; $cut = New-Object Collections.ArrayList
  foreach ($m in [regex]::Matches($p, '([ⓐ-ⓩ㉠-㉯])<([^<>\r\n]{1,80})>')) {
    $ch = $m.Groups[1].Value
    if ($keep.Contains($ch)) { continue }
    [void]$sb.Append($p.Substring($last, $m.Index - $last))
    [void]$cut.Add(@($ch, $m.Groups[2].Value, $sb.Length))
    [void]$sb.Append($m.Groups[2].Value); $last = $m.Index + $m.Length
  }
  [void]$sb.Append($p.Substring($last)); $s = $sb.ToString()
  $lines = @(); $t = $s; $shift = 0; $ord = [StringComparison]::Ordinal
  foreach ($c in $cut) {
    $mk = $c[0]; $tg = $c[1]; $pos = [int]$c[2] + $shift
    $a = $pos; $b = $pos + $tg.Length
    while ($true) {
      $ph = $t.Substring($a, $b - $a)
      if ($ph.Length -ge 6 -and $t.IndexOf($ph, $ord) -eq $a -and $t.IndexOf($ph, $a + 1, $ord) -lt 0) { break }
      if ($ph.Length -ge 40) { break }
      $canL = ($a -gt 0) -and ("`r`n" -notmatch [regex]::Escape([string]$t[$a - 1])) -and ($t.Substring($a - 1, $pos + $tg.Length - $a + 1).IndexOf($tg, $ord) -eq ($pos - $a + 1))
      $canR = ($b -lt $t.Length) -and ("`r`n" -notmatch [regex]::Escape([string]$t[$b]))
      if (-not $canL -and -not $canR) { break }
      if ($canL) { $a-- }; if ($canR) { $b++ }
    }
    $ph = $t.Substring($a, $b - $a)
    $lines += "  - $mk | 찾을 구절: 「$ph」 | 표지 대상: 「$tg」"
    $t = $t.Substring(0, $pos) + "$mk<$tg>" + $t.Substring($pos + $tg.Length)
    $shift += 3
  }
  return @{ Text = $s; Lines = $lines; Count = $cut.Count }
}
# 지금 지문을 검토 전인 새 지문 판으로 둔다(승인됐던 판을 틀로 쓰고 ### 2.만 바꿈)
function New-RewindPassage([string]$dir, [string]$text, [string]$why) {
  $lv = Get-LatestFile $dir 'v*-집필.md'
  $tn = $(if ($lv) { [int]([regex]::Match($lv.Name, '\d+').Value) } else { 0 }) + 1
  $tpl = "$(Read-Shared (Join-Path $dir '최종지문_원본.md'))"; if (-not $tpl.Trim() -and $lv) { $tpl = "$(Read-Shared $lv.FullName)" }
  $tpl = [regex]::Replace($tpl, '(?s)^\s*## \[(사용자 직접 수정|되돌림)[^\n]*\n+', '')
  $x = Set-Section $tpl '2' $text; if (-not $x) { $x = $tpl.TrimEnd() + "`n`n### 2. 지문 본문`n$text`n" }
  Write-Utf8 (Join-Path $dir ('v{0:D2}-집필.md' -f $tn)) ("## [되돌림 — 지문 v$tn] $why`n`n" + $x)
  return $tn
}
# 지금 문항을 검토 전인 새 문항 판으로 둔다(최근 문항 판을 틀로 쓰고 ### 2.·정답 분포·표지 제안 줄만 바꿈)
function New-RewindItems([string]$dir, [string]$items, [string]$answers, [string[]]$lines, [string]$why) {
  $li = Get-LatestFile $dir '문항v*-제작.md'
  $tn = $(if ($li) { [int]([regex]::Match($li.Name, '\d+').Value) } else { 0 }) + 1
  $raw = $(if ($li) { "$(Read-Shared $li.FullName)" } else { "### 1. 문항 세트 설계 총괄표`n- **문항 구성 및 정답 분포**: $answers`n`n### 2. 문항 본문`n`n### 3. 선지별 근거`n(되돌림으로 가져온 문항 — 근거표 없음)`n" })
  $raw = [regex]::Replace($raw, '(?s)^\s*## \[(사용자 직접 수정|되돌림)[^\n]*\n+', '')
  $t = Set-Section $raw '2' $items; if (-not $t) { $t = $raw.TrimEnd() + "`n`n### 2. 문항 본문`n$items`n" }
  if ($answers) { $t = [regex]::Replace($t, '(?m)(정답 분포\**\s*[:：]\s*\**\s*).+$', { param($m) $m.Groups[1].Value + $answers }, 1) }
  $blk = $(if ($lines.Count) { "- **지문 표지 추가 제안** (되돌림 — 지금 지문에서 문항 단계 표지를 떼어 다시 붙이는 줄):`n" + ($lines -join "`n") } else { '- **지문 표지 추가 제안**: 없음' })
  $m1 = [regex]::Match($t, '(?s)(###\s*1\.[^\r\n]*\r?\n)(.*?)(?=\r?\n###\s*\d+\.|\z)')
  if ($m1.Success) {
    $s1 = [regex]::Replace($m1.Groups[2].Value, '(?m)^[ \t]*-?[ \t]*[ⓐ-ⓩ㉠-㉯][ \t]*\|[ \t]*찾을[ \t]*구절[^\r\n]*\r?\n?', '')
    $rx = New-Object Text.RegularExpressions.Regex '(?m)^[^\r\n]*지문 표지 추가 제안[^\r\n]*$'
    if ($rx.IsMatch($s1)) { $s1 = $rx.Replace($s1, { param($m) $blk }, 1) } else { $s1 = $s1.TrimEnd() + "`n`n$blk`n" }
    $t = $t.Substring(0, $m1.Groups[2].Index) + $s1 + $t.Substring($m1.Groups[2].Index + $m1.Groups[2].Length)
  }
  Write-Utf8 (Join-Path $dir ('문항v{0:D2}-제작.md' -f $tn)) ("## [되돌림 — 문항 v$tn] $why`n`n" + $t)
  return $tn
}
# 승인된 지문(문항 단계의 기준)을 바꾼다
function Set-RewindApproved([string]$dir, [string]$passage, [string]$note) {
  $af = Join-Path $dir '최종지문_원본.md'; $raw = "$(Read-Shared $af)"
  $x = Set-Section $raw '2' $passage; if ($x) { Write-Utf8 $af $x }
  $ff = Join-Path $dir '최종지문.md'; $fr = "$(Read-Shared $ff)"
  if ($fr) { $hd = @(($fr -replace "`r`n", "`n") -split "`n" | Where-Object { $_.StartsWith('#') }) -join "`n"; Write-Utf8 $ff ($hd + "`n# $note`n`n" + $passage) }
}
# '### n.' 구역의 내용을 바꾼다 (없으면 $null)
function Set-Section([string]$text, [string]$num, [string]$body) {
  $rx = New-Object Text.RegularExpressions.Regex ("(?s)((?<![^\n])[ \t]*###\s*$num\.[^\r\n]*\r?\n)(.*?)(?=\r?\n###\s*\d+\.|\z)")
  $m = $rx.Match($text); if (-not $m.Success) { return $null }
  return $text.Substring(0, $m.Groups[2].Index) + $body + "`n" + $text.Substring($m.Groups[2].Index + $m.Groups[2].Length)
}
function Get-LatestFile([string]$dir, [string]$filter) { Get-ChildItem -LiteralPath $dir -Filter $filter -File | Sort-Object Name | Select-Object -Last 1 }
