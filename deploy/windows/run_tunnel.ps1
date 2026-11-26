# Cloudflare Tunnel 실행 (Windows).
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
# 아래 프로그램들은 정상 로그도 stderr 로 씁니다. 로그 파일로 돌릴 때 PowerShell 5.1 이 이를
# 오류로 바꾸므로, 실행 구간에서는 Continue 로 두고 종료 코드로만 판단합니다.
$ErrorActionPreference = 'Continue'
while ($true) {
  & cloudflared tunnel --no-autoupdate --config "$Root\deploy\cloudflared\config.yml" run
  Write-Host "$(Get-Date -Format s) 종료 코드 $LASTEXITCODE — 10초 뒤 다시 시작"
  Start-Sleep -Seconds 10
}
