#requires -Version 5.1
[CmdletBinding()]
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'DokseoPassageGenerator'),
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
    # server.ps1과 동일한 탐색 우선순위를 사용한다.
    $candidates = @("$env:LOCALAPPDATA\Programs\Python\Launcher\py.exe", "$env:WINDIR\py.exe")
    foreach ($name in 'py.exe', 'python.exe') {
        $c = Get-Command $name -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($c) { $candidates += $c.Source }
    }
    foreach ($exe in $candidates | Select-Object -Unique) {
        if (-not (Test-Path -LiteralPath $exe)) { continue }
        if ((Split-Path $exe -Leaf) -eq 'python.exe' -and $exe -like '*\WindowsApps\*') { continue }
        $pre = if ((Split-Path $exe -Leaf) -eq 'py.exe') { '-3 ' } else { '' }
        $out = Invoke-Probe $exe ($pre + '-I -c "import sys,json;print(json.dumps(dict(exe=sys.executable,version=list(sys.version_info[:3]))))"')
        if (-not $out) { return $null }
        try { $info = $out | ConvertFrom-Json } catch { return $null }
        if ([int]$info.version[0] -ne 3 -or [int]$info.version[1] -lt 11) { return $null }
        return @{ Exe = $info.exe; Version = ($info.version -join '.') }
    }
    return $null
}
function Find-Claude {
    $c = Get-Command claude.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    $path = if ($c) { $c.Source } else { Join-Path $env:USERPROFILE '.local\bin\claude.exe' }
    if (Test-Path -LiteralPath $path) {
        $v = Invoke-Probe $path '--version'
        if ($v) { return @{ Exe = $path; Version = $v } }
    }
    return $null
}
function Install-WinGetPackage([string]$id) {
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if (-not $winget) { throw 'WinGet가 없습니다. INSTALL.txt의 수동 설치 링크를 이용한 뒤 설치를 다시 실행하세요.' }
    Write-Host "공식 WinGet 패키지 설치: $id (약관·관리자 요청은 화면에서 확인하세요.)"
    # 약관을 대신 승인하지 않는다. 사용자가 해당 설치 화면에서 확인한다.
    & $winget.Source install --id $id --exact --source winget --scope user
    if ($LASTEXITCODE -ne 0) { throw "패키지 설치를 완료하지 못했습니다: $id (코드 $LASTEXITCODE)" }
    Refresh-ToolPath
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
    if ($FilesOnly -and ($InstallDependencies -or $WithPdfLayout -or $WithSpellKiwi)) { throw 'FilesOnly는 의존성 설치 옵션과 함께 사용할 수 없습니다.' }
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
    $python = Find-Python; $claude = Find-Claude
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
    if ($CheckOnly -and ($InstallDependencies -or $WithPdfLayout -or $WithSpellKiwi)) { throw '환경 점검 모드에서는 설치 옵션을 사용할 수 없습니다.' }
    if ($InstallDependencies) {
        if (-not $python) { Install-WinGetPackage 'Python.Python.3.13'; $python = Find-Python }
        if (-not $claude) { Install-WinGetPackage 'Anthropic.ClaudeCode'; $claude = Find-Claude }
    }
    if ($WithPdfLayout) {
        if (-not $python) { throw '먼저 Python 3.11 이상을 설치하세요.' }
        $lib = Get-SafeChild $target 'TR엔진\tr_lib'
        & $python.Exe -I -m pip install --target $lib PyMuPDF
        if ($LASTEXITCODE -ne 0) { throw 'PyMuPDF 설치를 완료하지 못했습니다.' }
    }
    if ($WithSpellKiwi) {
        if (-not $python) { throw '먼저 Python 3.11 이상을 설치하세요.' }
        $lib = Get-SafeChild $target '맞춤법\lib'
        & $python.Exe -I -m pip install --target $lib kiwipiepy
        if ($LASTEXITCODE -ne 0) { throw 'Kiwi 형태소 분석기 설치를 완료하지 못했습니다.' }
    }
    $hwp = $null -ne [Type]::GetTypeFromProgID('HWPFrame.HwpObject')
    $pdf = $false; $kiwi = $false
    if ($python) {
        $lib = Get-SafeChild $target 'TR엔진\tr_lib'
        $code = "import sys;sys.path.insert(0," + (ConvertTo-Json $lib -Compress) + ");import fitz;print('OK')"
        $pdf = (Invoke-Probe $python.Exe ('-I -c "' + ($code -replace '"', '\"') + '"')) -eq 'OK'
        $klib = Get-SafeChild $target '맞춤법\lib'
        $kcode = "import sys;sys.path.insert(0," + (ConvertTo-Json $klib -Compress) + ");import kiwipiepy;print('OK')"
        $kiwi = (Invoke-Probe $python.Exe ('-I -c "' + ($kcode -replace '"', '\"') + '"')) -eq 'OK'
    }
    $report = [ordered]@{ package = $manifest.package; python = $(if ($python) { $python.Version } else { '없음 또는 3.11 미만' }); claudeCli = $(if ($claude) { $claude.Version } else { '없음' }); claudeLogin = '별도 로그인 필요/이 도구는 인증 상태를 확인하지 않음'; hancom = $hwp; pdfLayout = $pdf; spellKiwi = $kiwi }
    if (-not $CheckOnly) { Write-JsonFile (Get-SafeChild $target '설치점검.json') $report }
    Write-Host ($report | ConvertTo-Json) -ForegroundColor Cyan
    Write-Host 'Claude 로그인: 시작 메뉴 > 독서 지문 제작기 > Claude 로그인'
    Write-Host '한컴 한글이 없으면 문제지·해설지 HWP/PDF 추출 기능을 사용할 수 없습니다.'
    if (-not $python -or -not $claude) { Write-Host '파일은 설치되었으나 필수 실행 환경이 준비되지 않았습니다. INSTALL.txt를 확인하세요.' -ForegroundColor Yellow; exit 2 }
    Write-Host '필수 실행 파일 확인 완료. 본인 Claude 계정으로 로그인한 뒤 바탕화면 바로가기로 실행하세요.' -ForegroundColor Green
    exit 0
} catch {
    Write-Host ('설치/점검 중단: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
