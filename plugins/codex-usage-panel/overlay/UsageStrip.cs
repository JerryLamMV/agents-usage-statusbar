using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Automation;
using System.Windows.Forms;

public sealed class UsageStrip
{
    // Match only the trailing pair produced by title_hook.completed_suffix.
    private static readonly Regex Suffix = new Regex(
        @" \u00b7 (?<rate>\u2248[0-9]+(?:\.[0-9]+)?|--) tok/s \u00b7 TTFT (?<delay>\u2248?[0-9]+(?:\.[0-9]+)?m?s|--)\z");

    public enum Grade { Missing, Fast, Normal, Slow, VerySlow }
    public const string RateUnit = " t/s";
    public string Delay = "--", Rate = "--" + RateUnit;
    public string SessionTokens = "--", TodayTokens = "--";
    public bool ShowTotals;
    public string Activity = "\u672c\u8f6e --";
    public Grade DelayGrade, RateGrade;

    private void SetRate(double rate, string text)
    {
        Rate = text + RateUnit;
        RateGrade = rate >= 80 ? Grade.Fast : rate >= 70 ? Grade.Normal :
                    rate >= 50 ? Grade.Slow : Grade.VerySlow;
    }

    private void SetDelay(double seconds, string text)
    {
        Delay = text;
        DelayGrade = seconds <= 4 ? Grade.Fast : seconds <= 8 ? Grade.Normal :
                     seconds <= 16 ? Grade.Slow : Grade.VerySlow;
    }

    public static UsageStrip FromValues(double? rate, double? delayMs, bool official, string activity)
    {
        var strip = new UsageStrip { Activity = activity };
        if (rate.HasValue)
            strip.SetRate(rate.Value, "\u2248" + rate.Value.ToString("F2", CultureInfo.InvariantCulture));
        if (delayMs.HasValue)
        {
            double seconds = delayMs.Value / 1000;
            string delay = delayMs.Value < 1000 ? delayMs.Value.ToString("F0", CultureInfo.InvariantCulture) + "ms"
                                               : seconds.ToString("F2", CultureInfo.InvariantCulture) + "s";
            strip.SetDelay(seconds, (official ? "" : "\u2248") + delay);
        }
        return strip;
    }

    public static UsageStrip Parse(string title)
    {
        var strip = new UsageStrip();
        var match = Suffix.Match(title ?? "");
        if (!match.Success) return strip;

        string rate = match.Groups["rate"].Value;
        string delay = match.Groups["delay"].Value;
        double value;
        if (double.TryParse(rate.TrimStart('\u2248'), NumberStyles.AllowDecimalPoint,
                            CultureInfo.InvariantCulture, out value))
        {
            strip.SetRate(value, rate);
        }
        if (double.TryParse(delay.TrimStart('\u2248').TrimEnd('m', 's'), NumberStyles.AllowDecimalPoint,
                            CultureInfo.InvariantCulture, out value))
        {
            if (delay.EndsWith("ms", StringComparison.Ordinal)) value /= 1000;
            strip.SetDelay(value, delay);
        }
        return strip;
    }
}

