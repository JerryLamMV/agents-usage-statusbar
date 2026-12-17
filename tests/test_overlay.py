import json
import os
import subprocess
import unittest

from tests import SERVER


@unittest.skipUnless(os.name == "nt", "Windows desktop overlay")
class OverlayTests(unittest.TestCase):
    def test_startup_entry_is_idempotent_and_can_be_removed(self):
        script = r"""
            $ErrorActionPreference = 'Stop'
            Add-Type -Path (Join-Path (Get-Location) 'Startup.cs')
            $path = 'Software\\AgentsUsageStatusbarTests\\' + [Guid]::NewGuid().ToString('N')
            $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($path)
            try {
                [OverlayStartup]::Enable($key, 'C:\\Program Files\\Codex Usage\\AgentsUsageStatusbar.exe')
                $first = [OverlayStartup]::RegisteredCommand($key)
                [OverlayStartup]::Enable($key, 'C:\\Program Files\\Codex Usage\\AgentsUsageStatusbar.exe')
                $second = [OverlayStartup]::RegisteredCommand($key)
                [OverlayStartup]::Disable($key)
                $missing = [OverlayStartup]::RegisteredCommand($key)
                $first
                $second
                if ($null -eq $missing) { 'removed' }
            }
            finally {
                $key.Dispose()
                [Microsoft.Win32.Registry]::CurrentUser.DeleteSubKeyTree($path, $false)
            }
        """
        output = subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            cwd=SERVER.parent / "overlay", text=True, timeout=20,
        )
        command = '"C:\\Program Files\\Codex Usage\\AgentsUsageStatusbar.exe"'
        self.assertEqual(output.splitlines(), [command, command, "removed"])

    def test_strip_fits_below_composer_without_crossing_window_edge(self):
        script = r"""
            $ErrorActionPreference = 'Stop'
            . .\overlay.ps1
            $place = [ComposerOverlay].GetMethod('Place', [Reflection.BindingFlags]'Static,NonPublic')
            $box = [Windows.Rect]::new(277, 926, 667, 98)
            function Get-Placement([double]$scale, [int]$width, [double]$bottom) {
                $bounds = $place.Invoke($null, @($box, $scale, $width, $bottom))
                if ($bounds.IsEmpty) { 'hidden' } else { $bounds.X, $bounds.Y, $bounds.Width, $bounds.Height -join ',' }
            }
            Get-Placement 1 472 1040
            Get-Placement 1 472 1039
            Get-Placement 1.25 472 1044
            Get-Placement 1.5 472 1048
            Get-Placement 1.5 272 1048
            $box = [Windows.Rect]::new(-940, 700, 667, 98)
            Get-Placement 1 472 1040
        """
        output = subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            cwd=SERVER.parent / "overlay", text=True, timeout=15,
        )
        self.assertEqual(output.splitlines(), [
            "464,1024,472,16", "hidden", "344,1024,590,20", "hidden", "524,1024,408,24", "-753,798,472,16",
        ])

    def test_token_counts_use_two_decimals_in_millions_and_billions(self):
        script = r"""
            $ErrorActionPreference = 'Stop'
            . .\overlay.ps1
            $count = [LiveUsage].GetMethod('Count', [Reflection.BindingFlags]'Static,NonPublic')
            foreach ($n in '-', '0', '1', '9999', '10000', '500000', '1000000', '31029794', '31999999',
                           '999999999', '1000000000', '1236000000', '1999999999', '3000000000') {
                $count.Invoke($null, @($n))
            }
        """
        output = subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            cwd=SERVER.parent / "overlay", text=True, timeout=15,
        )
        self.assertEqual(output.splitlines(), [
            "--", "0.00M", "<0.01M", "<0.01M", "0.01M", "0.50M", "1.00M", "31.03M", "32.00M",
            "999.99M", "1.00B", "1.24B", "2.00B", "3.00B",
        ])

    def test_streaming_needs_growth_and_resets_on_stall_or_switch(self):
        script = r"""
            $ErrorActionPreference = 'Stop'
            . .\overlay.ps1
            $stream = [ReplyRate]::new()
            $stream.Observe('A', 0, 100, 2)
            $stream.Observe('A', 300, 130, 2)
            $stream.Observe('A', 600, 160, 2)
            $stream.Observe('A', 900, 280, 2)
            $stream.Observe('B', 1100, 420, 2)
            $stream.Observe('B', 1400, 480, 2)
            $stream.Observe('B', 1700, 564, 2)
            $stream.Observe('B', 2800, 564, 2)
            $stream.Observe('B', 3100, 12, 2)
        """
        output = subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            cwd=SERVER.parent / "overlay", text=True, timeout=15,
        )
        self.assertEqual(output.splitlines(), ["50", "100", "120"])

    def test_title_suffix_and_independent_grades(self):
        # Rate, delay, rate grade, delay grade.
        samples = [
            ("≈80.00", "16.01s", "Fast", "VerySlow"),
            ("≈79.99", "4.00s", "Normal", "Fast"),
            ("≈70.00", "8.01s", "Normal", "Slow"),
            ("≈69.99", "8.00s", "Slow", "Normal"),
            ("≈50.00", "≈4.01s", "Slow", "Normal"),
            ("≈49.99", "16.00s", "VerySlow", "Slow"),
            ("--", "750ms", "Missing", "Fast"),
            ("≈90.00", "--", "Fast", "Missing"),
        ]
        cases = {}
        for rate, delay, rate_grade, delay_grade in samples:
            title = f"聊天 · {rate} tok/s · TTFT {delay}"
            cases[title] = [f"{rate} t/s", delay, rate_grade, delay_grade]
        for title in ["新聊天", "聊天 · ≈80.00 tok/s · TTFT 4.00s 示例", "聊天 · 80 tok/s · TTFT 1s"]:
            cases[title] = ["-- t/s", "--", "Missing", "Missing"]

        script = r"""
            $ErrorActionPreference = 'Stop'
            [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
            . .\overlay.ps1
            foreach ($title in (ConvertFrom-Json -InputObject ([Console]::In.ReadToEnd()))) {
                $strip = [UsageStrip]::Parse($title)
                $strip.Rate, $strip.Delay, $strip.RateGrade, $strip.DelayGrade -join '|'
            }
        """
        output = subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            cwd=SERVER.parent / "overlay", input=json.dumps(list(cases)), encoding="utf-8", timeout=20,
        )
        for title, line in zip(cases, output.splitlines(), strict=True):
            with self.subTest(title=title):
                self.assertEqual(line.split("|"), cases[title])
