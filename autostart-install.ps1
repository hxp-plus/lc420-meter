# autostart-install.ps1 — 注册"登录时以最高权限启动"计划任务（免 UAC 弹窗）
# 用法: 右键"以管理员身份运行"，或直接运行（脚本会自己请求提权）
$ErrorActionPreference = "Stop"

if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    exit
}

$bat     = Join-Path $PSScriptRoot "LC420-Meter.bat"
if (-not (Test-Path $bat)) { throw "找不到 $bat" }
$taskName = "LC420 Meter"

$action  = New-ScheduledTaskAction -Execute $bat -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
            -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 7

# 清掉正在跑的旧实例（互斥体名可能不同版本不一致，避免双实例抢灯）
Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match '^python(w)?\.exe$' -and $_.CommandLine -match 'lc420_meter\.py'
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Description "LC420 Meter: CPU temperature on the ProArt LC 420 LED bar (launched by $bat)" | Out-Null

# 立刻跑一次，验证效果
Start-ScheduledTask -TaskName $taskName
Write-Host "✔ 已注册计划任务 '$taskName'（登录+30秒后自动启动，最高权限，无 UAC 弹窗），并已立即启动一次。" -ForegroundColor Green
Write-Host "  卸载: powershell -ExecutionPolicy Bypass -File autostart-uninstall.ps1"
