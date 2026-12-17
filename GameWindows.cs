using Microsoft.Win32.SafeHandles;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Runtime.InteropServices;

namespace 魔力脚本;

internal sealed record GameWindow(int Pid, nint Handle, bool Responding, bool Minimized);

internal static class GameWindows
{
    private const int Limit = 10;
    private const double DefaultAspect = 16.0 / 9;

    public static GameWindow[] Scan(string exePath)
    {
        var path = GamePath(exePath);
        if (path is null) return [];
        var found = new List<GameWindow>();
        foreach (var process in Process.GetProcessesByName("MCGame"))
        {
            using (process)
            {
                var window = Inspect(process, path);
                if (window is not null) found.Add(window);
            }
        }
        return found.OrderBy(w => w.Pid).ToArray();
    }

    private static string? GamePath(string path)
    {
        if (string.IsNullOrWhiteSpace(path) || !Path.IsPathFullyQualified(path) || path[1] != ':'
            || !string.Equals(Path.GetFileName(path), "MCGame.exe", StringComparison.OrdinalIgnoreCase)
            || !File.Exists(path)) return null;
        return Path.GetFullPath(path);
    }

    private static GameWindow? Inspect(Process process, string path)
    {
        try
        {
            const uint queryLimitedInformation = 0x1000;
            using var handle = OpenProcess(queryLimitedInformation, false, process.Id);
            if (handle.IsInvalid) return null;
            var buffer = new char[32768];
            int size = buffer.Length;
            if (!QueryFullProcessImageNameW(handle, 0, buffer, ref size)
                || !path.Equals(Path.GetFullPath(new string(buffer, 0, size)), StringComparison.OrdinalIgnoreCase))
                return null;

            process.Refresh();
            nint hwnd = process.MainWindowHandle;
            if (!OwnedVisibleWindow(hwnd, process.Id)) return null;
            // IsHungAppWindow reads Windows' hung state without sending a synchronous window message.
            return new GameWindow(process.Id, hwnd, !IsHungAppWindow(hwnd), IsIconic(hwnd));
        }
        catch (Exception ex) when (ex is InvalidOperationException or Win32Exception or ArgumentException or IOException)
        {
            return null; // A process can exit or become inaccessible during enumeration.
        }
    }

    private static bool OwnedVisibleWindow(nint hwnd, int pid) => hwnd != 0 && IsWindowVisible(hwnd)
        && GetWindowThreadProcessId(hwnd, out uint owner) != 0 && owner == pid;

    public static Rectangle[] Layout(Rectangle area, int count) => Layout(area, count, DefaultAspect);

    private static Rectangle[] Layout(Rectangle area, int count, double aspect)
    {
        if (count is < 0 or > Limit) throw new ArgumentOutOfRangeException(nameof(count));
        if (count == 0 || area.Width <= 0 || area.Height <= 0) return [];

        // Compare all grids by usable area after fitting a window inside each cell.
        int columns = 0, rows = 0;
        Size best = Size.Empty;
        for (int c = 1; c <= count; c++)
        {
            int r = (count + c - 1) / c;
            int width = area.Width / c, height = area.Height / r;
            if (width == 0 || height == 0) continue;
            var size = Fit(width, height, aspect);
            if ((long)size.Width * size.Height <= (long)best.Width * best.Height) continue;
            (columns, rows, best) = (c, r, size);
        }
        if (columns == 0) return [];

        var result = new Rectangle[count];
        int top = area.Top + (area.Height - rows * best.Height) / 2;
        for (int i = 0; i < count; i++)
        {
            int row = i / columns;
            int used = Math.Min(columns, count - row * columns);
            int left = area.Left + (area.Width - used * best.Width) / 2;
            result[i] = new Rectangle(left + (i % columns) * best.Width, top + row * best.Height,
                best.Width, best.Height);
        }
        return result;
    }

    private static Size Fit(int width, int height, double aspect) => width > height * aspect
        ? new Size(Math.Max(1, (int)Math.Round(height * aspect)), height)
        : new Size(width, Math.Max(1, (int)Math.Round(width / aspect)));

    public static int Arrange(string exePath, GameWindow[] windows, Rectangle area)
    {
        var path = GamePath(exePath);
        if (path is null || windows.Length == 0 || area.Width <= 0 || area.Height <= 0) return 0;
        var selected = windows.Where(w => w.Responding && !w.Minimized && w.Pid > 0 && w.Handle != 0)
            .DistinctBy(w => w.Handle).OrderBy(w => w.Pid).ToArray();
        if (selected.Length > Limit) throw new ArgumentOutOfRangeException(nameof(windows), "最多排列 10 个窗口。");

        var ready = new List<(GameWindow Window, double Aspect)>();
        foreach (var window in selected)
        {
            if (!CanArrange(window, path) || !GetWindowRect(window.Handle, out var rect)) continue;
            int width = rect.Right - rect.Left, height = rect.Bottom - rect.Top;
            if (width > 0 && height > 0) ready.Add((window, (double)width / height));
        }
        if (ready.Count == 0) return 0;
        var aspects = ready.Select(item => item.Aspect).Order().ToArray();
        var cells = Layout(area, ready.Count, aspects[aspects.Length / 2]);
        const uint noZOrder = 0x0004, noActivate = 0x0010, noOwnerZOrder = 0x0200, asyncWindowPos = 0x4000;
        int dispatched = 0;
        for (int i = 0; i < cells.Length; i++)
        {
            var (window, aspect) = ready[i];
            var cell = cells[i];
            var size = Fit(cell.Width, cell.Height, aspect);
            if (!CanArrange(window, path)) continue;
            if (SetWindowPos(window.Handle, 0, cell.Left + (cell.Width - size.Width) / 2,
                cell.Top + (cell.Height - size.Height) / 2, size.Width, size.Height,
                noZOrder | noActivate | noOwnerZOrder | asyncWindowPos)) dispatched++;
        }
        return dispatched;
    }

    private static bool CanArrange(GameWindow window, string path)
    {
        try
        {
            using var process = Process.GetProcessById(window.Pid);
            var current = Inspect(process, path);
            return current is { Responding: true, Minimized: false } && current.Handle == window.Handle
                && !IsZoomed(window.Handle) && OwnedVisibleWindow(window.Handle, window.Pid);
        }
        catch (Exception ex) when (ex is ArgumentException or InvalidOperationException or Win32Exception)
        {
            return false;
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct NativeRect { public int Left, Top, Right, Bottom; }

    [DllImport("kernel32.dll")]
    private static extern SafeProcessHandle OpenProcess(uint access, bool inherit, int pid);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern bool QueryFullProcessImageNameW(SafeProcessHandle process, uint flags, [Out] char[] path, ref int size);
    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(nint hwnd, out uint pid);
    [DllImport("user32.dll")]
    private static extern bool IsWindowVisible(nint hwnd);
    [DllImport("user32.dll")]
    private static extern bool IsHungAppWindow(nint hwnd);
    [DllImport("user32.dll")]
    private static extern bool IsIconic(nint hwnd);
    [DllImport("user32.dll")]
    private static extern bool IsZoomed(nint hwnd);
    [DllImport("user32.dll")]
    private static extern bool GetWindowRect(nint hwnd, out NativeRect rect);
    [DllImport("user32.dll")]
    private static extern bool SetWindowPos(nint hwnd, nint after, int x, int y, int width, int height, uint flags);
}
