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

        string script = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "server", "live_usage.py");
        string python = FindPython();
        ComposerOverlay.Run(StopEvent, python, File.Exists(script) ? script : null);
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
