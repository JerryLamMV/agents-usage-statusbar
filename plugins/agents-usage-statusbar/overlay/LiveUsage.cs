using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Automation;

// Only lengths and timestamps survive a sample. Two increases reject a single layout jump.
public sealed class ReplyRate
{
    private string turn;
    private long start, lastGrowth;
    private int baseline, previous, increases;
    private double? rate;

    public double? Observe(string key, long now, int length, double charsPerToken)
    {
        if (key != turn || length < previous || now - lastGrowth > 1000 || now < start)
        {
            turn = key;
            start = lastGrowth = now;
            baseline = previous = length;
            increases = 0;
            rate = null;
        }
        if (length > previous)
        {
            previous = length;
            lastGrowth = now;
            increases++;
            if (increases >= 2 && now - start >= 500)
            {
                rate = (length - baseline) * 1000.0 / (now - start) / charsPerToken;
                if (now - start >= 1500)
                {
                    baseline = length;
                    start = now;
                    increases = 0;
                }
            }
        }
        return rate;
    }
}

public sealed class LiveUsage : IDisposable
{
    private readonly ProcessStartInfo command;
    private readonly object gate = new object();
    private readonly ReplyRate streaming = new ReplyRate();
    private Process reader;
    private bool disposed;

    public LiveUsage(string python, string script)
    {
        if (String.IsNullOrEmpty(python)) return;
        command = new ProcessStartInfo(python, "-I -B -u \"" + script + "\"") {
            UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true
        };
    }

    private static string Digest(string title)
    {
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(title))).Replace("-", "").ToLowerInvariant();
    }

    private void CloseReader()
    {
        if (reader == null) return;
        try { reader.StandardInput.Close(); }
        catch (IOException) { }
        reader.Dispose();
        reader = null;
    }

    private string Query(string digest)
    {
        lock (gate)
        {
            if (disposed || command == null) return null;
            try
            {
                if (reader == null) reader = Process.Start(command);
                reader.StandardInput.WriteLine(digest);
                var response = reader.StandardOutput.ReadLineAsync();
                // The first read of a large rollout can outlast one UI refresh.
                if (response.Wait(5000) && response.Result != null) return response.Result;
            }
            catch (IOException) { }
            catch (AggregateException) { }
            catch (System.ComponentModel.Win32Exception) { }
            CloseReader();
            return null;
        }
    }

    private static double? Number(string field)
    {
        double value;
        if (!double.TryParse(field, NumberStyles.Float, CultureInfo.InvariantCulture, out value) ||
            value < 0 || double.IsNaN(value) || double.IsInfinity(value)) return null;
        return value;
    }

    public UsageStrip Read(string title, AutomationElement composer)
    {
        string digest = Digest(title);
        string line = Query(digest);
        var fields = (line ?? "").Split('\t');
        if (fields.Length != 9 && fields.Length != 3) return UsageStrip.Parse(title);
        var strip = ReadTurn(fields, title, digest, composer);
        strip.SessionTokens = Count(fields[fields.Length - 2]);
        strip.TodayTokens = Count(fields[fields.Length - 1]);
        return strip;
    }

    private static string Count(string field)
    {
        long count;
        if (!long.TryParse(field, NumberStyles.None, CultureInfo.InvariantCulture, out count)) return "--";
        if (count > 0 && count < 10000) return "<0.01M";
        if (count >= 1000000000) return (count / 1000000000m).ToString("F2", CultureInfo.InvariantCulture) + "B";
        // Keep the last fraction below one billion from rounding up to 1000.00M.
        return Math.Min(999.99m, count / 1000000m).ToString("F2", CultureInfo.InvariantCulture) + "M";
    }

    private UsageStrip ReadTurn(string[] fields, string title, string digest, AutomationElement composer)
    {
        long start;
        if (fields.Length != 9 || (fields[0] != "active" && fields[0] != "done") ||
            !long.TryParse(fields[1], out start) || start <= 0)
            return UsageStrip.Parse(title);

        double? delay = Number(fields[2]);
        double? rate = Number(fields[4]);
        string label = "\u672c\u8f6e";
        long elapsed;
        if (fields[0] == "active")
        {
            long now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            double ratio = Math.Max(1, Math.Min(6, Number(fields[5]) ?? 2));
            int length;
            try { length = ReplyLength(composer); }
            catch (ElementNotAvailableException) { length = 0; }
            double? estimate = streaming.Observe(digest + fields[1], now, length, ratio);
            rate = estimate ?? rate;
            elapsed = Math.Max(0, now - start);
            if (!delay.HasValue && !rate.HasValue) label = "\u7b49\u5f85";
            if (estimate.HasValue) label = "\u8f93\u51fa";
        }
        else if (!long.TryParse(fields[6], NumberStyles.None, CultureInfo.InvariantCulture, out elapsed))
            elapsed = -1;
        long seconds = elapsed / 1000;
        string activity = elapsed < 0 ? label + " --" :
            String.Format(CultureInfo.InvariantCulture, "{0} {1}:{2:00}", label, seconds / 60, seconds % 60);
        return UsageStrip.FromValues(rate, delay, fields[3] == "official", activity);
    }

    private static readonly Condition Assistant = new OrCondition(
        new PropertyCondition(AutomationElement.NameProperty, "ChatGPT \u8bf4\uff1a"),
        new PropertyCondition(AutomationElement.NameProperty, "ChatGPT said:"),
        new PropertyCondition(AutomationElement.NameProperty, "ChatGPT says:"));

    private static int ReplyLength(AutomationElement composer)
    {
        // A side tab can contain an unrelated assistant transcript in the same document.
        var walker = TreeWalker.RawViewWalker;
        var panel = composer;
        while (panel != null && !panel.Current.ClassName.Contains("thread-scroll-container"))
            panel = walker.GetParent(panel);
        if (panel == null) return 0;
        var markers = panel.FindAll(TreeScope.Descendants, Assistant);
        if (markers.Count == 0) return 0;
        var marker = markers[markers.Count - 1];
        if (!marker.Current.ClassName.StartsWith("sr-only ", StringComparison.Ordinal)) return 0;
        int length = 0;
        for (var block = walker.GetNextSibling(marker); block != null; block = walker.GetNextSibling(block))
        {
            string name = block.Current.ClassName;
            if (name.StartsWith("sr-only ", StringComparison.Ordinal)) break;
            if (name.StartsWith("Paragraph-", StringComparison.Ordinal) || name.StartsWith("List-", StringComparison.Ordinal) ||
                name.StartsWith("Heading-", StringComparison.Ordinal))
                length += TextLength(block, 0);
        }
        return length;
    }

    private static int TextLength(AutomationElement node, int depth)
    {
        if (node.Current.ControlType == ControlType.Text) return node.Current.Name.Length;
        if (depth >= 4) return 0;
        var walker = TreeWalker.RawViewWalker;
        int total = 0;
        for (var child = walker.GetFirstChild(node); child != null; child = walker.GetNextSibling(child))
            total += TextLength(child, depth + 1);
        return total;
    }

    public void Dispose()
    {
        lock (gate)
        {
            disposed = true;
            CloseReader();
        }
    }
}
