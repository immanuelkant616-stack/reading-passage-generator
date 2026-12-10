$ErrorActionPreference = 'Stop'
try {
    $cli = Join-Path $env:USERPROFILE '.local\bin\claude.exe'
    if (-not (Test-Path -LiteralPath $cli)) {
        $cli = (Get-Command claude.exe -ErrorAction Stop).Source
    }
    Write-Host '브라우저에서 본인의 Claude 계정으로 로그인하세요. 인증정보는 설치 파일에 포함되지 않습니다.'
    & $cli auth login
    if ($LASTEXITCODE -ne 0) { throw 'Claude 로그인을 완료하지 못했습니다.' }
} catch { Write-Host $_.Exception.Message -ForegroundColor Red }
Read-Host 'Enter를 누르면 닫습니다' | Out-Null
