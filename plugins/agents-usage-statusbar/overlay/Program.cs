using System;
using System.IO;
using System.Threading;
using System.Windows.Forms;

internal static class Program
{
    private const string StopEvent = @"Local\CodexUsagePanel.Overlay.Stop";

    [STAThread]
    private static void Main(string[] args)
    {
        if (args.Length == 1 && String.Equals(args[0], "--stop", StringComparison.OrdinalIgnoreCase))
        {
            EventWaitHandle stop;
            if (EventWaitHandle.TryOpenExisting(StopEvent, out stop))
            {
                using (stop) stop.Set();
            }
            return;
        }

        if (args.Length == 1 && String.Equals(args[0], "--enable-startup", StringComparison.OrdinalIgnoreCase))
        {
            ChangeStartup(true);
            return;
        }

        if (args.Length == 1 && String.Equals(args[0], "--disable-startup", StringComparison.OrdinalIgnoreCase))
        {
            ChangeStartup(false);
            return;
        }

        string script = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "server", "live_usage.py");
        string python = FindPython();
        ComposerOverlay.Run(StopEvent, python, File.Exists(script) ? script : null);
    }

    private static void ChangeStartup(bool enable)
    {
        try
        {
            if (enable) OverlayStartup.Enable(Application.ExecutablePath);
            else OverlayStartup.Disable();
        }
        catch (Exception error)
        {
            Environment.ExitCode = 1;
            MessageBox.Show(error.Message, "Agents Usage Statusbar", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private static string FindPython()
    {
        foreach (string name in new[] { "py.exe", "python.exe" })
        {
            foreach (string path in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator))
            {
                string candidate = Path.Combine(path.Trim('"'), name);
                if (File.Exists(candidate)) return candidate;
            }
        }
        return null;
    }
}
