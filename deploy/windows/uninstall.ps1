# 작업 스케줄러 등록 해제 (서버 내리기).
foreach ($name in 'api','tunnel','watcher') {
  $t = Get-ScheduledTask -TaskPath '\Boardgame\' -TaskName $name -ErrorAction SilentlyContinue
  if ($t) {
    Stop-ScheduledTask -TaskPath '\Boardgame\' -TaskName $name
    Unregister-ScheduledTask -TaskPath '\Boardgame\' -TaskName $name -Confirm:$false
    Write-Host "해제: $name"
  }
}

# 작업을 멈춰도 하위 프로세스(uv → python, cloudflared)가 남을 수 있어 함께 정리합니다.
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
Get-CimInstance Win32_Process | Where-Object {
  $_.CommandLine -and (
    ($_.CommandLine -match 'app\.main:app' -and $_.CommandLine -match '--port 8000') -or
    ($_.CommandLine -match 'app\.agent\.watcher' -and $_.CommandLine -match '127\.0\.0\.1:8000') -or
    ($_.CommandLine -like "*$Root\deploy\cloudflared\config.yml*")
  )
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; Write-Host "종료: $($_.Name) $($_.ProcessId)" }
