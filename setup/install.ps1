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
    [switch]$WithLocalAI,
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
    $probe = switch ($feature) {
        'pdf' { 'import pymupdf; pymupdf.open().close()' }
        'ai' { 'import litert_lm; litert_lm.Engine' }
        default { 'from kiwipiepy import Kiwi; Kiwi().tokenize(''test'')' }
    }
    $argsText = '-I -B -X utf8 -c "import sys;sys.path.insert(0,sys.argv[1]);' + $probe + ';print(''OK'')" "' + $lib + '"'
    return "$(Invoke-Probe $python.Exe $argsText 90)" -match '(^|\n)OK$'
}
function Install-PythonFeature($python, [string]$lib, [string]$package) {
    if (-not (Invoke-Probe $python.Exe '-I -B -m pip --version' 60)) {
        & $python.Exe -I -m ensurepip --upgrade | Out-Host
        if ($LASTEXITCODE -ne 0) { throw 'Python pip 설치에 실패했습니다.' }
    }
    # 이 프로그램으로 시험한 판을 먼저 받고, 받을 수 없으면 최신 판을 받는다
    foreach ($spec in $package, ($package -replace '==.*$', '')) {
        Write-Host "프로그램 전용 폴더에 $spec 설치 중"
        & $python.Exe -I -X utf8 -m pip install --disable-pip-version-check --no-input --upgrade --target $lib --prefer-binary $spec | Out-Host
        if ($LASTEXITCODE -eq 0) { return }
    }
    throw "$package 설치에 실패했습니다."
}
$modelName = 'gemma-4-E2B-it.litertlm'
function Find-LocalModel([string]$target) {
    # 로컬검토.py가 찾는 곳과 같다
    foreach ($p in (Join-Path $env:ProgramData "DokseoAI\$modelName"), (Join-Path $target "로컬AI\$modelName"), (Join-Path $env:USERPROFILE "Downloads\$modelName")) {
        if (Test-Path -LiteralPath $p -PathType Leaf) { return $p }
    }
}
function Get-Shortcut([string]$path) { return (New-Object -ComObject WScript.Shell).CreateShortcut($path) }
function Find-ExistingInstall([string]$default, [string[]]$folders) {
    # 전에 다른 곳에 설치했으면 바로가기를 따라가 그곳을 업데이트한다
    if (Test-Path -LiteralPath (Join-Path $default '.install-state.json')) { return $default }
    foreach ($folder in $folders) {
        $path = Join-Path $folder '독서 지문 제작기.lnk'
        if (-not (Test-Path -LiteralPath $path)) { continue }
        $dir = (Get-Shortcut $path).WorkingDirectory
        if ($dir -and (Test-Path -LiteralPath (Join-Path $dir '.install-state.json'))) { return $dir }
    }
    return $default
}
function Get-ShortcutPath([string]$folder, [string]$target) {
    # 같은 이름의 바로가기가 다른 폴더의 프로그램을 열고 있으면 그것은 두고 이름을 달리한다
    $path = Join-Path $folder '독서 지문 제작기.lnk'
    if (Test-Path -LiteralPath $path) {
        $line = (Get-Shortcut $path).Arguments
        if ($line -match '-File "([^"]+)"' -and (Test-Path -LiteralPath $Matches[1]) -and
            -not $Matches[1].StartsWith($target + '\', [StringComparison]::OrdinalIgnoreCase)) { return (Join-Path $folder '독서 지문 제작기 (설치판).lnk') }
    }
    return $path
}
function Stop-IdleServer([string]$dir) {
    $find = { @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe' OR Name='python.exe' OR Name='py.exe'" |
        Where-Object { $_.CommandLine -and $_.ProcessId -ne $PID -and $_.CommandLine.IndexOf($dir + '\', [StringComparison]::OrdinalIgnoreCase) -ge 0 }) }
    $own = @(& $find)
    if (-not $own.Count) { return }
    $isServer = { $_.CommandLine.IndexOf($dir + '\server.ps1', [StringComparison]::OrdinalIgnoreCase) -ge 0 }
    if (@($own | Where-Object { -not (& $isServer) }).Count) {
        throw '프로그램이 지금 일하고 있습니다(제작·검토·추출 중이거나 로그인 창이 열려 있음). 끝나거나 [정지]한 뒤 Install.cmd를 다시 실행하세요. 바뀐 파일은 없습니다.'
    }
    # 화면 서버만 남아 있으면(창을 닫아도 10분쯤 남음) 끄고 진행한다. 작업 내용은 모두 파일에 있다
    foreach ($p in $own) { try { Stop-Process -Id $p.ProcessId -Force -ErrorAction Stop } catch { } }
    for ($n = 0; $n -lt 20 -and @(& $find).Count; $n++) { Start-Sleep -Milliseconds 250 }
    if (@(& $find).Count) { throw '켜져 있는 화면 서버를 끄지 못했습니다. 프로그램 창을 닫고 10분 뒤 다시 실행하세요.' }
    Write-Host '켜져 있던 화면 서버를 껐습니다. 열려 있는 프로그램 창은 닫고, 설치가 끝나면 바로가기로 다시 여세요.'
}
function Merge-Rules([string]$mine, [string]$new) {
    # 내 맞춤법 규칙: 새 기본 목록 뒤에 사용자가 적은 줄을 그대로 붙인다
    $have = @{}; foreach ($l in $new -split '\r?\n') { $have[$l.Trim()] = $true }
    $own = @($mine -split '\r?\n' | Where-Object { $_.Trim() -and -not $_.Trim().StartsWith('#') -and -not $have.ContainsKey($_.Trim()) })
    if (-not $own.Count) { return $new }
    return $new.TrimEnd() + "`r`n`r`n# ── 내가 적어 둔 규칙 (업데이트 때 옮김) ──`r`n" + ($own -join "`r`n") + "`r`n"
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
        $InstallDependencies = $WithGemini = $WithPdfLayout = $WithSpellKiwi = $WithLocalAI = $true
        Write-Host '독서 지문 제작기 설치·업데이트' -ForegroundColor Cyan
        Write-Host '프로그램 파일을 확인하고 없는 실행 도구만 내려받습니다. 잠시 기다려 주세요.'
    }
    if ($FilesOnly -and ($InstallDependencies -or $WithPdfLayout -or $WithSpellKiwi -or $WithLocalAI -or $WithGemini)) { throw 'FilesOnly는 의존성 설치 옵션과 함께 사용할 수 없습니다.' }
    $desktop = [Environment]::GetFolderPath('Desktop')
    $menu = Join-Path ([Environment]::GetFolderPath('Programs')) '독서 지문 제작기'
    if (-not $CheckOnly -and -not $PSBoundParameters.ContainsKey('InstallDir')) { $InstallDir = Find-ExistingInstall $InstallDir @($desktop, $menu) }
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
    if (-not (Test-Path -LiteralPath $manifestPath)) { throw '설치 목록이 없습니다. DokseoSetup-Windows.zip 전체의 압축을 푼 뒤 그 폴더의 Install.cmd를 실행하세요.' }
    $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($manifest.format -ne 1 -or -not $manifest.files.Count) { throw '지원하지 않는 설치 목록입니다.' }
    $seen = @{}
    foreach ($file in $manifest.files) {
        if ($seen.ContainsKey($file.path)) { throw "중복 설치 경로: $($file.path)" }; $seen[$file.path] = $true
        $src = Get-SafeChild $sourceRoot $file.path
        if (-not (Test-Path -LiteralPath $src -PathType Leaf)) { throw "파일이 빠졌습니다: $($file.path)" }
        if (-not ($CheckOnly -and $file.guide) -and (Get-Sha256 $src) -ne $file.sha256) { throw "파일이 손상되거나 바뀌었습니다: $($file.path)" }
        $destCheck = Get-SafeChild $target $file.path
        if (Test-Path -LiteralPath $destCheck -PathType Container) { throw "파일 위치에 폴더가 있습니다: $($file.path)" }
    }
    if (-not $CheckOnly) {
        if ($target -eq [IO.Path]::GetFullPath($sourceRoot).TrimEnd('\')) { throw '압축 해제한 폴더와 설치 폴더는 달라야 합니다.' }
        if (Test-Path -LiteralPath $target) {
            if (-not (Test-Path -LiteralPath (Join-Path $target '.install-state.json')) -and @(Get-ChildItem -LiteralPath $target -Force).Count) { throw '기존 폴더를 보호하기 위해 중단했습니다. 새 빈 경로를 지정하세요.' }
            Stop-IdleServer $target
        }
        New-Item -ItemType Directory -Path $target -Force | Out-Null
        $statePath = Get-SafeChild $target '.install-state.json'
        if (-not (Test-Path -LiteralPath $statePath)) {
            Write-JsonFile $statePath @{ status = 'installing'; package = $manifest.package }
        }
        $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
        $backup = Join-Path $target ('.setup-backups\' + $stamp)
        # 지침은 사용자가 고칠 수 있다. 고치지 않은 지침(예전에 나눠 준 판 그대로)은 새 지침으로 바꾼다
        $before = $null; $oldHash = @{}; $defaults = @{}
        $oldManifest = Join-Path $target 'setup\manifest.json'
        if (Test-Path -LiteralPath $oldManifest) {
            try { $before = Get-Content -LiteralPath $oldManifest -Raw -Encoding UTF8 | ConvertFrom-Json; foreach ($f in $before.files) { $oldHash[$f.path] = $f.sha256 } } catch { }
        }
        foreach ($file in $manifest.files) {
            if (-not $file.guide) { continue }
            $d = Get-SafeChild $target ('지침백업/기본/' + $file.path)
            if (Test-Path -LiteralPath $d -PathType Leaf) { $defaults[$file.path] = Get-Sha256 $d }
        }
        # 함께 넣은 한글 양식(전용 판): 이 PC에서 새로 넣은 양식이면 그대로 두고, 같은 양식이면 빠진 파일만 채운다
        $formMode = @{}
        foreach ($file in $manifest.files) {
            if (-not $file.form -or $file.path -ne ($file.form + '/.tr/source.xml')) { continue }
            $mine = Get-SafeChild $target $file.path
            $formMode[$file.form] = 'new'
            if (Test-Path -LiteralPath $mine -PathType Leaf) {
                $hash = Get-Sha256 $mine
                if ($hash -eq $file.sha256) { $formMode[$file.form] = 'same' }
                elseif ($hash -ne $oldHash[$file.path]) { $formMode[$file.form] = 'mine' }
            }
        }
        $written = @(); $kept = @(); $replaced = @()
        try {
            foreach ($file in $manifest.files) {
                $src = Get-SafeChild $sourceRoot $file.path
                $dest = Get-SafeChild $target $file.path
                $exists = Test-Path -LiteralPath $dest
                if ($file.form -and ($formMode[$file.form] -eq 'mine' -or ($exists -and $formMode[$file.form] -eq 'same'))) { continue }
                $merged = $null
                if ($exists) {
                    $hash = Get-Sha256 $dest
                    if ($hash -eq $file.sha256) { continue }
                    $untouched = $hash -eq $oldHash[$file.path] -or $hash -eq $defaults[$file.path] -or @($file.known) -contains $hash
                    if ($file.guide -and -not $untouched) {
                        $mine = [IO.File]::ReadAllText($dest)
                        if ($file.guide -eq 'rules') { $merged = Merge-Rules $mine ([IO.File]::ReadAllText($src)) }
                        elseif (-not @($file.need | Where-Object { $mine.IndexOf($_) -lt 0 }).Count) { $kept += $file.path; continue }
                        else {
                            # 새 프로그램이 읽는 제목이 빠져 있으면 새 지침을 쓰고, 고친 판은 지침백업에 둔다
                            $name = ($file.path -replace '^영역지침/', '' -replace '\.md$', '' -replace '/', '_') + "_내가고친판_$stamp.md"
                            $save = Get-SafeChild $target ('지침백업/' + $name)
                            New-Item -ItemType Directory -Path (Split-Path $save -Parent) -Force | Out-Null
                            Copy-Item -LiteralPath $dest -Destination $save
                            $replaced += "$($file.path) → 지침백업\$name"
                        }
                    }
                    $old = Get-SafeChild $backup $file.path
                    New-Item -ItemType Directory -Path (Split-Path $old -Parent) -Force | Out-Null
                    Copy-Item -LiteralPath $dest -Destination $old
                }
                $written += @{ Path = $dest; Relative = $file.path; Existed = $exists; Merged = ($null -ne $merged); Hash = $file.sha256 }
                New-Item -ItemType Directory -Path (Split-Path $dest -Parent) -Force | Out-Null
                if ($null -ne $merged) { [IO.File]::WriteAllText($dest, $merged, $utf8) }
                else { Copy-Item -LiteralPath $src -Destination $dest -Force; Unblock-File -LiteralPath $dest }
            }
            foreach ($item in $written) {
                if (-not $item.Merged -and (Get-Sha256 $item.Path) -ne $item.Hash) { throw "복사한 파일이 원본과 다릅니다: $($item.Relative)" }
            }
            # manifest 자체는 자기 해시 목록에 넣지 않는다.
            Copy-Item -LiteralPath $manifestPath -Destination (Join-Path $target 'setup\manifest.json') -Force
            Write-JsonFile $statePath @{ installed = (Get-Date -Format o); package = $manifest.package; version = $manifest.version; sourceRevision = $manifest.sourceRevision }
        } catch {
            foreach ($item in $written) {
                if ($item.Existed) { Copy-Item -LiteralPath (Get-SafeChild $backup $item.Relative) -Destination $item.Path -Force }
                elseif (Test-Path -LiteralPath $item.Path) { Remove-Item -LiteralPath $item.Path -Force }
            }
            throw
        }
        if (-not $NoShortcuts) {
            New-Item -ItemType Directory -Path $menu -Force | Out-Null
            New-AppShortcut (Get-ShortcutPath $desktop $target) (Join-Path $target '열기.ps1') $target
            New-AppShortcut (Get-ShortcutPath $menu $target) (Join-Path $target '열기.ps1') $target
            New-AppShortcut (Join-Path $menu 'Claude 로그인.lnk') (Join-Path $target 'setup\claude-login.ps1') $target
            if (Test-Path -LiteralPath (Join-Path $target 'setup\gemini-login.ps1')) {
                New-AppShortcut (Join-Path $menu 'Gemini 로그인.lnk') (Join-Path $target 'setup\gemini-login.ps1') $target
            }
        }
        $what = if ($before) { "업데이트 완료: $(if ($before.version) { $before.version } else { '이전 판' }) → $($manifest.version) (바뀐 파일 $($written.Count)개)" } else { "설치 완료: $($manifest.version)" }
        Write-Host $what -ForegroundColor Green
        Write-Host "설치 위치: $target"
        if ($before -and $written.Count) { Write-Host "바꾸기 전 파일 보관: .setup-backups\$stamp" }
        $mineForms = @($formMode.Keys | Where-Object { $formMode[$_] -eq 'mine' } | ForEach-Object { ($_ -split '/')[-1] })
        if ($mineForms.Count) { Write-Host "이 PC에서 넣은 한글 양식은 그대로 두었습니다: $($mineForms -join ', ')" -ForegroundColor Yellow }
        if ($kept.Count) { Write-Host "직접 고친 지침 $($kept.Count)개는 그대로 두었습니다(새 지침으로 바꾸려면 그 지침 창에서 [기본값으로 되돌리기]): $($kept -join ', ')" -ForegroundColor Yellow }
        if ($replaced.Count) { Write-Host "직접 고친 지침 $($replaced.Count)개는 새 프로그램과 맞지 않아 새 지침으로 바꾸고, 고친 판은 따로 두었습니다:" -ForegroundColor Yellow; $replaced | ForEach-Object { Write-Host "  $_" } }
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
    if ($CheckOnly -and ($InstallDependencies -or $WithPdfLayout -or $WithSpellKiwi -or $WithLocalAI -or $WithGemini)) { throw '점검 모드에서는 설치 옵션을 사용할 수 없습니다.' }
    Write-Host '[1/6] Python'
    if ($InstallDependencies -and -not $python) {
        try { Install-WinGetPackage 'Python.Python.3.13' } catch { Write-Warning $_.Exception.Message }
        $python = Find-Python
    }
    Write-Host '[2/6] Claude Code CLI'
    if ($InstallDependencies -and -not $claude) {
        try { Install-WinGetPackage 'Anthropic.ClaudeCode' } catch { Write-Warning $_.Exception.Message }
        $claude = Find-VerifiedCli claude
    }
    Write-Host '[3/6] Gemini (Antigravity CLI)'
    if ($WithGemini -and -not $gemini) {
        try { Install-WinGetPackage 'Google.AntigravityCLI' } catch { Write-Warning $_.Exception.Message }
        $gemini = Find-VerifiedCli agy
    }
    Write-Host '[4/6] PDF 읽기 및 조판'
    $lib = Get-SafeChild $target 'TR엔진\tr_lib'
    $pdf = Test-PythonFeature $python $lib pdf
    if ($WithPdfLayout -and $python -and -not $pdf) {
        try { Install-PythonFeature $python $lib 'PyMuPDF==1.28.2' } catch { Write-Warning $_.Exception.Message }
        $pdf = Test-PythonFeature $python $lib pdf
    }
    Write-Host '[5/6] 맞춤법 및 띄어쓰기 검사'
    $klib = Get-SafeChild $target '맞춤법\lib'
    $kiwi = Test-PythonFeature $python $klib kiwi
    if ($WithSpellKiwi -and $python -and -not $kiwi) {
        try { Install-PythonFeature $python $klib 'kiwipiepy==0.26.0' } catch { Write-Warning $_.Exception.Message }
        $kiwi = Test-PythonFeature $python $klib kiwi
    }
    Write-Host '[6/6] 빠른 검토의 로컬 AI'
    $alib = Get-SafeChild $target '로컬AI\lib'
    $ai = Test-PythonFeature $python $alib ai
    if ($WithLocalAI -and $python -and -not $ai) {
        try { Install-PythonFeature $python $alib 'litert-lm-api==0.21.0' } catch { Write-Warning $_.Exception.Message }
        $ai = Test-PythonFeature $python $alib ai
    }
    $model = Find-LocalModel $target
    if ($WithLocalAI -and -not $model) {
        # 설치 폴더나 ZIP 옆에 모델 파일을 함께 두었으면 프로그램 폴더로 옮겨 담는다
        foreach ($p in (Join-Path $sourceRoot $modelName), (Join-Path (Split-Path $sourceRoot -Parent) $modelName)) {
            if (-not $model -and (Test-Path -LiteralPath $p -PathType Leaf)) {
                Write-Host '로컬 AI 모델 파일을 복사하는 중(약 2.5GB)'
                try { Copy-Item -LiteralPath $p -Destination (Get-SafeChild $target "로컬AI\$modelName"); $model = Find-LocalModel $target } catch { Write-Warning $_.Exception.Message }
            }
        }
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
        localAI = $ai
        localAIModel = "$model"
        version = $manifest.version
    }
    if (-not $CheckOnly) { Write-JsonFile (Get-SafeChild $target '설치점검.json') $report }
    Write-Host ''
    foreach ($item in ([ordered]@{'Python'=$python.Version; 'Claude Code'=$claude.Version; 'Gemini (agy)'=$gemini.Version; 'PyMuPDF'=$pdf; 'Kiwi'=$kiwi; '로컬 AI 실행 도구'=$ai; '한컴 한글 (별도 설치)'=$hwp}).GetEnumerator()) {
        if ($item.Value) {
            $version = if ($item.Value -is [string]) { ' ' + $item.Value } else { '' }
            Write-Host ("  [확인] " + $item.Key + $version) -ForegroundColor Green
        } else { Write-Host ("  [미확인] " + $item.Key) -ForegroundColor Yellow }
    }
    if ($model) { Write-Host "  [확인] 로컬 AI 모델 $model" -ForegroundColor Green }
    else { Write-Host "  [선택] 로컬 AI 모델 없음 — $modelName(약 2.5GB)을 다운로드 폴더에 두면 켜집니다. 없어도 맞춤법 규칙 검사는 됩니다." }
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
    if (($WithGemini -and -not $gemini) -or ($WithPdfLayout -and -not $pdf) -or ($WithSpellKiwi -and -not $kiwi) -or ($WithLocalAI -and -not $ai)) {
        Write-Host '기본 설치는 마쳤으나 일부 기능이 준비되지 않았습니다. Install.cmd를 다시 실행해 보세요.' -ForegroundColor Yellow
        exit 3
    }
    Write-Host '필수 실행 환경 확인 완료' -ForegroundColor Green
    exit 0
} catch {
    Write-Host ('설치/점검 중단: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
