using System.Drawing.Imaging;
using System.Runtime.InteropServices;

namespace 魔力脚本;

internal sealed class BountyWindowPort(IEnumerable<BountyCalibration> samples, Func<Bitmap?> capture,
    Func<Point, bool> click) : IBountyPort
{
    private readonly BountyCalibration[] snapshot = samples.ToArray();

    public BountyStage Observe()
    {
        using var frame = capture();
        return frame == null ? BountyStage.Unknown : BountyCalibration.Match(frame, snapshot);
    }

    public bool TryClick(BountyStage expected)
    {
        if (!BountyCalibration.IsAction(expected) || Observe() != expected) return false;
        return click(snapshot.Single(s => s.Stage == expected).Center);
    }
}

internal sealed record BountyWindowTarget(string Path, GameWindow Window, Size Size)
{
    private nint Hwnd => Window.Handle;
    public override string ToString() => $"PID {Window.Pid} · 0x{Hwnd:X} · {Size.Width}×{Size.Height}";

    public static IEnumerable<BountyWindowTarget> Find(string path)
    {
        foreach (var w in GameWindows.Scan(path))
            if (w.Responding && !w.Minimized && GetClientRect(w.Handle, out var r) &&
                r.Right is > 0 and <= 8192 && r.Bottom is > 0 and <= 4320)
                yield return new(path, w, new Size(r.Right, r.Bottom));
    }

    private bool Valid() => Find(Path).Contains(this) && IsWindowEnabled(Hwnd) &&
        GetWindowThreadProcessId(Hwnd, out uint pid) != 0 && pid == Window.Pid;

    public Bitmap? Capture()
    {
        if (!Valid()) return null;
        var image = new Bitmap(Size.Width, Size.Height, PixelFormat.Format32bppRgb);
        bool keep = false;
        try
        {
            var source = GetDC(Hwnd);
            if (source == 0) return null;
            try
            {
                using var graphics = Graphics.FromImage(image);
                var dc = graphics.GetHdc();
                try
                {
                    if (!BitBlt(dc, 0, 0, Size.Width, Size.Height, source, 0, 0, 0x00CC0020)) return null;
                }
                finally { graphics.ReleaseHdc(dc); }
            }
            finally { ReleaseDC(Hwnd, source); }
            if (!Valid()) return null;
            keep = true;
            return image;
        }
        finally { if (!keep) image.Dispose(); }
    }

    public bool Click(Point p)
    {
        if (!new Rectangle(Point.Empty, Size).Contains(p) || !Valid()) return false;
        Point screen = p;
        if (!ClientToScreen(Hwnd, ref screen) || WindowFromPoint(screen) != Hwnd) return false;
        nint location = p.X | (p.Y << 16);
        return PostMessageW(Hwnd, 0x0201, 1, location) && PostMessageW(Hwnd, 0x0202, 0, location);
    }

    [StructLayout(LayoutKind.Sequential)] private struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("user32")] private static extern bool GetClientRect(nint hwnd, out Rect rect);
    [DllImport("user32")] private static extern bool IsWindowEnabled(nint hwnd);
    [DllImport("user32")] private static extern uint GetWindowThreadProcessId(nint hwnd, out uint pid);
    [DllImport("user32")] private static extern nint GetDC(nint hwnd);
    [DllImport("user32")] private static extern int ReleaseDC(nint hwnd, nint dc);
    [DllImport("gdi32")] private static extern bool BitBlt(nint to, int x, int y, int w, int h, nint from, int sx, int sy, uint op);
    [DllImport("user32")] private static extern bool ClientToScreen(nint hwnd, ref Point point);
    [DllImport("user32")] private static extern nint WindowFromPoint(Point point);
    [DllImport("user32")] private static extern bool PostMessageW(nint hwnd, uint message, nint wParam, nint lParam);
}
