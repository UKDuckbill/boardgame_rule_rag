# 룰북 생성·답변 큐 처리기 (Windows). 기본 설치에는 포함되지 않습니다 (README '작업 큐' 참고).
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location $Root
$keys = 'APP_ENV','INTERNAL_API_TOKEN','GRAPH_BACKEND','DATABASE_URL','DATA_DIR','PROMPTS_DIR'
foreach ($line in Get-Content 'deploy\server.env' -Encoding UTF8) {
  if ($line -match '^\s*([A-Z_]+)=(.*)$' -and $keys -contains $Matches[1]) {
    Set-Item -Path "env:$($Matches[1])" -Value $Matches[2]
  }
}
$env:PYTHONPATH = 'backend'
$env:PYTHONUTF8 = '1'
# 아래 프로그램들은 정상 로그도 stderr 로 씁니다. 로그 파일로 돌릴 때 PowerShell 5.1 이 이를
# 오류로 바꾸므로, 실행 구간에서는 Continue 로 두고 종료 코드로만 판단합니다.
$ErrorActionPreference = 'Continue'
while ($true) {
  & uv run --no-dev python -m app.agent.watcher --base-url http://127.0.0.1:8000
  Write-Host "$(Get-Date -Format s) 종료 코드 $LASTEXITCODE — 10초 뒤 다시 시작"
  Start-Sleep -Seconds 10
}
