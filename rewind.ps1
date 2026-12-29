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
$rwMarkRx = '([ⓐ-ⓩ㉠-㉯▣])\s*\|\s*찾을\s*구절\s*[:：]\s*「([^」]+)」\s*\|\s*표지\s*대상\s*[:：]\s*「([^」]+)」'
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
# ── 네모 표지 ▣<표현> (12-29) ──────────────────────────────────
#   발문이 지문의 특정 표현을 묻는 문항(예: '개화'에 대한 이해로 가장 적절한 것은?)이면, 그 표현이 지문에 가장 먼저 나온 자리에 네모를 붙인다.
#   AI가 자리를 고르지 않고 여기서 정한다. 화면은 네모로 그리고, 한글 파일은 글자 테두리(실선 0.1mm)로 만든다.
$bxAbout = '에\s*(?:대한|관한|대해|대하여|관해|관하여)(?!\s*(?:비판|반박|반론))'
$bxOf = '의\s*(?:의미|뜻|개념|특징|특성|성격|기능|역할|원리|본질|의의|조건|사례)'
$bxQ = '[\u2018\x27](?<t>[^\u2018\u2019\x27\u201C\u201D\x22<>\r\n]{1,24})[\u2019\x27]'
$bxJosa = '(?:이란|이라는|이라고|이라|이며|이고|이다|이나|이자|인|란|라는|라고|라|으로써|으로서|으로|로써|로서|로|에서|에게|에는|에도|에|의|은|는|이|가|을|를|와|과|도|만|보다|부터|까지|마다|처럼|조차|뿐|들)'
# 발문 → [{No; T = 표현; G = '가'|'나'|''(발문이 '(나)의 X'처럼 글을 정했을 때)}]
function Get-BoxTerms([string]$items) {
  $out = @()
  foreach ($line in ($items -split "`r?`n")) {
    $m = [regex]::Match($line, '^\s*\**\s*(\d{1,2})\s*[.．]\s*(\S.*)$'); if (-not $m.Success -or $line -notmatch '[?？]') { continue }
    $no = [int]$m.Groups[1].Value; $st = $m.Groups[2].Value -replace '\*\*', ''
    if ($st -match '문맥|바꿔 쓰|사전적') { continue }
    $grp = { param($pre) $g = [regex]::Match($pre, '\(([가-하])\)[^()\u2018\u2019\x27]{0,12}$'); if ($g.Success) { $g.Groups[1].Value } else { '' } }
    $n0 = $out.Count
    foreach ($q in [regex]::Matches($st, '▣<(?<t>[^<>\r\n]{1,24})>')) { $out += @{ No = $no; T = $q.Groups['t'].Value.Trim(); G = (& $grp $st.Substring(0, $q.Index)) } }   # 이미 네모를 친 발문
    $st = [regex]::Replace($st, '<\s*보\s*기\s*>\s*(?:의|에서|에\s*\S+)?\s*' + $bxQ, '<보기>')   # <보기>에 나온 말은 지문 표지와 상관없다
    foreach ($q in [regex]::Matches($st, "$bxQ(?:\s*(?:과|와|,|·|및)\s*$bxQ)*\s*(?:$bxAbout|$bxOf)")) {
      foreach ($c in $q.Groups['t'].Captures) { $out += @{ No = $no; T = $c.Value.Trim(); G = (& $grp $st.Substring(0, $q.Index)) } }
    }
    foreach ($q in [regex]::Matches($st, '\[(?!\d점|[A-Z]\]|/)(?<t>[^\[\]\r\n]{2,24})\](?=\s*(?:에|의|을|를|와|과|,))')) { $out += @{ No = $no; T = $q.Groups['t'].Value.Trim(); G = (& $grp $st.Substring(0, $q.Index)) } }
    if ($out.Count -gt $n0) { continue }
    # 따옴표 없이 발문 첫머리에 쓴 표현(예: 개화에 대한 이해로 …). 지문에 그대로 있을 때만 붙는다
    $h = [regex]::Match($st, '^(?:(?:윗글|\([가-하]\))(?:의|에서|에\s*(?:나타난|제시된|나오는|언급된))?\s*)*')
    $q = [regex]::Match($st.Substring($h.Length), "^(?<t>[^\u2018\u2019\x27\x22\u201C\u201D<>\[\]㉠-㉻ⓐ-ⓩ?]{2,24}?)\s*$bxAbout\s*(?:이해|설명|서술|진술|추론|탐구)")
    if ($q.Success) {
      $t = $q.Groups['t'].Value.Trim()
      if ($t -notmatch '윗글|다음|보기|글쓴이|필자|학생|밑줄|^[이그저]\s|(?:입장|견해|관점|주장|이유|질문|내용|글)$') { $out += @{ No = $no; T = $t; G = (& $grp $h.Value); Loose = $true } }
    }
  }
  return ,$out
}
# 지문에서 표현이 처음 나온 자리(없으면 $null). '개화파'처럼 더 긴 낱말 속은 건너뛴다
function Find-BoxSpot([string]$p, [string]$term, [string]$grp) {
  $a = 0; $b = $p.Length
  if ($grp) {
    $h = [regex]::Match($p, "(?m)^\s*\($grp\)"); if ($h.Success) { $a = $h.Index + $h.Length; $x = ([regex]'(?m)^\s*\([가-하]\)').Match($p, $a); if ($x.Success) { $b = $x.Index } }
  }
  $rx = [regex]('(?<![가-힣A-Za-z0-9])' + [regex]::Escape($term) + "(?=[^가-힣A-Za-z0-9]|$|$bxJosa{1,3}(?![가-힣]))")
  $m = $rx.Match($p, $a)
  if ($m.Success -and $m.Index -lt $b) { return $m }
  return $null
}
# 지문에 네모가 붙은 표현을 묻는 발문에도 같은 네모를 친다(평가원처럼 작은따옴표 대신 네모). 지문에 네모가 없는 말의 ▣는 따옴표로 되돌린다
function Add-StemBoxes([string]$items, [string]$marked) {
  $terms = @{}
  foreach ($x in (Get-BoxTerms $items)) {
    $ts = @($x.T); if ($x.Loose -and -not $marked.Contains("▣<$($x.T)>")) { $ts = @([regex]::Split($x.T, '\s*[,·]\s*|(?<=\S)[와과]\s+') | Where-Object { $_ }) }
    foreach ($t in $ts) { if (-not $terms[$x.No]) { $terms[$x.No] = @() }; if ($terms[$x.No] -cnotcontains $t) { $terms[$x.No] += $t } }
  }
  $r = foreach ($line in ($items -split "`n")) {
    $m = [regex]::Match($line, '^\s*\**\s*(\d{1,2})\s*[.．]\s*\S')
    if ($m.Success -and $line -match '[?？]' -and $terms[[int]$m.Groups[1].Value]) {
      foreach ($t in $terms[[int]$m.Groups[1].Value]) {
        $e = [regex]::Escape($t); $to = "▣<$t>".Replace('$', '$$')
        if (-not $marked.Contains("▣<$t>")) { $line = $line.Replace("▣<$t>", "$([char]0x2018)$t$([char]0x2019)"); continue }
        if ($line.Contains("▣<$t>")) { continue }
        $rx = [regex]"[\u2018\x27]\s*$e\s*[\u2019\x27]|\*\*\[$e\]\*\*|\[$e\]"
        if ($rx.IsMatch($line)) { $line = $rx.Replace($line, $to, 1) }
        else { $line = ([regex]"(?<![가-힣A-Za-z0-9<])$e(?=[^가-힣A-Za-z0-9]|$bxJosa{1,3}(?![가-힣]))").Replace($line, $to, 1) }
      }
    }
    $line
  }
  return (@($r) -join "`n")
}
# 문항 제작 출력(### 2.)의 발문을 고친 글. 바뀐 것이 없으면 그대로
function Set-StemBoxes([string]$itemOut, [string]$marked) {
  if ($itemOut -match '^\s*## \[사용자 직접 수정' -or $itemOut -notmatch '(?m)^[ \t]*###\s*2\.') { return $itemOut }
  $a = Get-Section $itemOut '2'; $b = Add-StemBoxes $a $marked
  if ($a -ceq $b) { return $itemOut }
  $x = Set-Section $itemOut '2' $b; if ($x) { return $x } else { return $itemOut }
}
function Add-PassageBoxes([string]$passage, [string]$items) {
  $p = $passage; $log = @(); $seen = @{}
  foreach ($x in (Get-BoxTerms $items)) {
    $t = $x.T; if (-not $t -or $seen["$($x.G)|$t"]) { continue }; $seen["$($x.G)|$t"] = 1
    if ($p.Contains("▣<$t>")) { $log += "▣: 「$t」($($x.No)번) 이미 네모가 있음"; continue }
    $p = $p.Replace("**[$t]**", $t).Replace("[$t]", $t)
    $terms = @($t)
    if ($x.Loose -and -not (Find-BoxSpot $p $t $x.G)) { $terms = @([regex]::Split($t, '\s*[,·]\s*|(?<=\S)[와과]\s+') | Where-Object { $_ }); if ($terms.Count -lt 2 -or @($terms | Where-Object { $_.Length -lt 2 -or -not (Find-BoxSpot $p $_ $x.G) }).Count) { continue } }
    foreach ($w in $terms) {
      if ($p.Contains("▣<$w>")) { continue }
      $m = Find-BoxSpot $p $w $x.G
      if (-not $m) { $log += "▣: 「$w」($($x.No)번 발문)이 지문에 그대로 나오지 않아 네모를 붙이지 않음"; continue }
      if ($m.Index -ge 2 -and $p.Substring($m.Index - 2, 2) -match '^[ⓐ-ⓩ㉠-㉯]<$' -and $p.Substring($m.Index + $w.Length, 1) -eq '>') { $log += "▣: 「$w」($($x.No)번)에는 이미 $($p[$m.Index - 2]) 표지가 있어 네모를 붙이지 않음"; continue }
      $p = $p.Substring(0, $m.Index) + "▣<$w>" + $p.Substring($m.Index + $w.Length)
      $log += "▣: 「$w」($($x.No)번 발문이 묻는 표현) — 지문에 처음 나온 자리에 네모"
    }
  }
  return @{ Text = $p; Log = $log }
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
  # ㉠<…> 안에 든 네모는 먼저 뗀다(발문에 따라 다시 붙는다)
  $p = [regex]::Replace($p, '[ⓐ-ⓩ㉠-㉯]<[^<>\r\n]*(?:▣<[^<>\r\n]*>[^<>\r\n]*)+>', [Text.RegularExpressions.MatchEvaluator] { param($m) [regex]::Replace($m.Value, '▣<([^<>]*)>', '$1') })
  $sb = New-Object Text.StringBuilder; $last = 0; $cut = New-Object Collections.ArrayList
  foreach ($m in [regex]::Matches($p, '([ⓐ-ⓩ㉠-㉯▣])<([^<>\r\n]{1,80})>')) {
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
    $s1 = [regex]::Replace($m1.Groups[2].Value, '(?m)^[ \t]*-?[ \t]*[ⓐ-ⓩ㉠-㉯▣][ \t]*\|[ \t]*찾을[ \t]*구절[^\r\n]*\r?\n?', '')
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
