# API 서버 실행 (Windows). 작업 스케줄러가 호출하지만 PowerShell 에서 직접 실행해도 됩니다.
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location $Root
if (-not (Test-Path 'deploy\server.env')) { throw 'deploy\server.env 가 없습니다. server.env.example 을 복사해 채우세요.' }
$env:PYTHONUTF8 = '1'
# 아래 프로그램들은 정상 로그도 stderr 로 씁니다. 로그 파일로 돌릴 때 PowerShell 5.1 이 이를
# 오류로 바꾸므로, 실행 구간에서는 Continue 로 두고 종료 코드로만 판단합니다.
$ErrorActionPreference = 'Continue'
while ($true) {
  & uv run --no-dev uvicorn app.main:app `
    --app-dir backend --env-file deploy\server.env `
    --host 127.0.0.1 --port 8000 `
    --proxy-headers --forwarded-allow-ips 127.0.0.1
  Write-Host "$(Get-Date -Format s) 종료 코드 $LASTEXITCODE — 10초 뒤 다시 시작"
  Start-Sleep -Seconds 10
}
