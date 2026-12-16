# Run with Codex visible and another app focused on a second monitor.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class StripCheck {
    delegate bool Callback(IntPtr h, IntPtr data);
    [DllImport("user32.dll")] static extern bool EnumWindows(Callback callback, IntPtr data);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int pid);
    public static IntPtr VisibleWindow(int pid) {
        IntPtr found = IntPtr.Zero;
        EnumWindows((h, data) => {
            int owner;
            GetWindowThreadProcessId(h, out owner);
            if (owner != pid || !IsWindowVisible(h)) return true;
            found = h;
            return false;
        }, IntPtr.Zero);
        return found;
    }
    [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr value);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hwnd, out System.Drawing.Rectangle rect);
    [DllImport("user32.dll")] public static extern int GetWindowLong(IntPtr hwnd, int index);
}
'@ -ReferencedAssemblies System.Drawing

$process = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
    Where-Object { $_.CommandLine -match 'overlay\.ps1"? -Run' }
if (@($process).Count -ne 1) { throw 'Expected one running overlay' }
$handle = [StripCheck]::VisibleWindow($process.ProcessId)
if ($handle -eq [IntPtr]::Zero) { throw 'Overlay is hidden' }
if (!([StripCheck]::GetWindowLong($handle, -20) -band 8)) { throw 'Overlay lost topmost style' }

$previous = [StripCheck]::SetThreadDpiAwarenessContext([IntPtr](-4))
try {
    $rect = [Drawing.Rectangle]::Empty
    if (![StripCheck]::GetWindowRect($handle, [ref]$rect)) { throw 'Missing overlay bounds' }
    # Win32 RECT contains right and bottom in the last two fields.
    $width = $rect.Width - $rect.X
    $height = $rect.Height - $rect.Y
    if ($width -gt 2400 -or $height -gt 96) { throw 'Unexpected overlay size' }
    $bitmap = [Drawing.Bitmap]::new($width, $height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    $graphics.CopyFromScreen($rect.Location, [Drawing.Point]::Empty, $bitmap.Size)
    $pixels = 0
    $white = 0
    for ($x = 0; $x -lt $width; $x += 2) {
        for ($y = 0; $y -lt $height; $y += 2) {
            $rgb = $bitmap.GetPixel($x, $y).ToArgb() -band 0xffffff
            if ($rgb -eq 0x000000) { $pixels++ }
            if ($rgb -eq 0xffffff) { $white++ }
        }
    }
    if ($pixels -lt $width * $height / 32) { throw 'Overlay surface is not visible on screen' }
    if (!$white) { throw 'Missing white overlay text' }
    "Overlay visible at $($rect.X),$($rect.Y) ($width x $height)"
} finally {
    if ($graphics) { $graphics.Dispose() }
    if ($bitmap) { $bitmap.Dispose() }
    [void][StripCheck]::SetThreadDpiAwarenessContext($previous)
}
