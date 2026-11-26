# 작업 스케줄러에 API · 터널(· 선택: 큐 처리기)을 등록합니다.
# 로그인하면 숨김 창으로 자동 시작, 비정상 종료 시 1분 뒤 재시작.
#   powershell -ExecutionPolicy Bypass -File deploy\windows\install.ps1
#   powershell -ExecutionPolicy Bypass -File deploy\windows\install.ps1 -WithWatcher
param([switch]$WithWatcher)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
foreach ($tool in 'uv','cloudflared') {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "$tool 이 PATH 에 없습니다 (README 의 설치 단계 참고)" }
}
foreach ($f in 'deploy\server.env','deploy\cloudflared\config.yml') {
  if (-not (Test-Path "$Root\$f")) { throw "$f 가 없습니다" }
}
$Logs = "$Root\deploy\logs"
New-Item -ItemType Directory -Force -Path $Logs | Out-Null

function Register-BoardgameTask($Name, $Script) {
  $log = "$Logs\$Name.log"
  $arg = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command `"& '$Root\deploy\windows\$Script' *>> '$log'`""
  $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arg -WorkingDirectory $Root
  $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
  $settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
  Register-ScheduledTask -TaskName $Name -TaskPath '\Boardgame\' -Action $action -Trigger $trigger `
    -Settings $settings -Force | Out-Null
  Start-ScheduledTask -TaskPath '\Boardgame\' -TaskName $Name
  Write-Host "등록: $Name"
}

Register-BoardgameTask 'api' 'run_api.ps1'
Register-BoardgameTask 'tunnel' 'run_tunnel.ps1'
if ($WithWatcher) { Register-BoardgameTask 'watcher' 'run_watcher.ps1' }

# 전원 연결 상태에서 절전·최대 절전 끄기 (모니터 끄기는 그대로)
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
Write-Host "로그: $Logs   상태: Get-ScheduledTask -TaskPath '\Boardgame\'"
