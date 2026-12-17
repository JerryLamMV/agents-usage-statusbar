$ErrorActionPreference = 'Stop'
$overlay = $PSScriptRoot
$root = Resolve-Path (Join-Path $overlay '..')
$output = Join-Path $overlay 'dist'
$serverOutput = Join-Path $output 'server'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$automation = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\WPF\UIAutomationClient.dll'
$automationTypes = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\WPF\UIAutomationTypes.dll'
$windowsBase = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\WPF\WindowsBase.dll'

if (!(Test-Path $compiler)) { throw "C# compiler not found: $compiler" }
if (!(Test-Path $automation) -or !(Test-Path $automationTypes) -or !(Test-Path $windowsBase)) { throw 'Windows UI Automation assemblies were not found.' }
New-Item -ItemType Directory -Force -Path $serverOutput | Out-Null

$exe = Join-Path $output 'AgentsUsageStatusbar.exe'
& $compiler /nologo /target:winexe /platform:anycpu "/out:$exe" `
    /reference:System.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll `
    "/reference:$windowsBase" "/reference:$automation" "/reference:$automationTypes" `
    (Join-Path $overlay 'Program.cs') (Join-Path $overlay 'Startup.cs') (Join-Path $overlay 'UsageStrip.cs') (Join-Path $overlay 'LiveUsage.cs')
if ($LASTEXITCODE -ne 0) { throw 'C# compilation failed.' }

Copy-Item (Join-Path $root 'server\live_usage.py') $serverOutput
Copy-Item (Join-Path $root 'server\title_hook.py') $serverOutput
Copy-Item (Join-Path $root 'server\codex_usage') $serverOutput -Recurse -Force
Write-Output "Package created: $output"
