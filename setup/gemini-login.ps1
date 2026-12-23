$ErrorActionPreference = 'Stop'
try {
    Remove-Item Env:GEMINI_API_KEY -ErrorAction SilentlyContinue
    Remove-Item Env:GOOGLE_API_KEY -ErrorAction SilentlyContinue
    $env:PATH = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + (Join-Path $env:LOCALAPPDATA 'agy\bin') + ';' + (Join-Path $env:USERPROFILE '.local\bin') + ';' + $env:PATH
    $cli = $null
    foreach ($name in 'agy.exe', 'agy.cmd', 'agy') {
        $c = Get-Command $name -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($c -and (Test-Path -LiteralPath $c.Source)) { $cli = $c.Source; break }
    }
    if (-not $cli) {
        foreach ($cand in @(
            (Join-Path $env:LOCALAPPDATA 'agy\bin\agy.exe'),
            (Join-Path $env:USERPROFILE '.local\bin\agy.exe')
        )) {
            if (Test-Path -LiteralPath $cand) { $cli = $cand; break }
        }
    }
    if (-not $cli) {
        throw 'Google Antigravity CLI(agy)가 설치되어 있지 않습니다. 원클릭_설치.cmd를 먼저 실행하세요.'
    }
    Write-Host '============================================================' -ForegroundColor Cyan
    Write-Host '  Gemini(Antigravity) 구독 계정 로그인' -ForegroundColor Cyan
    Write-Host '============================================================' -ForegroundColor Cyan
    Write-Host '1. 브라우저에서 본인의 개인 Google 계정(무료 / AI Pro / AI Ultra)으로 로그인하세요.'
    Write-Host '2. 로그인이 끝나면 이 창에서 사용 가능한 모델 목록을 함께 확인합니다.'
    Write-Host ''
    & $cli auth login
    if ($LASTEXITCODE -ne 0) {
        Write-Host '대화형 모드로 로그인을 시도합니다. 로그인 후 /quit 또는 Ctrl+C로 종료하세요.' -ForegroundColor Yellow
        & $cli
    } else {
        Write-Host ''
        Write-Host '로그인 완료! 현재 계정에서 사용 가능한 모델 목록:' -ForegroundColor Green
        & $cli models
    }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
}
Read-Host 'Enter를 누르면 닫습니다' | Out-Null
