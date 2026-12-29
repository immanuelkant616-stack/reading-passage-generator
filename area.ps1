# 영역(인문·사회·과학)마다 따로 둔 담당자 지침 — loop.ps1과 server.ps1이 함께 쓴다.
#   작업 폴더의 영역.txt(화면에서 고른 영역)를 보고, 담당자마다 영역지침\<영역>\<담당자>.md를 업무 지침으로 쓴다.
#   영역을 고르지 않은 작업(이 기능이 생기기 전 작업)과 영역이 따로 없는 담당자(문장 검토·자료 요약·대화)는 바깥 폴더의 지침을 쓴다.
$areaNames = [ordered]@{ '인문' = '인문'; '사회' = '사회'; '과학' = '과학·기술' }
$areaRoles = @('자료조사자.md', '구조설계자.md', '집필자_구조검토.md', '집필자.md', '검토자.md', '문항제작자.md', '문항풀이자.md', '문항검토자.md', '최종검토자.md', '해설작성자.md', '해설검토자.md')
$areaSingle = @{ '사회' = '단일 사례 적용형 — 4문항 세트'; '과학' = '단일 원리·응용형 — 4문항 세트' }

function Get-AreaOf([string]$dir) {
  $f = Join-Path $dir '영역.txt'; if (-not (Test-Path -LiteralPath $f)) { return '' }
  try { $a = [IO.File]::ReadAllText($f, [Text.Encoding]::UTF8).Trim() } catch { return '' }
  if ($areaNames.Contains($a)) { return $a }
  return ''
}
# '단일형'의 이름은 영역마다 다르다
function Get-AreaType([string]$format, [string]$area) {
  if ($format -like '단일*' -and $areaSingle.ContainsKey($area)) { return $areaSingle[$area] }
  return $format
}
# 그 영역의 담당자 지침 파일(프로그램 폴더에서 본 자리). 영역이 없거나 영역이 따로 없는 담당자면 바깥 폴더의 파일
function Get-AreaRoleFile([string]$area, [string]$name) {
  if ($areaNames.Contains($area) -and $areaRoles -contains $name) { return "영역지침\$area\$name" }
  return $name
}
# 실제로 읽을 지침. 파일이 지워졌으면 기본값 → 바깥 폴더의 공통 지침 순서로 대신한다
function Get-AreaRolePath([string]$area, [string]$name) {
  $f = Get-AreaRoleFile $area $name
  foreach ($p in $f, "지침백업\기본\$f") { $full = Join-Path $PSScriptRoot $p; if (Test-Path -LiteralPath $full) { return $full } }
  return (Join-Path $PSScriptRoot $name)
}
