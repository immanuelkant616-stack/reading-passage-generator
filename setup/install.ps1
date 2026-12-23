#requires -Version 5.1
[CmdletBinding()]
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'DokseoPassageGenerator'),
    [switch]$OneClick,
    [switch]$WithGemini,
    [switch]$Interactive,
    [switch]$InstallDependencies,
    [switch]$WithPdfLayout,
    [switch]$WithSpellKiwi,
    [switch]$NoShortcuts,
    [switch]$FilesOnly,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$sourceRoot = Split-Path -Parent $PSScriptRoot
$utf8 = New-Object Text.UTF8Encoding($false)

function Write-JsonFile($path, $value) {
    [IO.File]::WriteAllText($path, ($value | ConvertTo-Json -Depth 8), $utf8)
}
function Get-Sha256([string]$path) {
    $stream = [IO.File]::OpenRead($path)
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return (-join ($sha.ComputeHash($stream) | ForEach-Object { $_.ToString('x2') })) }
    finally { $stream.Dispose(); $sha.Dispose() }
}
function Get-SafeChild([string]$root, [string]$relative) {
    if ([IO.Path]::IsPathRooted($relative) -or $relative -match '(^|[\\/])\.\.([\\/]|$)' -or $relative.Contains(':')) {
        throw "설치 목록의 경로가 올바르지 않습니다: $relative"
    }
    $base = [IO.Path]::GetFullPath($root).TrimEnd('\') + '\'
    $child = [IO.Path]::GetFullPath((Join-Path $root $relative))
    if (-not $child.StartsWith($base, [StringComparison]::OrdinalIgnoreCase)) { throw '설치 폴더 밖 경로입니다.' }
    # 연결된 디렉터리를 통해 설치 폴더 밖에 쓰는 것을 막는다.
    $cursor = $child
    while ($cursor) {
        if (Test-Path -LiteralPath $cursor) {
            if ((Get-Item -LiteralPath $cursor -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw "연결된 경로에는 설치할 수 없습니다: $cursor"
            }
        }
        $parent = Split-Path -Parent $cursor
        if ($parent -eq $cursor) { break }; $cursor = $parent
    }
    return $child
}
function Invoke-Probe([string]$exe, [string]$arguments, [int]$seconds = 15) {
    $psi = New-Object Diagnostics.ProcessStartInfo $exe, $arguments
    $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    try {
        $p = [Diagnostics.Process]::Start($psi)
        $stdout = $p.StandardOutput.ReadToEndAsync(); $stderr = $p.StandardError.ReadToEndAsync()
        if (-not $p.WaitForExit($seconds * 1000)) { $p.Kill(); return $null }
        if ($p.ExitCode -ne 0) { return $null }
        return $stdout.Result.Trim()
    } catch { return $null }
}
function Refresh-ToolPath {
    $env:PATH = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + $env:PATH
    $env:PATH += ';' + (Join-Path $env:USERPROFILE '.local\bin')
}
function Find-Python {
    # 3.13용 Windows 패키지를 우선 사용한다. py 기본 버전이 호환되지 않아도 다음 후보를 확인한다.
    $candidates = @("$env:LOCALAPPDATA\Programs\Python\Python313\python.exe", "$env:ProgramFiles\Python313\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Launcher\py.exe", "$env:WINDIR\py.exe")
    foreach ($name in 'py.exe', 'python.exe') {
        $c = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($c) { $candidates += $c.Source }
    }
    foreach ($exe in $candidates | Select-Object -Unique) {
        if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { continue }
        if ($exe -like '*\WindowsApps\python.exe') { continue }
        $pre = if ((Split-Path $exe -Leaf) -eq 'py.exe') { '-3 ' } else { '' }
        $out = Invoke-Probe $exe ($pre + '-I -B -c "import sys,json,struct;print(json.dumps(dict(exe=sys.executable,version=list(sys.version_info[:3]),bits=8*struct.calcsize(''P''))))"')
        if (-not $out) { continue }
        try { $info = $out | ConvertFrom-Json } catch { continue }
        if ($info.bits -ne 64 -or $info.version[0] -ne 3 -or $info.version[1] -lt 11) { continue }
        if ($OneClick -and $info.version[1] -gt 14) { continue }
        if (-not (Test-Path -LiteralPath $info.exe -PathType Leaf)) { continue }
        return @{ Exe = $info.exe; Version = ($info.version -join '.') }
    }
}
function Find-VerifiedCli([string]$name) {
    $path = Get-DokseoCli $name
    if (-not $path) { return }
    if ($path -like '*.cmd') {
        $v = Invoke-Probe "$env:WINDIR\System32\cmd.exe" ('/d /s /c ""' + $path + '" --version"')
    } else { $v = Invoke-Probe $path '--version' 30 }
    if ($v) { return @{ Exe = $path; Version = ($v -split '\r?\n')[0] } }
}
function Install-WinGetPackage([string]$id) {
    $winget = Get-Command winget.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $winget) { throw 'WinGet가 없습니다. Microsoft Store에서 앱 설치 관리자를 설치하거나 업데이트한 후 Install.cmd를 다시 실행하세요.' }
    Write-Host "WinGet 설치 중 — $id"
    & $winget.Source install --id $id --exact --source winget --scope user --silent | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "$id 설치 실패 (코드 $LASTEXITCODE). 인터넷 연결과 앱 설치 관리자 상태를 확인하세요." }
    Refresh-ToolPath
}
function Test-PythonFeature($python, [string]$lib, [string]$feature) {
    if (-not $python) { return $false }
    $probe = if ($feature -eq 'pdf') { 'import pymupdf; pymupdf.open().close()' }
             else { 'from kiwipiepy import Kiwi; Kiwi().tokenize(''test'')' }
    $argsText = '-I -B -X utf8 -c "import sys;sys.path.insert(0,sys.argv[1]);' + $probe + ';print(''OK'')" "' + $lib + '"'
    return (Invoke-Probe $python.Exe $argsText 60) -eq 'OK'
}
function Install-PythonFeature($python, [string]$lib, [string]$package) {
    if (-not (Invoke-Probe $python.Exe '-I -B -m pip --version')) {
        & $python.Exe -I -m ensurepip --upgrade | Out-Host
        if ($LASTEXITCODE -ne 0) { throw 'Python pip 설치에 실패했습니다.' }
    }
    Write-Host "프로그램 전용 폴더에 $package 설치 중"
    & $python.Exe -I -X utf8 -m pip install --disable-pip-version-check --no-input --upgrade --target $lib --prefer-binary $package | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "$package 설치에 실패했습니다." }
}
function New-AppShortcut([string]$path, [string]$script, [string]$working) {
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($path)
    $link.TargetPath = "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe"
    $link.Arguments = '-NoProfile -ExecutionPolicy Bypass -STA -File "' + $script + '"'
    $link.WorkingDirectory = $working
    $icon = Join-Path $working '화면\icon.ico'
    if (Test-Path -LiteralPath $icon) { $link.IconLocation = $icon }
    $link.Save()
}

