param([switch]$Stop, [switch]$Run)

$ErrorActionPreference = 'Stop'
$eventName = 'Local\CodexUsagePanel.Overlay.Stop'
if ($Stop) {
    $event = $null
    if ([Threading.EventWaitHandle]::TryOpenExisting($eventName, [ref]$event)) {
        [void]$event.Set()
        $event.Dispose()
    }
    return
}

if (!$Run -and $MyInvocation.InvocationName -ne '.') {
    $powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    Start-Process -FilePath $powershell -WindowStyle Hidden -ArgumentList @(
        '-NoProfile', '-NonInteractive', '-STA', '-File', ('"{0}"' -f $PSCommandPath), '-Run'
    )
    return
}

$references = 'System.Drawing', 'System.Windows.Forms', 'WindowsBase', 'UIAutomationClient', 'UIAutomationTypes'
Add-Type -AssemblyName $references
Add-Type -Path (Join-Path $PSScriptRoot 'UsageStrip.cs'),(Join-Path $PSScriptRoot 'LiveUsage.cs') -ReferencedAssemblies $references
if ($Run) {
    $python = Get-Command py.exe,python.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    [ComposerOverlay]::Run($eventName, $python.Source, (Join-Path $PSScriptRoot '..\server\live_usage.py'))
}
