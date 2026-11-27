# autostart-uninstall.ps1 — 移除开机自启计划任务并退出正在运行的托盘实例
$ErrorActionPreference = "Stop"

if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    exit
}

Unregister-ScheduledTask -TaskName "LC420 Meter" -Confirm:$false -ErrorAction SilentlyContinue
Write-Host "✔ 已移除计划任务 'LC420 Meter'" -ForegroundColor Green

# 结束由本任务/本目录启动的实例
Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match '^python(w)?\.exe$' -and $_.CommandLine -match 'lc420_meter\.py'
} | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force
    Write-Host "  已停止进程 $($_.ProcessId)"
}