try {
    if ($env:OS -ne 'Windows_NT' -or $PSVersionTable.PSEdition -ne 'Desktop') { throw 'Windows PowerShell 5.1에서 실행하세요.' }
    if ($OneClick) {
        if ($Interactive -or $CheckOnly -or $FilesOnly) { throw '자동 설치와 다른 설치 모드를 함께 사용할 수 없습니다.' }
        $InstallDependencies = $WithGemini = $WithPdfLayout = $WithSpellKiwi = $true
        Write-Host '독서 지문 제작기 자동 설치' -ForegroundColor Cyan
        Write-Host '프로그램 파일을 확인하고 필요한 실행 도구를 내려받습니다. 잠시 기다려 주세요.'
    }
    if ($FilesOnly -and ($InstallDependencies -or $WithPdfLayout -or $WithSpellKiwi -or $WithGemini)) { throw 'FilesOnly는 의존성 설치 옵션과 함께 사용할 수 없습니다.' }
    $target = [IO.Path]::GetFullPath($InstallDir).TrimEnd('\')
    if ($CheckOnly -and -not $PSBoundParameters.ContainsKey('InstallDir')) { $target = $sourceRoot }
    if ($target -eq [IO.Path]::GetPathRoot($target).TrimEnd('\')) { throw '드라이브 루트에는 설치할 수 없습니다.' }
    if ($Interactive -and -not $CheckOnly) {
        Write-Host '독서 지문 제작기 설치' -ForegroundColor Cyan
        Write-Host "기본 설치 위치: $target"
        $choice = Read-Host '다른 위치를 원하면 전체 경로 입력 (Enter: 기본 위치)'
        if ($choice.Trim()) { $target = [IO.Path]::GetFullPath($choice.Trim()).TrimEnd('\') }
    }
    $manifestPath = Get-SafeChild $sourceRoot 'setup\manifest.json'
    if (-not (Test-Path -LiteralPath $manifestPath)) { throw '설치 목록이 없습니다. tools/build_installer.py로 만든 설치 ZIP 전체를 압축 해제하세요.' }
    $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($manifest.format -ne 1 -or -not $manifest.files.Count) { throw '지원하지 않는 설치 목록입니다.' }
    $seen = @{}
    foreach ($file in $manifest.files) {
        if ($seen.ContainsKey($file.path)) { throw "중복 설치 경로: $($file.path)" }; $seen[$file.path] = $true
        $src = Get-SafeChild $sourceRoot $file.path
        if (-not (Test-Path -LiteralPath $src -PathType Leaf)) { throw "파일이 빠졌습니다: $($file.path)" }
        if (-not ($CheckOnly -and $file.preserve) -and (Get-Sha256 $src) -ne $file.sha256) { throw "파일이 손상되거나 바뀌었습니다: $($file.path)" }
        $destCheck = Get-SafeChild $target $file.path
        if (Test-Path -LiteralPath $destCheck -PathType Container) { throw "파일 위치에 폴더가 있습니다: $($file.path)" }
    }
    if (-not $CheckOnly) {
        if ($target -eq [IO.Path]::GetFullPath($sourceRoot).TrimEnd('\')) { throw '압축 해제한 폴더와 설치 폴더는 달라야 합니다.' }
        if (Test-Path -LiteralPath $target) {
            if (-not (Test-Path -LiteralPath (Join-Path $target '.install-state.json')) -and @(Get-ChildItem -LiteralPath $target -Force).Count) { throw '기존 폴더를 보호하기 위해 중단했습니다. 새 빈 경로를 지정하세요.' }
            $running = @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -and $_.CommandLine.IndexOf($target + '\', [StringComparison]::OrdinalIgnoreCase) -ge 0 })
            if ($running.Count) { throw '설치된 프로그램이 실행 중입니다. 작업과 서버를 종료한 뒤 다시 실행하세요. INSTALL.txt를 참고하세요.' }
        }
        New-Item -ItemType Directory -Path $target -Force | Out-Null
        $statePath = Get-SafeChild $target '.install-state.json'
        if (-not (Test-Path -LiteralPath $statePath)) {
            Write-JsonFile $statePath @{ status = 'installing'; package = $manifest.package }
        }
        $backup = Join-Path $target ('.setup-backups\' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
        $written = @()
        try {
            foreach ($file in $manifest.files) {
                $dest = Get-SafeChild $target $file.path
                $exists = Test-Path -LiteralPath $dest
                # 사용자 지침은 설치 시 한 번만 넣고 재설치 때 유지한다.
                if ($exists -and ($file.preserve -eq $true)) { continue }
                if ($exists) {
                    $old = Get-SafeChild $backup $file.path
                    New-Item -ItemType Directory -Path (Split-Path $old -Parent) -Force | Out-Null
                    Copy-Item -LiteralPath $dest -Destination $old
                }
                $written += @{ Path = $dest; Relative = $file.path; Existed = $exists }
                New-Item -ItemType Directory -Path (Split-Path $dest -Parent) -Force | Out-Null
                Copy-Item -LiteralPath (Get-SafeChild $sourceRoot $file.path) -Destination $dest -Force
                Unblock-File -LiteralPath $dest
            }
            # manifest 자체는 자기 해시 목록에 넣지 않는다.
            Copy-Item -LiteralPath $manifestPath -Destination (Join-Path $target 'setup\manifest.json') -Force
            Write-JsonFile $statePath @{ installed = (Get-Date -Format o); package = $manifest.package; sourceRevision = $manifest.sourceRevision }
        } catch {
            foreach ($item in $written) {
                if ($item.Existed) { Copy-Item -LiteralPath (Get-SafeChild $backup $item.Relative) -Destination $item.Path -Force }
                elseif (Test-Path -LiteralPath $item.Path) { Remove-Item -LiteralPath $item.Path -Force }
            }
            throw
        }
        if (-not $NoShortcuts) {
            $desktop = [Environment]::GetFolderPath('Desktop')
            $menu = Join-Path ([Environment]::GetFolderPath('Programs')) '독서 지문 제작기'
            New-Item -ItemType Directory -Path $menu -Force | Out-Null
            New-AppShortcut (Join-Path $desktop '독서 지문 제작기.lnk') (Join-Path $target '열기.ps1') $target
            New-AppShortcut (Join-Path $menu '독서 지문 제작기.lnk') (Join-Path $target '열기.ps1') $target
            New-AppShortcut (Join-Path $menu 'Claude 로그인.lnk') (Join-Path $target 'setup\claude-login.ps1') $target
            if (Test-Path -LiteralPath (Join-Path $target 'setup\gemini-login.ps1')) {
                New-AppShortcut (Join-Path $menu 'Gemini 로그인.lnk') (Join-Path $target 'setup\gemini-login.ps1') $target
            }
        }
        Write-Host "프로그램 파일 설치 완료: $target" -ForegroundColor Green
    }
    if ($FilesOnly) { Write-Host '파일만 설치했습니다. 실행 환경 설치·로그인은 별도로 진행하세요.'; exit 0 }
    Refresh-ToolPath
    . (Join-Path $sourceRoot 'setup\runtime.ps1')
    $python = Find-Python
    $claude = Find-VerifiedCli claude
    $gemini = Find-VerifiedCli agy
    if ($Interactive -and -not $CheckOnly) {
        if (-not $python -or -not $claude) {
            $answer = Read-Host '없는 Python/Claude CLI를 WinGet로 설치할까요? (Y/N)'
            if ($answer -match '^[Yy]$') { $InstallDependencies = $true }
        }
        $answer = Read-Host '[A] 대괄호 배치용 PyMuPDF도 설치할까요? (Y/N)'
        if ($answer -match '^[Yy]$') { $WithPdfLayout = $true }
        $answer = Read-Host '내장 맞춤법 검사(토큰 0)의 띄어쓰기 판단용 Kiwi 형태소 분석기(약 200MB)도 설치할까요? (Y/N)'
        if ($answer -match '^[Yy]$') { $WithSpellKiwi = $true }
    }
    if ($CheckOnly -and ($InstallDependencies -or $WithPdfLayout -or $WithSpellKiwi -or $WithGemini)) { throw '점검 모드에서는 설치 옵션을 사용할 수 없습니다.' }
    Write-Host '[1/5] Python'
    if ($InstallDependencies -and -not $python) {
        try { Install-WinGetPackage 'Python.Python.3.13' } catch { Write-Warning $_.Exception.Message }
        $python = Find-Python
    }
    Write-Host '[2/5] Claude Code CLI'
    if ($InstallDependencies -and -not $claude) {
        try { Install-WinGetPackage 'Anthropic.ClaudeCode' } catch { Write-Warning $_.Exception.Message }
        $claude = Find-VerifiedCli claude
    }
    Write-Host '[3/5] Gemini (Antigravity CLI)'
    if ($WithGemini -and -not $gemini) {
        try { Install-WinGetPackage 'Google.AntigravityCLI' } catch { Write-Warning $_.Exception.Message }
        $gemini = Find-VerifiedCli agy
    }
    Write-Host '[4/5] PDF 읽기 및 조판'
    $lib = Get-SafeChild $target 'TR엔진\tr_lib'
    $pdf = Test-PythonFeature $python $lib pdf
    if ($WithPdfLayout -and $python -and -not $pdf) {
        try { Install-PythonFeature $python $lib 'PyMuPDF>=1.24' } catch { Write-Warning $_.Exception.Message }
        $pdf = Test-PythonFeature $python $lib pdf
    }
    Write-Host '[5/5] 맞춤법 및 띄어쓰기 검사'
    $klib = Get-SafeChild $target '맞춤법\lib'
    $kiwi = Test-PythonFeature $python $klib kiwi
    if ($WithSpellKiwi -and $python -and -not $kiwi) {
        try { Install-PythonFeature $python $klib 'kiwipiepy>=0.25' } catch { Write-Warning $_.Exception.Message }
        $kiwi = Test-PythonFeature $python $klib kiwi
    }
    $hwp = $null -ne [Type]::GetTypeFromProgID('HWPFrame.HwpObject')
    $report = [ordered]@{
        package = $manifest.package
        python = $python.Version
        pythonExe = $python.Exe
        claudeCli = $claude.Version
        antigravityCli = $gemini.Version
        hancom = $hwp
        pdfLayout = $pdf
        spellKiwi = $kiwi
    }
    if (-not $CheckOnly) { Write-JsonFile (Get-SafeChild $target '설치점검.json') $report }
    Write-Host ''
    foreach ($item in ([ordered]@{'Python'=$python.Version; 'Claude Code'=$claude.Version; 'Gemini (agy)'=$gemini.Version; 'PyMuPDF'=$pdf; 'Kiwi'=$kiwi; '한컴 한글 (별도 설치)'=$hwp}).GetEnumerator()) {
        if ($item.Value) {
            $version = if ($item.Value -is [string]) { ' ' + $item.Value } else { '' }
            Write-Host ("  [확인] " + $item.Key + $version) -ForegroundColor Green
        } else { Write-Host ("  [미확인] " + $item.Key) -ForegroundColor Yellow }
    }
    if (-not $hwp) { Write-Host 'HWP·PDF 출력에는 한컴 한글이 필요합니다. 지문 제작과 검토는 한글 없이도 가능합니다.' }
    if (-not $python -or -not $claude) {
        Write-Host '필수 도구가 준비되지 않았습니다. 위의 오류와 INSTALL.txt를 확인하고 Install.cmd를 다시 실행하세요.' -ForegroundColor Red
        exit 2
    }
    if (-not $CheckOnly -and -not $NoShortcuts) {
        Write-Host '처음 사용하면 시작 메뉴 > 독서 지문 제작기 > Claude 로그인을 실행하세요.'
        if ($gemini) { Write-Host 'Gemini도 사용하려면 같은 메뉴에서 Gemini 로그인을 실행하세요.' }
        Write-Host '실행 방법은 바탕화면의 독서 지문 제작기 바로가기를 두 번 클릭하는 것입니다.'
    }
    if (($WithGemini -and -not $gemini) -or ($WithPdfLayout -and -not $pdf) -or ($WithSpellKiwi -and -not $kiwi)) {
        Write-Host '기본 설치는 마쳤으나 일부 기능이 준비되지 않았습니다. Install.cmd를 다시 실행해 보세요.' -ForegroundColor Yellow
        exit 3
    }
    Write-Host '필수 실행 환경 확인 완료' -ForegroundColor Green
    exit 0
} catch {
    Write-Host ('설치/점검 중단: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
