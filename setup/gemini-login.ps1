$ErrorActionPreference = 'Stop'
try {
    Remove-Item Env:GEMINI_API_KEY -ErrorAction SilentlyContinue
    Remove-Item Env:GOOGLE_API_KEY -ErrorAction SilentlyContinue
    $env:PATH = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + (Join-Path $env:LOCALAPPDATA 'agy\bin') + ';' + (Join-Path $env:USERPROFILE '.local\bin') + ';' + $env:PATH
    . (Join-Path $PSScriptRoot 'runtime.ps1')
    $cli = Get-DokseoCli agy
    if (-not $cli) { throw 'Antigravity CLI가 없습니다. Install.cmd를 다시 실행하세요.' }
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
