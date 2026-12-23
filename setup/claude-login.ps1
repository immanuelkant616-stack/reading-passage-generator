$ErrorActionPreference = 'Stop'
try {
    . (Join-Path $PSScriptRoot 'runtime.ps1')
    $cli = Get-DokseoCli claude
    if (-not $cli) { throw 'Claude Code CLI가 없습니다. Install.cmd를 다시 실행하세요.' }
    Write-Host '브라우저에서 본인의 Claude 계정으로 로그인하세요. 인증정보는 설치 파일에 포함되지 않습니다.'
    & $cli auth login
    if ($LASTEXITCODE -ne 0) { throw 'Claude 로그인을 완료하지 못했습니다.' }
} catch { Write-Host $_.Exception.Message -ForegroundColor Red }
Read-Host 'Enter를 누르면 닫습니다' | Out-Null
