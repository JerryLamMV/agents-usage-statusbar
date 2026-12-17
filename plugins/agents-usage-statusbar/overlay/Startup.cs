using System;
using System.IO;
using Microsoft.Win32;

public static class OverlayStartup
{
    public const string RunKeyPath = @"Software\Microsoft\Windows\CurrentVersion\Run";
    public const string ValueName = "AgentsUsageStatusbar";

    public static string Command(string executablePath)
    {
        if (String.IsNullOrWhiteSpace(executablePath))
            throw new ArgumentException("An overlay executable path is required.", "executablePath");
        return "\"" + Path.GetFullPath(executablePath) + "\"";
    }

    public static void Enable(string executablePath)
    {
        using (RegistryKey key = Registry.CurrentUser.CreateSubKey(RunKeyPath))
        {
            if (key == null) throw new InvalidOperationException("Could not open the current-user startup key.");
            Enable(key, executablePath);
        }
    }

    public static void Enable(RegistryKey runKey, string executablePath)
    {
        if (runKey == null) throw new ArgumentNullException("runKey");
        runKey.SetValue(ValueName, Command(executablePath), RegistryValueKind.String);
    }

    public static void Disable()
    {
        using (RegistryKey key = Registry.CurrentUser.OpenSubKey(RunKeyPath, true))
        {
            if (key != null) Disable(key);
        }
    }

    public static void Disable(RegistryKey runKey)
    {
        if (runKey == null) throw new ArgumentNullException("runKey");
        runKey.DeleteValue(ValueName, false);
    }

    public static string RegisteredCommand(RegistryKey runKey)
    {
        if (runKey == null) throw new ArgumentNullException("runKey");
        return runKey.GetValue(ValueName) as string;
    }
}
