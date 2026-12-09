# 독서 지문 제작기 화면 — '독서 지문 제작기' 바로가기로 연다.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices;
public static class DpiUtil { [DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); }
'@
[DpiUtil]::SetProcessDPIAware() | Out-Null
[Windows.Forms.Application]::EnableVisualStyles()

$utf8 = New-Object System.Text.UTF8Encoding $false
$root = $PSScriptRoot
$results = Join-Path $root '결과'
New-Item -ItemType Directory -Force $results | Out-Null

$gfx = [Drawing.Graphics]::FromHwnd([IntPtr]::Zero); $S = $gfx.DpiX / 96; $gfx.Dispose()
function px([double]$n) { [int]($n * $S) }
function Pad([double]$l, [double]$t, [double]$r, [double]$b) { New-Object Windows.Forms.Padding((px $l), (px $t), (px $r), (px $b)) }
function Rgb([string]$hex) { [Drawing.ColorTranslator]::FromHtml($hex) }

$fontName = 'Malgun Gothic'
$fBase = New-Object Drawing.Font($fontName, 10)
$fHead = New-Object Drawing.Font($fontName, 12, [Drawing.FontStyle]::Bold)
$fHint = New-Object Drawing.Font($fontName, 9)
$fBtn = New-Object Drawing.Font($fontName, 11, [Drawing.FontStyle]::Bold)
$fText = New-Object Drawing.Font($fontName, 10.5)
$fView = New-Object Drawing.Font($fontName, 11)
$fViewUl = New-Object Drawing.Font($fontName, 11, [Drawing.FontStyle]::Underline)
$fViewBold = New-Object Drawing.Font($fontName, 11, [Drawing.FontStyle]::Bold)
$fStatus = New-Object Drawing.Font($fontName, 11, [Drawing.FontStyle]::Bold)

$colStart = Rgb '#2E7D32'; $colCont = Rgb '#1565C0'; $colStop = Rgb '#C62828'; $colOff = Rgb '#B8BEC8'

