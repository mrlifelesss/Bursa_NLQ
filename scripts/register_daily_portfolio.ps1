# Register a separate follow-up after the PC2 transfer task. Run as the PC2 user.
[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidateSet('Validate', 'DryRun', 'Publish')]
    [string]$Mode = 'Validate',
    [ValidatePattern('^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$')]
    [string]$Bucket,
    [ValidatePattern('^[a-f0-9]{32}$')]
    [string]$ArchiveRelease,
    [string]$Python
)
$ErrorActionPreference = 'Stop'
$taskName = 'TASE portfolio follow-up'
if (!$Python) { $Python = Join-Path $PSScriptRoot '..\..\env\Scripts\python.exe' }
$pythonPath = (Resolve-Path -LiteralPath $Python).Path
$script = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot 'daily_portfolio.py')).Path
$arguments = '-X utf8 "' + $script + '"'
if ($Mode -eq 'Validate') {
    if ($Bucket -or $ArchiveRelease) { throw 'Validate runs offline. Omit Bucket and ArchiveRelease.' }
    $arguments += ' --validate-only'
} else {
    if (!$Bucket -or !$ArchiveRelease) { throw 'Specify both Bucket and ArchiveRelease.' }
    $actionFlag = if ($Mode -eq 'DryRun') { '--dry-run' } else { '--publish' }
    $arguments += " $actionFlag --bucket $Bucket --archive-release $ArchiveRelease"
}
if ($PSCmdlet.ShouldProcess("$taskName ($Mode $Bucket)", 'Register daily at 17:00')) {
    $action = New-ScheduledTaskAction -Execute $pythonPath -Argument $arguments -WorkingDirectory $PSScriptRoot
    $trigger = New-ScheduledTaskTrigger -Daily -At '17:00'
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 20) -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings `
        -Description "Check the completed PC2 summaries after apply+export. Mode $Mode $Bucket" -Force
}