public sealed class ComposerOverlay : Form
{
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr hwnd, int index);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int width, int height, uint flags);
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Point point);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr hwnd, uint flags);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int pid);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll")] static extern uint GetDpiForWindow(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);

    private static readonly Condition Document = new PropertyCondition(AutomationElement.AutomationIdProperty, "RootWebArea");
    private static readonly Condition Edit = new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Edit);
    // Index by Grade: missing, fast, normal, slow, very slow.
    private static readonly int[] Palette = { 0xffffff, 0x58dbad, 0x80baff, 0xffb865, 0xff8c94 };
    private const int StripHeight = 24;
    private const int StripWidth = 272;
    private const int ActivityWidth = 96;
    private const int TotalsWidth = 232;
    private const int Divider = 132;
    private const TextFormatFlags Format = TextFormatFlags.NoPadding | TextFormatFlags.SingleLine |
                                           TextFormatFlags.VerticalCenter;

    private sealed class Sample
    {
        public Rectangle Bounds;
        public UsageStrip Metrics;
    }

    private IntPtr foreground, host;
    private readonly Stopwatch search = new Stopwatch();
    private Task<Sample> pending;
    private readonly Stopwatch elapsed = new Stopwatch();
    private UsageStrip metrics;
    private readonly LiveUsage live;

    private ComposerOverlay(LiveUsage live)
    {
        this.live = live;
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.Manual;
        ShowInTaskbar = false;
        // A white host background must never become the transparency key for white text.
        BackColor = TransparencyKey = Color.FromArgb(16, 16, 16);
        DoubleBuffered = true;
        AutoScaleMode = AutoScaleMode.None;
    }

    protected override bool ShowWithoutActivation { get { return true; } }

    protected override CreateParams CreateParams
    {
        get
        {
            var style = base.CreateParams;
            // WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_TRANSPARENT
            style.ExStyle |= 0x08000000 | 0x80 | 0x80000 | 0x20;
            return style;
        }
    }

    private static bool IsCodex(IntPtr hwnd)
    {
        int pid;
        if (GetWindowThreadProcessId(hwnd, out pid) == 0) return false;
        try
        {
            using (var process = Process.GetProcessById(pid))
            {
                if (process.ProcessName != "ChatGPT" && process.ProcessName != "Codex") return false;
                return Regex.IsMatch(process.MainModule.FileName,
                    @"\\OpenAI\.Codex_[^\\]+\\app\\(?:ChatGPT|Codex)\.exe\z", RegexOptions.IgnoreCase);
            }
        }
        catch (ArgumentException) { return false; }
        catch (InvalidOperationException) { return false; }
        catch (System.ComponentModel.Win32Exception) { return false; }
    }

    private static bool Available(IntPtr hwnd)
    {
        return hwnd != IntPtr.Zero && IsWindowVisible(hwnd) && !IsIconic(hwnd);
    }

    private static IntPtr FindHost()
    {
        foreach (string name in new[] { "ChatGPT", "Codex" })
        {
            IntPtr found = IntPtr.Zero;
            foreach (var process in Process.GetProcessesByName(name))
            using (process)
            {
                if (found != IntPtr.Zero) continue;
                try
                {
                    IntPtr hwnd = process.MainWindowHandle;
                    if (Available(hwnd) && IsCodex(hwnd)) found = hwnd;
                }
                catch (InvalidOperationException) { }
            }
            if (found != IntPtr.Zero) return found;
        }
        return IntPtr.Zero;
    }

    private static bool Uncovered(IntPtr hwnd, Rectangle bounds)
    {
        // The click-through strip is skipped by WindowFromPoint. GA_ROOT identifies the app underneath.
        for (int x = bounds.Left; ; x = Math.Min(x + 16, bounds.Right - 1))
        {
            if (GetAncestor(WindowFromPoint(new Point(x, bounds.Top)), 2) != hwnd ||
                GetAncestor(WindowFromPoint(new Point(x, bounds.Bottom - 1)), 2) != hwnd)
                return false;
            if (x == bounds.Right - 1) return true;
        }
    }

    private Sample Read(IntPtr hwnd)
    {
        var root = AutomationElement.FromHandle(hwnd);
        var page = root.FindFirst(TreeScope.Descendants, Document);
        if (page == null) return null;
        string title = page.Current.Name;
        var box = System.Windows.Rect.Empty;
        AutomationElement composer = null;
        foreach (AutomationElement edit in page.FindAll(TreeScope.Descendants, Edit))
        {
            if (!edit.Current.ClassName.StartsWith("ProseMirror", StringComparison.Ordinal) || edit.Current.IsOffscreen) continue;
            var parent = TreeWalker.RawViewWalker.GetParent(edit);
            if (parent == null || !parent.Current.ClassName.StartsWith("ComposerLayoutBody-", StringComparison.Ordinal)) continue;
            if (!box.IsEmpty) return null;
            box = parent.Current.BoundingRectangle;
            composer = parent;
        }
        if (box.IsEmpty || title != page.Current.Name || !Available(hwnd)) return null;

        double scale = GetDpiForWindow(hwnd) / 96.0;
        var screen = Screen.FromHandle(hwnd).WorkingArea;
        int height = (int)(StripHeight * scale);
        int top = (int)Math.Floor(box.Top - 4 * scale) - height;
        int width = (int)(StripWidth * scale);
        int right = (int)box.Right - (int)(8 * scale);
        var bounds = new Rectangle(right - width, top, width, height);
        if (height <= 0 || top < root.Current.BoundingRectangle.Top ||
            bounds.Left < box.Left || !screen.Contains(bounds) || !Uncovered(hwnd, bounds)) return null;

        UsageStrip strip = live.Read(title, composer);
        if (title != page.Current.Name || !Available(hwnd)) return null;
        foreach (int extra in new[] { ActivityWidth, TotalsWidth })
        {
            width = bounds.Width + (int)(extra * scale);
            var extended = new Rectangle(right - width, top, width, height);
            if (extended.Left < box.Left || !screen.Contains(extended) || !Uncovered(hwnd, extended))
                break;
            bounds = extended;
            if (extra == TotalsWidth) strip.ShowTotals = true;
        }

        return new Sample { Bounds = bounds, Metrics = strip };
    }

    private void Display(Sample sample)
    {
        if (sample == null || !Uncovered(host, sample.Bounds))
        {
            Hide();
            return;
        }
        // A layered window can lose WS_EX_TOPMOST even while Form.TopMost stays true.
        if (Visible && (GetWindowLong(Handle, -20) & 8) == 0)
            SetWindowPos(Handle, new IntPtr(-1), 0, 0, 0, 0, 0x13); // NOMOVE | NOSIZE | NOACTIVATE
        if (Visible && Bounds == sample.Bounds &&
            metrics.Rate == sample.Metrics.Rate && metrics.Delay == sample.Metrics.Delay &&
            metrics.SessionTokens == sample.Metrics.SessionTokens && metrics.TodayTokens == sample.Metrics.TodayTokens &&
            metrics.Activity == sample.Metrics.Activity) return;

        metrics = sample.Metrics;
        Bounds = sample.Bounds;
        if (!Visible)
        {
            Show();
            TopMost = true;
        }
        Invalidate();
    }

    private void Poll()
    {
        IntPtr active = GetForegroundWindow();
        IntPtr hwnd = host;
        if (active != foreground)
        {
            foreground = active;
            if (IsCodex(active)) hwnd = active;
        }
        if (!Available(hwnd))
        {
            hwnd = IntPtr.Zero;
            if (!search.IsRunning || search.ElapsedMilliseconds >= 1000)
            {
                search.Restart();
                hwnd = FindHost();
            }
        }
        if (hwnd != host)
        {
            Hide();
            host = hwnd;
            pending = null;
            elapsed.Reset();
        }
        if (host == IntPtr.Zero) return;
        if (Visible && !Uncovered(host, Bounds)) Hide();

        // Keep UI Automation on an MTA worker so a slow provider cannot hold the strip onscreen.
        if (pending != null)
        {
            bool expired = elapsed.ElapsedMilliseconds > 1000;
            if (expired) Hide();
            if (!pending.IsCompleted) return;
            if (!expired) Display(pending.Status == TaskStatus.RanToCompletion ? pending.Result : null);
            pending = null;
        }
        if (!elapsed.IsRunning || elapsed.ElapsedMilliseconds >= 300)
        {
            elapsed.Restart();
            pending = Task.Run(() => Read(hwnd));
        }
    }

    private void DrawMetric(Graphics graphics, Rectangle cell, Font number, Font label, bool speed)
    {
        string prefix = speed ? "" : "TTFT ";
        string value = speed ? metrics.Rate.Split(' ')[0] : metrics.Delay.TrimEnd('m', 's');
        string unit = speed ? UsageStrip.RateUnit : metrics.Delay.Substring(value.Length);
        var grade = speed ? metrics.RateGrade : metrics.DelayGrade;
        Color color = Color.FromArgb(255, Color.FromArgb(Palette[(int)grade]));
        int prefixWidth = TextRenderer.MeasureText(graphics, prefix, label, Size.Empty, Format).Width;
        int valueWidth = TextRenderer.MeasureText(graphics, value, number, Size.Empty, Format).Width;
        int unitWidth = TextRenderer.MeasureText(graphics, unit, label, Size.Empty, Format).Width;
        int x = cell.Left + (cell.Width - prefixWidth - valueWidth - unitWidth) / 2;
        TextRenderer.DrawText(graphics, prefix, label, new Rectangle(x, 0, prefixWidth, Height), Color.White, Format);
        x += prefixWidth;
        TextRenderer.DrawText(graphics, value, number, new Rectangle(x, 0, valueWidth, Height), color, Format);
        x += valueWidth;
        TextRenderer.DrawText(graphics, unit, label, new Rectangle(x, 0, unitWidth, Height), Color.White, Format);
    }

    private void DrawCount(Graphics graphics, Rectangle cell, Font number, Font label, string name, string count)
    {
        int prefix = TextRenderer.MeasureText(graphics, name, label, Size.Empty, Format).Width;
        int value = TextRenderer.MeasureText(graphics, count, number, Size.Empty, Format).Width;
        int x = cell.Left + (cell.Width - prefix - value) / 2;
        TextRenderer.DrawText(graphics, name, label, new Rectangle(x, 0, prefix, Height), Color.White, Format);
        TextRenderer.DrawText(graphics, count, number, new Rectangle(x + prefix, 0, value, Height), Color.White, Format);
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        var graphics = e.Graphics;
        graphics.SmoothingMode = SmoothingMode.AntiAlias;
        float inset = Height * .09f;
        float diameter = Height - inset * 2;
        float scale = (float)Height / StripHeight;
        bool compact = Width < 320 * scale;
        int counts = metrics.ShowTotals ? TotalsWidth : 0;
        int logicalWidth = StripWidth + ActivityWidth + counts;
        int timerWidth = compact ? (int)(84 * scale) : Width * ActivityWidth / logicalWidth;
        int countWidth = Width * counts / logicalWidth / 2;
        int speedLeft = timerWidth + 2 * countWidth;
        int split = speedLeft + (Width - speedLeft) * Divider / StripWidth;
        using (var outline = new GraphicsPath())
        using (var line = new Pen(Color.FromArgb(71, 71, 71), Math.Max(1, Height / 20f)))
        {
            outline.AddArc(inset, inset, diameter, diameter, 90, 180);
            outline.AddArc(Width - inset - diameter, inset, diameter, diameter, -90, 180);
            outline.CloseFigure();
            graphics.FillPath(Brushes.Black, outline);
            graphics.DrawLine(line, split, Height * .23f, split, Height * .77f);
            graphics.DrawLine(line, timerWidth, Height * .23f, timerWidth, Height * .77f);
            if (countWidth > 0)
            {
                graphics.DrawLine(line, timerWidth + countWidth, Height * .23f, timerWidth + countWidth, Height * .77f);
                graphics.DrawLine(line, speedLeft, Height * .23f, speedLeft, Height * .77f);
            }
        }

        using (var number = new Font("Segoe UI Semibold", (compact ? 14.08f : 15.68f) * scale, GraphicsUnit.Pixel))
        using (var label = new Font("Segoe UI", (compact ? 12.96f : 14.72f) * scale, GraphicsUnit.Pixel))
        {
            TextRenderer.DrawText(graphics, metrics.Activity, label, new Rectangle(0, 0, timerWidth, Height),
                Color.White, Format | TextFormatFlags.HorizontalCenter);
            if (countWidth > 0)
            {
                DrawCount(graphics, new Rectangle(timerWidth, 0, countWidth, Height), number, label, "\u4f1a\u8bdd ", metrics.SessionTokens);
                DrawCount(graphics, new Rectangle(timerWidth + countWidth, 0, countWidth, Height), number, label, "\u4eca\u65e5 ", metrics.TodayTokens);
            }
            DrawMetric(graphics, new Rectangle(speedLeft, 0, split - speedLeft, Height), number, label, speed: true);
            DrawMetric(graphics, new Rectangle(split, 0, Width - split, Height), number, label, speed: false);
        }
    }

    public static void Run(string eventName, string python, string script)
    {
        bool created;
        using (var stop = new EventWaitHandle(false, EventResetMode.ManualReset, eventName, out created))
        {
            if (!created) return;
            SetProcessDpiAwarenessContext(new IntPtr(-4));
            using (var live = new LiveUsage(python, script))
            using (var overlay = new ComposerOverlay(live))
            using (var timer = new System.Windows.Forms.Timer { Interval = 100 })
            {
                timer.Tick += (sender, e) =>
                {
                    if (stop.WaitOne(0)) Application.ExitThread();
                    else overlay.Poll();
                };
                timer.Start();
                Application.Run();
            }
        }
    }
}
