# 설치 직후 PATH가 갱신되지 않은 탐색기에서도 같은 실행 파일을 찾는다.
function Get-DokseoCli([ValidateSet('claude','agy')][string]$Name) {
    $paths = @()
    $command = Get-Command "$Name.exe" -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($command) { $paths += $command.Source }
    $paths += "$env:LOCALAPPDATA\Microsoft\WinGet\Links\$Name.exe"
    $paths += "$env:USERPROFILE\.local\bin\$Name.exe"
    if ($Name -eq 'agy') {
        $paths += "$env:LOCALAPPDATA\agy\bin\agy.exe"
        $paths += "$env:LOCALAPPDATA\Programs\antigravity\agy.exe"
    }
    foreach ($path in $paths) {
        if (Test-Path -LiteralPath $path -PathType Leaf) { return $path }
    }
    if ($Name -eq 'agy') {
        $cmd = Get-Command agy.cmd -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($cmd) { return $cmd.Source }
    }
}