# ── 파일 도우미 ─────────────────────────────────────────────
function Read-Shared([string]$p) {
  if (-not (Test-Path -LiteralPath $p)) { return '' }
  try {
    $fs = [IO.File]::Open($p, [IO.FileMode]::Open, [IO.FileAccess]::Read, ([IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete))
    $sr = New-Object IO.StreamReader($fs, $utf8)
    try { return $sr.ReadToEnd() } finally { $sr.Close() }
  } catch { return $null }
}
function Write-Utf8([string]$p, [string]$t) { [IO.File]::WriteAllText($p, $t, $utf8) }
function To-Crlf([string]$t) { if ($null -eq $t) { return $null }; return ($t -replace "`r`n", "`n") -replace "`n", "`r`n" }
function Get-LatestRun { Get-ChildItem -LiteralPath $results -Directory | Sort-Object Name | Select-Object -Last 1 }
function Get-Versions([string]$dir, [string]$filter) {
  if (-not $dir) { return }
  Get-ChildItem -LiteralPath $dir -Filter $filter -ErrorAction SilentlyContinue |
    ForEach-Object { [int]([regex]::Match($_.Name, '\d+').Value) } | Sort-Object
}

# ── 화면 구성 ───────────────────────────────────────────────
$form = New-Object Windows.Forms.Form
$form.Text = '독서 지문 제작기  (지문 집필 ↔ 검토 → 문항 제작 ↔ 검토)'
$form.ClientSize = New-Object Drawing.Size((px 1360), (px 860))
$form.StartPosition = 'CenterScreen'
$form.Font = $fBase
$form.BackColor = Rgb '#F4F6F9'

$split = New-Object Windows.Forms.SplitContainer
$split.Dock = 'Fill'
$split.FixedPanel = 'Panel1'
$split.SplitterWidth = (px 6)
$form.Controls.Add($split)

$left = New-Object Windows.Forms.TableLayoutPanel
$left.Dock = 'Fill'; $left.ColumnCount = 1; $left.RowCount = 7
$left.Padding = Pad 14 8 10 10
[void]$left.ColumnStyles.Add((New-Object Windows.Forms.ColumnStyle([Windows.Forms.SizeType]::Percent, 100)))
foreach ($st in @(@('AutoSize', 0), @('Percent', 28), @('AutoSize', 0), @('Percent', 72), @('AutoSize', 0), @('AutoSize', 0), @('AutoSize', 0))) {
  [void]$left.RowStyles.Add((New-Object Windows.Forms.RowStyle([Windows.Forms.SizeType]$st[0], $st[1])))
}
$split.Panel1.Controls.Add($left)

function New-InputBox {
  $tb = New-Object Windows.Forms.TextBox
  $tb.Multiline = $true; $tb.AcceptsReturn = $true; $tb.ScrollBars = 'Vertical'; $tb.WordWrap = $true
  $tb.MaxLength = 0; $tb.Dock = 'Fill'; $tb.Font = $fText; $tb.Margin = Pad 0 2 0 6
  return $tb
}
function New-SmallButton([string]$text) {
  $b = New-Object Windows.Forms.Button
  $b.Text = $text; $b.AutoSize = $true; $b.Font = $fBase; $b.Margin = Pad 4 4 0 0
  $b.Padding = Pad 6 1 6 1
  return $b
}
function New-Header([string]$title, [string]$hint, [Windows.Forms.TextBox]$target) {
  $box = New-Object Windows.Forms.FlowLayoutPanel
  $box.FlowDirection = 'TopDown'; $box.AutoSize = $true; $box.WrapContents = $false; $box.Dock = 'Fill'; $box.Margin = Pad 0 8 0 0
  $row = New-Object Windows.Forms.FlowLayoutPanel
  $row.AutoSize = $true; $row.WrapContents = $false; $row.Margin = Pad 0 0 0 0
  $lb = New-Object Windows.Forms.Label
  $lb.Text = $title; $lb.AutoSize = $true; $lb.Font = $fHead; $lb.ForeColor = Rgb '#1A2B6D'; $lb.Margin = Pad 0 6 10 0
  $bp = New-SmallButton '붙여넣기'; $bp.Tag = $target
  $bp.Add_Click({ param($s, $e)
    if ([Windows.Forms.Clipboard]::ContainsText()) { $s.Tag.Focus(); $s.Tag.SelectedText = (To-Crlf ([Windows.Forms.Clipboard]::GetText())) }
    else { [void][Windows.Forms.MessageBox]::Show('클립보드에 복사된 글이 없습니다.', '붙여넣기') } })
  $bc = New-SmallButton '지우기'; $bc.Tag = $target
  $bc.Add_Click({ param($s, $e) if (-not $s.Tag.ReadOnly) { $s.Tag.Clear(); $s.Tag.Focus() } })
  $row.Controls.AddRange(@($lb, $bp, $bc))
  $hl = New-Object Windows.Forms.Label
  $hl.Text = $hint; $hl.AutoSize = $true; $hl.Font = $fHint; $hl.ForeColor = Rgb '#6B7280'; $hl.Margin = Pad 2 2 0 0
  $box.Controls.AddRange(@($row, $hl))
  return $box
}

$txtTopic = New-InputBox
$txtSample = New-InputBox
$left.Controls.Add((New-Header '① 이곳에 소재 입력' '주제·사상가·요청 사항  예) 주희의 이기론과 정약용의 성기호설, 난도 높게' $txtTopic), 0, 0)
$left.Controls.Add($txtTopic, 0, 1)
$left.Controls.Add((New-Header '② 이곳에 샘플 입력' '참고할 평가원 지문을 그대로 붙여 넣으세요 (비워 두면 일반 기출 수준 기준)' $txtSample), 0, 2)
$left.Controls.Add($txtSample, 0, 3)

# 설정 줄
$opt = New-Object Windows.Forms.FlowLayoutPanel
$opt.AutoSize = $true; $opt.Dock = 'Fill'; $opt.WrapContents = $true; $opt.Margin = Pad 0 2 0 4
function New-OptLabel([string]$t) { $l = New-Object Windows.Forms.Label; $l.Text = $t; $l.AutoSize = $true; $l.Margin = Pad 0 8 4 0; return $l }
$cmbType = New-Object Windows.Forms.ComboBox
$cmbType.DropDownStyle = 'DropDownList'; $cmbType.Width = (px 250); $cmbType.Margin = Pad 0 4 14 0
[void]$cmbType.Items.AddRange(@('자동 (소재에 적힌 대로)', '주제 통합형 (가)·(나) — 6문항', '단일 다관점 비교형 — 3~4문항'))
$cmbType.SelectedIndex = 0
$numMax = New-Object Windows.Forms.NumericUpDown
$numMax.Minimum = 0; $numMax.Maximum = 50; $numMax.Value = 5; $numMax.Width = (px 56); $numMax.Margin = Pad 0 4 4 0
$lblMaxHint = New-Object Windows.Forms.Label
$lblMaxHint.Text = '(0 = 정지할 때까지)'; $lblMaxHint.AutoSize = $true; $lblMaxHint.Font = $fHint; $lblMaxHint.ForeColor = Rgb '#6B7280'; $lblMaxHint.Margin = Pad 0 10 14 0
$cmbModel = New-Object Windows.Forms.ComboBox
$cmbModel.DropDownStyle = 'DropDownList'; $cmbModel.Width = (px 150); $cmbModel.Margin = Pad 0 4 14 0
[void]$cmbModel.Items.AddRange(@('기본 모델', 'opus', 'sonnet', 'haiku (시험용)'))
$cmbModel.SelectedIndex = 0
$opt.Controls.AddRange(@((New-OptLabel '지문 유형'), $cmbType, (New-OptLabel '모델'), $cmbModel, (New-OptLabel '단계별 최대 회차'), $numMax, $lblMaxHint))
$left.Controls.Add($opt, 0, 4)

# 큰 버튼 줄
$btnRow = New-Object Windows.Forms.FlowLayoutPanel
$btnRow.AutoSize = $true; $btnRow.Dock = 'Fill'; $btnRow.WrapContents = $true; $btnRow.Margin = Pad 0 6 0 6
function New-BigButton([string]$text, $color) {
  $b = New-Object Windows.Forms.Button
  $b.Text = $text; $b.Font = $fBtn; $b.Size = New-Object Drawing.Size((px 140), (px 54))
  $b.FlatStyle = 'Flat'; $b.FlatAppearance.BorderSize = 0; $b.ForeColor = [Drawing.Color]::White
  $b.BackColor = $color; $b.Tag = $color; $b.Margin = Pad 0 0 10 0; $b.Cursor = [Windows.Forms.Cursors]::Hand
  return $b
}
$btnStart = New-BigButton '▶ 시작' $colStart
$btnCont = New-BigButton '▶▶ 이어서 하기' $colCont
$btnStop = New-BigButton '■ 정지' $colStop
$btnRow.Controls.AddRange(@($btnStart, $btnCont, $btnStop))
$left.Controls.Add($btnRow, 0, 5)

# 상태 줄
$stat = New-Object Windows.Forms.FlowLayoutPanel
$stat.FlowDirection = 'TopDown'; $stat.AutoSize = $true; $stat.WrapContents = $false; $stat.Dock = 'Fill'
$lblStatus = New-Object Windows.Forms.Label
$lblStatus.AutoSize = $true; $lblStatus.MaximumSize = New-Object Drawing.Size((px 470), 0); $lblStatus.Font = $fStatus; $lblStatus.ForeColor = Rgb '#111827'
$lblRun = New-Object Windows.Forms.Label
$lblRun.AutoSize = $true; $lblRun.MaximumSize = New-Object Drawing.Size((px 470), 0); $lblRun.Font = $fHint; $lblRun.ForeColor = Rgb '#6B7280'; $lblRun.Margin = Pad 0 4 0 0
$btnFolder = New-SmallButton '결과 폴더 열기'; $btnFolder.Margin = Pad 0 6 0 0
$stat.Controls.AddRange(@($lblStatus, $lblRun, $btnFolder))
$left.Controls.Add($stat, 0, 6)

# 오른쪽: 결과 보기
$right = New-Object Windows.Forms.TableLayoutPanel
$right.Dock = 'Fill'; $right.ColumnCount = 1; $right.RowCount = 2; $right.Padding = Pad 6 8 12 10
[void]$right.ColumnStyles.Add((New-Object Windows.Forms.ColumnStyle([Windows.Forms.SizeType]::Percent, 100)))
[void]$right.RowStyles.Add((New-Object Windows.Forms.RowStyle([Windows.Forms.SizeType]::AutoSize)))
[void]$right.RowStyles.Add((New-Object Windows.Forms.RowStyle([Windows.Forms.SizeType]::Percent, 100)))
$split.Panel2.Controls.Add($right)

$bar = New-Object Windows.Forms.FlowLayoutPanel
$bar.AutoSize = $true; $bar.Dock = 'Fill'; $bar.WrapContents = $true
function New-VerCombo {
  $c = New-Object Windows.Forms.ComboBox
  $c.DropDownStyle = 'DropDownList'; $c.Width = (px 170); $c.Margin = Pad 0 6 16 0
  [void]$c.Items.Add('최신 (자동으로 따라감)'); $c.SelectedIndex = 0
  return $c
}
$lbPas = New-Object Windows.Forms.Label; $lbPas.Text = '지문 버전'; $lbPas.AutoSize = $true; $lbPas.Margin = Pad 0 10 6 0
$lbItem = New-Object Windows.Forms.Label; $lbItem.Text = '문항 버전'; $lbItem.AutoSize = $true; $lbItem.Margin = Pad 0 10 6 0
$cmbPas = New-VerCombo
$cmbItem = New-VerCombo
$bar.Controls.AddRange(@($lbPas, $cmbPas, $lbItem, $cmbItem))
$right.Controls.Add($bar, 0, 0)

$tabs = New-Object Windows.Forms.TabControl
$tabs.Dock = 'Fill'; $tabs.Font = $fText; $tabs.Padding = New-Object Drawing.Point((px 10), (px 5))

# 맨 왼쪽: 지문과 문항만 보는 정리본 (밑줄 표시)
$tpClean = New-Object Windows.Forms.TabPage; $tpClean.Text = '지문·문항'
$tpClean.Padding = Pad 14 10 4 8; $tpClean.BackColor = [Drawing.Color]::White
$rtbClean = New-Object Windows.Forms.RichTextBox
$rtbClean.Dock = 'Fill'; $rtbClean.ReadOnly = $true; $rtbClean.BackColor = [Drawing.Color]::White; $rtbClean.BorderStyle = 'None'
$rtbClean.Font = $fView; $rtbClean.DetectUrls = $false; $rtbClean.ScrollBars = 'Vertical'; $rtbClean.WordWrap = $true
$tpClean.Controls.Add($rtbClean); [void]$tabs.TabPages.Add($tpClean)

function New-ViewTab([string]$title) {
  $tp = New-Object Windows.Forms.TabPage; $tp.Text = $title
  $tb = New-Object Windows.Forms.TextBox
  $tb.Multiline = $true; $tb.ReadOnly = $true; $tb.ScrollBars = 'Vertical'; $tb.WordWrap = $true; $tb.MaxLength = 0
  $tb.Dock = 'Fill'; $tb.Font = $fView; $tb.BackColor = [Drawing.Color]::White; $tb.BorderStyle = 'None'
  $tp.Padding = Pad 10 8 4 8; $tp.BackColor = [Drawing.Color]::White
  $tp.Controls.Add($tb); [void]$tabs.TabPages.Add($tp)
  return @{ Page = $tp; Box = $tb }
}
$tPW = New-ViewTab '지문 제작'
$tPR = New-ViewTab '지문 검토'
$tIW = New-ViewTab '문항 제작'
$tIR = New-ViewTab '문항 검토'
$tLog = New-ViewTab '진행 기록'
$right.Controls.Add($tabs, 0, 1)

# ── 상태 ────────────────────────────────────────────────────
$script:proc = $null
$script:runDir = $null
$script:stopRequested = $false
$script:wasRunning = $false
$script:lastLog = $null
$script:verKey = $null
$script:cleanRaw = $null

function Test-Running { return ($null -ne $script:proc -and -not $script:proc.HasExited) }

function Set-Ui {
  $run = Test-Running
  foreach ($b in @($btnStart, $btnCont)) { $b.Enabled = -not $run; $b.BackColor = $(if ($run) { $colOff } else { $b.Tag }) }
  $btnStop.Enabled = $run; $btnStop.BackColor = $(if ($run) { $colStop } else { $colOff })
  if (-not $run) { $btnStop.Text = '■ 정지' }
  $txtTopic.ReadOnly = $run; $txtSample.ReadOnly = $run
  $cmbType.Enabled = -not $run; $numMax.Enabled = -not $run; $cmbModel.Enabled = -not $run
}

function Set-Box([Windows.Forms.TextBox]$tb, [string]$text, [bool]$toEnd) {
  $t = To-Crlf $text
  if ($tb.Text -ne $t) {
    $tb.Text = $t
    if ($toEnd) { $tb.SelectionStart = $tb.TextLength; $tb.ScrollToCaret() } else { $tb.SelectionStart = 0; $tb.ScrollToCaret() }
  }
}
function Set-Title($page, [string]$t) { if ($page.Text -ne $t) { $page.Text = $t } }

# 정리본 그리기: ㉠<구절>·ⓐ<말>은 밑줄, 제목 줄·[A]·<보기>는 굵게
function Render-Clean([string]$raw) {
  if ($null -eq $raw -or $raw -eq $script:cleanRaw) { return }
  $script:cleanRaw = $raw
  $src = $raw -replace "`r`n", "`n"
  $sb = New-Object Text.StringBuilder
  $ul = New-Object Collections.ArrayList
  $pos = 0
  foreach ($m in [regex]::Matches($src, '([ⓐ-ⓩ㉠-㉯])<([^<>\n]+)>')) {
    [void]$sb.Append($src.Substring($pos, $m.Index - $pos))
    [void]$sb.Append($m.Groups[1].Value)
    [void]$ul.Add(@($sb.Length, $m.Groups[2].Value.Length))
    [void]$sb.Append($m.Groups[2].Value)
    $pos = $m.Index + $m.Length
  }
  [void]$sb.Append($src.Substring($pos))
  $text = $sb.ToString()
  $rtbClean.SuspendLayout()
  $rtbClean.Text = $text
  $rtbClean.SelectAll(); $rtbClean.SelectionFont = $fView
  foreach ($u in $ul) { $rtbClean.Select($u[0], $u[1]); $rtbClean.SelectionFont = $fViewUl }
  foreach ($m in [regex]::Matches($text, '(?m)^(\[지문\]|\[문항\]|\[정답\]|[■□][^\n]*|\(가\)|\(나\))')) { $rtbClean.Select($m.Index, $m.Length); $rtbClean.SelectionFont = $fViewBold }
  foreach ($m in [regex]::Matches($text, '\[/?[AB]\]|<보기>|\[3점\]')) { $rtbClean.Select($m.Index, $m.Length); $rtbClean.SelectionFont = $fViewBold }
  $rtbClean.Select(0, 0)
  $rtbClean.ResumeLayout()
}

function Pick-Version([Windows.Forms.ComboBox]$cmb, $vers) {
  if ($vers.Count -eq 0) { return $null }
  $sel = $cmb.SelectedIndex
  if ($sel -le 0 -or $sel - 1 -ge $vers.Count) { return $vers[-1] }
  return $vers[$sel - 1]
}

function Show-Detail {
  $dir = $script:runDir
  if (-not $dir) { return }
  $running = Test-Running
  $st = Read-Shared (Join-Path $dir '상태.txt'); $parts = @('', '')
  if ($st) { $parts = @($st.Trim().Split('|')) + @('', '') }
  $phase = $parts[0]; $cur = $parts[1]

  # 정리본
  $view = Read-Shared (Join-Path $dir '지문과문항.md')
  if ($view) { Render-Clean $view }
  elseif ($null -ne $view) {
    # 이전 판에서 만든 작업에는 정리본 파일이 없으므로 지문 파일로 대신 보여 준다
    $old = Read-Shared (Join-Path $dir '최종지문.md')
    $lastP = @(Get-Versions $dir 'v*-집필.md')
    if ($old) {
      $ov = [regex]::Match($old, 'v(\d+)').Groups[1].Value
      Render-Clean ("□ 지문 v$ov 승인 — [이어서 하기]를 누르면 문항 제작이 시작됩니다`n`n[지문]`n`n" + (($old -split "`r?`n" | Where-Object { -not $_.StartsWith('#') }) -join "`n").Trim())
    } elseif ($lastP.Count) {
      $raw = Read-Shared (Join-Path $dir ('v{0:D2}-집필.md' -f $lastP[-1]))
      $m = [regex]::Match("$raw", '(?s)###\s*2\.[^\r\n]*\r?\n(.*?)(?=\r?\n###\s*\d+\.|\z)')
      Render-Clean ("□ 지문 v$($lastP[-1]) (승인 전)`n`n[지문]`n`n" + $(if ($m.Success) { $m.Groups[1].Value.Trim() } else { "$raw" }))
    } else { Render-Clean '(아직 지문이 없습니다. 지문 v1이 나오면 여기에 지문과 문항만 정리되어 보입니다.)' }
  }
  $final = (Test-Path -LiteralPath (Join-Path $dir '최종_지문과문항.md')) -and $view -and $view.StartsWith('■')
  Set-Title $tpClean $(if ($final) { '✔ 최종 지문·문항' } else { '지문·문항' })

  # 지문 제작·검토
  $pvs = @(Get-Versions $dir 'v*-집필.md')
  $v = Pick-Version $cmbPas $pvs
  $pOk = Test-Path -LiteralPath (Join-Path $dir '최종지문.md')
  if ($null -eq $v) {
    Set-Title $tPW.Page '지문 제작'; Set-Title $tPR.Page '지문 검토'
    Set-Box $tPW.Box $(if ($running -and $phase -eq '집필') { '(지문 v1을 쓰는 중입니다…)' } else { '(아직 지문이 없습니다)' }) $false
    Set-Box $tPR.Box '(아직 검토 의견이 없습니다)' $false
  } else {
    $nn = '{0:D2}' -f $v
    Set-Title $tPW.Page ("지문 제작 v$v" + $(if ($pOk -and $v -eq $pvs[-1]) { ' ✔' } else { '' }))
    Set-Title $tPR.Page "지문 검토 v$v"
    $d = Read-Shared (Join-Path $dir "v$nn-집필.md"); if ($null -ne $d) { Set-Box $tPW.Box $d $false }
    $r = Read-Shared (Join-Path $dir "v$nn-검토.md")
    if ($r) { Set-Box $tPR.Box $r $false }
    elseif ($null -ne $r) { Set-Box $tPR.Box $(if ($running -and $phase -eq '검토' -and $cur -eq "$v") { "(지문 v$v 검토 중입니다…)" } else { "(지문 v$v 은 아직 검토 전입니다)" }) $false }
  }

  # 문항 제작·검토
  $ivs = @(Get-Versions $dir '문항v*-제작.md')
  $w = Pick-Version $cmbItem $ivs
  if ($null -eq $w) {
    Set-Title $tIW.Page '문항 제작'; Set-Title $tIR.Page '문항 검토'
    Set-Box $tIW.Box $(if ($running -and $phase -eq '문항제작') { '(문항 v1을 만드는 중입니다…)' } else { '(지문이 승인되면 문항 제작이 시작됩니다)' }) $false
    Set-Box $tIR.Box '(아직 문항 검토 의견이 없습니다)' $false
  } else {
    $nn = '{0:D2}' -f $w
    Set-Title $tIW.Page ("문항 제작 v$w" + $(if ($final -and $w -eq $ivs[-1]) { ' ✔' } else { '' }))
    Set-Title $tIR.Page "문항 검토 v$w"
    $d = Read-Shared (Join-Path $dir "문항v$nn-제작.md"); if ($null -ne $d) { Set-Box $tIW.Box $d $false }
    $r = Read-Shared (Join-Path $dir "문항v$nn-검토.md")
    $s = Read-Shared (Join-Path $dir "문항v$nn-풀이.md")
    if ($null -ne $r -and $null -ne $s) {
      if ($r) { $txt = $r }
      elseif ($running -and $cur -eq "$w" -and $phase -eq '문항검토') { $txt = "(문항 v$w 검토 중입니다…)" }
      elseif ($running -and $cur -eq "$w" -and $phase -eq '블라인드풀이') { $txt = "(문항 v$w 블라인드 풀이 중입니다… 끝나면 검토가 이어집니다)" }
      else { $txt = "(문항 v$w 은 아직 검토 전입니다)" }
      if ($s) { $txt += "`n`n────────── 블라인드 풀이 (출제자 해설을 보지 않은 풀이자의 결과) ──────────`n`n" + $s }
      Set-Box $tIR.Box $txt $false
    }
  }
}

function Update-VersionLists {
  $dir = $script:runDir
  $pvs = @(Get-Versions $dir 'v*-집필.md'); $ivs = @(Get-Versions $dir '문항v*-제작.md')
  $key = "$dir|" + ($pvs -join ',') + '|' + ($ivs -join ',')
  if ($key -eq $script:verKey) { return }
  $script:verKey = $key
  foreach ($pair in @(@($cmbPas, $pvs, '지문'), @($cmbItem, $ivs, '문항'))) {
    $c = $pair[0]; $prev = $c.SelectedIndex
    $c.BeginUpdate(); $c.Items.Clear()
    [void]$c.Items.Add('최신 (자동으로 따라감)')
    foreach ($v in $pair[1]) { [void]$c.Items.Add("$($pair[2]) v$v") }
    $c.SelectedIndex = $(if ($prev -ge 0 -and $prev -lt $c.Items.Count) { $prev } else { 0 })
    $c.EndUpdate()
  }
}

function Format-Elapsed([string]$iso) {
  try { $el = (Get-Date) - [datetime]::Parse($iso) } catch { return '' }
  if ($el.TotalHours -ge 1) { return ('{0}시간 {1}분' -f [int][math]::Floor($el.TotalHours), $el.Minutes) }
  return ('{0}분 {1:D2}초' -f $el.Minutes, $el.Seconds)
}

$phaseText = @{
  '집필' = '1단계 · 지문 v{0} 집필 중…'
  '검토' = '1단계 · 지문 v{0} 검토 중…'
  '문항제작' = '2단계 · 문항 v{0} 제작 중…'
  '블라인드풀이' = '2단계 · 문항 v{0} 블라인드 풀이 중…'
  '문항검토' = '2단계 · 문항 v{0} 검토 중…'
}

function Refresh-View {
  $dir = $script:runDir
  if (-not $dir -or -not (Test-Path -LiteralPath $dir)) {
    $lblStatus.Text = '대기 중 — ① 소재와 ② 샘플을 넣고 [시작]을 누르세요.'
    $lblRun.Text = ''
    Render-Clean '(아직 작업이 없습니다. ① 소재와 ② 샘플을 넣고 [시작]을 누르세요.)'
    return
  }
  $running = Test-Running
  $lblRun.Text = '작업 폴더: 결과\' + (Split-Path $dir -Leaf)
  $st = Read-Shared (Join-Path $dir '상태.txt')
  $txt = '대기 중'
  if ($st) {
    $parts = $st.Trim().Split('|')
    if ($phaseText.ContainsKey($parts[0])) { $txt = '● ' + ($phaseText[$parts[0]] -f $parts[1]) + "  ($(Format-Elapsed $parts[-1]) 경과)" }
    elseif ($parts[0] -eq '준비') { $txt = '준비 중…' }
    elseif ($parts[0] -eq '종료') { $txt = "멈춤 — $($parts[1])" }
    if (-not $running -and $parts[0] -ne '종료' -and $script:wasRunning) { $txt = '작업이 예기치 않게 끝났습니다. [진행 기록]을 확인하세요.' }
    if (-not $running -and $parts[0] -ne '종료' -and -not $script:wasRunning) { $txt = '멈춤 — 이전 작업이 중간에 끊겼습니다. [이어서 하기]로 계속할 수 있습니다.' }
  }
  if ($running -and $script:stopRequested) { $txt += "`n정지 예약됨: 지금 단계가 끝나면 멈춥니다. 바로 멈추려면 [즉시 정지]." }
  if ($lblStatus.Text -ne $txt) { $lblStatus.Text = $txt }

  $log = Read-Shared (Join-Path $dir '진행기록.log')
  if ($null -ne $log -and $log -ne $script:lastLog) { Set-Box $tLog.Box $log $true; $script:lastLog = $log }
  Update-VersionLists
  Show-Detail
}

function Save-Inputs([string]$dir) {
  Write-Utf8 (Join-Path $dir '소재.md') $txtTopic.Text
  Write-Utf8 (Join-Path $dir '샘플.md') $txtSample.Text
  Write-Utf8 (Join-Path $dir '유형.txt') (@('자동', '주제 통합형 (가)·(나) — 6문항 세트', '단일 다관점 비교형 — 3~4문항 세트')[$cmbType.SelectedIndex])
}

function Load-Inputs([string]$dir) {
  $txtTopic.Text = To-Crlf (Read-Shared (Join-Path $dir '소재.md'))
  $txtSample.Text = To-Crlf (Read-Shared (Join-Path $dir '샘플.md'))
  $ty = Read-Shared (Join-Path $dir '유형.txt')
  $cmbType.SelectedIndex = $(if ($ty -like '주제*') { 1 } elseif ($ty -like '단일*') { 2 } else { 0 })
}

function Start-Loop([string]$dir, [bool]$cont) {
  $model = @('', 'opus', 'sonnet', 'haiku')[$cmbModel.SelectedIndex]
  $a = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -RunDir "{1}" -MaxRounds {2}' -f (Join-Path $root 'loop.ps1'), $dir, [int]$numMax.Value
  if ($model) { $a += " -Model $model" }
  if ($cont) { $a += ' -Continue' }
  $psi = New-Object Diagnostics.ProcessStartInfo 'powershell.exe', $a
  $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
  $script:runDir = $dir; $script:stopRequested = $false; $script:lastLog = $null; $script:verKey = $null; $script:cleanRaw = $null
  $script:proc = [Diagnostics.Process]::Start($psi)
  $script:wasRunning = $true
  $cmbPas.SelectedIndex = 0; $cmbItem.SelectedIndex = 0
  $tabs.SelectedIndex = 0
  Set-Ui; Refresh-View
}

function Stop-Now {
  if (Test-Running) { Start-Process -FilePath taskkill.exe -ArgumentList "/PID $($script:proc.Id) /T /F" -WindowStyle Hidden -Wait }
  if ($script:runDir) {
    $stopFile = Join-Path $script:runDir 'STOP'
    if (Test-Path -LiteralPath $stopFile) { Remove-Item -LiteralPath $stopFile -Force }
    [IO.File]::AppendAllText((Join-Path $script:runDir '진행기록.log'), "[$(Get-Date -Format 'HH:mm:ss')] 즉시 정지함 (진행 중이던 단계는 저장되지 않음)`r`n", $utf8)
    Write-Utf8 (Join-Path $script:runDir '상태.txt') "종료|즉시 정지함 — [이어서 하기]로 계속할 수 있음|$(Get-Date -Format o)"
  }
}

function Invoke-Safe([scriptblock]$sb) {
  try { & $sb } catch { [void][Windows.Forms.MessageBox]::Show("문제가 생겼습니다:`n$($_.Exception.Message)", '오류', 'OK', 'Error') }
}

# ── 버튼 동작 ───────────────────────────────────────────────
$btnStart.Add_Click({ Invoke-Safe {
  if (-not $txtTopic.Text.Trim()) { [void][Windows.Forms.MessageBox]::Show('① 소재를 먼저 입력해 주세요.', '시작'); $txtTopic.Focus(); return }
  if (-not $txtSample.Text.Trim()) {
    $r = [Windows.Forms.MessageBox]::Show("② 샘플이 비어 있습니다.`n샘플 없이 일반 기출 수준을 기준으로 시작할까요?", '시작', 'YesNo', 'Question')
    if ($r -ne 'Yes') { $txtSample.Focus(); return }
  }
  $first = ($txtTopic.Text.Trim() -split "`r?`n")[0]
  $slug = ($first -replace '[\\/:*?"<>|\t]', ' ').Trim()
  if ($slug.Length -gt 24) { $slug = $slug.Substring(0, 24).Trim() }
  $dir = Join-Path $results ((Get-Date -Format 'yyyyMMdd-HHmmss') + '_' + $slug)
  New-Item -ItemType Directory -Force $dir | Out-Null
  Save-Inputs $dir
  Start-Loop $dir $false
} })

$btnCont.Add_Click({ Invoke-Safe {
  $dir = $script:runDir
  if (-not $dir -or -not (Test-Path -LiteralPath $dir)) { $l = Get-LatestRun; if ($l) { $dir = $l.FullName } }
  if (-not $dir) { [void][Windows.Forms.MessageBox]::Show('이어서 할 작업이 없습니다. 먼저 [시작]을 눌러 주세요.', '이어서 하기'); return }
  $name = Split-Path $dir -Leaf
  if (Test-Path -LiteralPath (Join-Path $dir '최종_지문과문항.md')) {
    $r = [Windows.Forms.MessageBox]::Show("'$name' 작업은 지문과 문항이 모두 최종 승인되었습니다.`n문항을 한 번 더 다듬을까요?", '이어서 하기', 'YesNo', 'Question')
    if ($r -ne 'Yes') { return }
  }
  if (-not $txtTopic.Text.Trim()) { Load-Inputs $dir } else { Save-Inputs $dir }
  Start-Loop $dir $true
} })

$btnStop.Add_Click({ Invoke-Safe {
  if (-not (Test-Running)) { return }
  if (-not $script:stopRequested) {
    New-Item -ItemType File -Force (Join-Path $script:runDir 'STOP') | Out-Null
    $script:stopRequested = $true
    $btnStop.Text = '■ 즉시 정지'
    Refresh-View
  } else {
    Stop-Now
  }
} })

$btnFolder.Add_Click({ $t = $(if ($script:runDir -and (Test-Path -LiteralPath $script:runDir)) { $script:runDir } else { $results }); Start-Process explorer.exe "`"$t`"" })
$cmbPas.Add_SelectedIndexChanged({ Invoke-Safe { Show-Detail } })
$cmbItem.Add_SelectedIndexChanged({ Invoke-Safe { Show-Detail } })

$timer = New-Object Windows.Forms.Timer
$timer.Interval = 1000
$timer.Add_Tick({
  try {
    Refresh-View
    if ($script:wasRunning -and -not (Test-Running)) {
      $script:wasRunning = $false; $script:stopRequested = $false
      Set-Ui; Refresh-View
      [Media.SystemSounds]::Asterisk.Play()
    }
  } catch { }
})

$form.Add_Load({
  # 창이 모니터보다 크면 모니터 작업 영역에 맞춘다 (세로 모니터 대응)
  $wa = [Windows.Forms.Screen]::FromPoint([Windows.Forms.Cursor]::Position).WorkingArea
  $w = [Math]::Min($form.Width, [int]($wa.Width * 0.96)); $h = [Math]::Min($form.Height, [int]($wa.Height * 0.92))
  $form.Size = New-Object Drawing.Size($w, $h)
  $form.Location = New-Object Drawing.Point(($wa.X + [int](($wa.Width - $w) / 2)), ($wa.Y + [int](($wa.Height - $h) / 2)))
  $split.Panel1MinSize = (px 420)
  $split.SplitterDistance = [Math]::Max((px 490), [Math]::Min((px 540), [int]($w * 0.42)))
})
$form.Add_FormClosing({ param($s, $e)
  if (Test-Running) {
    $r = [Windows.Forms.MessageBox]::Show("작업이 진행 중입니다.`n`n예: 즉시 정지하고 닫기`n아니요: 작업은 계속 돌게 두고 창만 닫기 (다시 열면 이어서 볼 수 있음)", '닫기', 'YesNoCancel', 'Question')
    if ($r -eq 'Yes') { Stop-Now } elseif ($r -eq 'Cancel') { $e.Cancel = $true }
  }
})

# ── 시작 시: 가장 최근 작업을 불러오고, 돌고 있으면 다시 연결 ──
$latest = Get-LatestRun
if ($latest) {
  $script:runDir = $latest.FullName
  Load-Inputs $latest.FullName
  $pidText = Read-Shared (Join-Path $latest.FullName 'pid.txt')
  $st = Read-Shared (Join-Path $latest.FullName '상태.txt')
  if ($pidText -and $st -and -not $st.StartsWith('종료')) {
    try {
      $p = [Diagnostics.Process]::GetProcessById([int]$pidText.Trim())
      if ($p.ProcessName -like 'powershell*') { $script:proc = $p; $script:wasRunning = $true }
    } catch { }
  }
}
Set-Ui
Refresh-View
$timer.Start()
[Windows.Forms.Application]::Run($form)
