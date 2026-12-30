# Registers the daily cswap update (cswap-actualizar, copied next to this script) as
# a scheduled task of the current user. deploy-windows.sh runs it.
#
#   Unregister-ScheduledTask cswap-actualizar      # to remove it
$ErrorActionPreference = 'Stop'
$dir = Join-Path $env:LOCALAPPDATA 'cswap-actualizar'
New-Item -ItemType Directory -Force $dir | Out-Null
$script = Join-Path $dir 'cswap-actualizar.py'
Copy-Item (Join-Path $PSScriptRoot 'cswap-actualizar') $script -Force
# A Python outside cswap's own environment, which the update replaces.
$pythonw = Join-Path (& py -3 -c 'import sys; print(sys.base_prefix)') 'pythonw.exe'
$a = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$script`"" -WorkingDirectory $dir
$t = New-ScheduledTaskTrigger -Daily -At 05:10
# Interactive: it has to reopen the tray on this desktop.
$p = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive
$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 2)
Register-ScheduledTask -TaskName cswap-actualizar -Action $a -Trigger $t -Principal $p -Settings $s -Force | Out-Null
Get-ScheduledTask cswap-actualizar | Get-ScheduledTaskInfo | Select-Object TaskName, NextRunTime | Format-List
