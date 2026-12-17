using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;

namespace 魔力脚本;

internal sealed class WorldCanvas : Control
{
    public event Action<string>? Info;

    private HitGrid? map;
    private Bitmap? image;
    private CancellationTokenSource? painting;
    private Point? player, start, goal, hover, drag;
    private Point[] path = [];
    private Point[] secondary = [];
    private PointF[] line = [];
    private PointF[] secondaryLine = [];
    private readonly RouteComparison comparison = new();
    private string mapPath = "";
    private int mapId, routeMode = 1;
    private RectangleF lineBounds;
    private long routeVersion;
    private float zoom = 1;
    private PointF pan;
    private string placeholder = "暂无地图";
    private static readonly Color Aqua = Color.FromArgb(85, 237, 220);
    private static readonly Color Gold = Color.FromArgb(255, 211, 89);

    public WorldCanvas()
    {
        DoubleBuffered = true;
        ResizeRedraw = true;
        BackColor = Color.FromArgb(13, 20, 31);
        ForeColor = Color.FromArgb(203, 221, 239);
        Cursor = Cursors.Cross;
        TabStop = true;
        AccessibleName = "离线地图";
    }

    public void SetRouteMode(int mode)
    {
        if (routeMode == mode) return;
        routeMode = mode;
        ClearRoute();
    }

    public void SetMap(HitGrid? grid) => SetMapSource(grid, "", 0);

    public void SetMapSource(HitGrid? grid, string file, int id)
    {
        if (IsDisposed || Disposing) return;
        if (ReferenceEquals(grid, map) && file == mapPath && id == mapId && (image != null || painting != null)) return;
        StopPainting();
        mapPath = file;
        mapId = id;
        map = grid is { Width: > 0, Height: > 0 } ? grid : null;
        hover = drag = null;
        zoom = 1;
        pan = default;
        placeholder = map == null ? "暂无地图" : "正在绘制地图…";
        ClearRoute();
        if (map != null) LoadImage(map);
    }

    private void StopPainting()
    {
        painting?.Cancel();
        painting = null;
        image?.Dispose();
        image = null;
    }

    private async void LoadImage(HitGrid grid)
    {
        using var request = new CancellationTokenSource();
        painting = request;
        var token = request.Token;
        try
        {
            var result = await Task.Run(() => Rasterize(grid, token), token);
            if (token.IsCancellationRequested) result.Dispose();
            else { image = result; Invalidate(); }
        }
        catch (Exception) when (token.IsCancellationRequested) { }
        catch (Exception)
        {
            placeholder = "地图绘制失败";
            Invalidate();
            Info?.Invoke(placeholder);
        }
        finally { if (painting == request) painting = null; }
    }

    private static Bitmap Rasterize(HitGrid grid, CancellationToken token)
    {
        var bitmap = new Bitmap(grid.Width, grid.Height, PixelFormat.Format32bppPArgb);
        try
        {
            var row = new int[grid.Width];
            var bits = bitmap.LockBits(new Rectangle(Point.Empty, bitmap.Size), ImageLockMode.WriteOnly, bitmap.PixelFormat);
            try
            {
                for (int y = 0; y < grid.Height; y++)
                {
                    token.ThrowIfCancellationRequested();
                    for (int x = 0; x < row.Length; x++)
                        row[x] = grid.IsWalkable(x, y) ? unchecked((int)0xff52798a) : unchecked((int)0xff1d2a3c);
                    Marshal.Copy(row, 0, bits.Scan0 + y * bits.Stride, row.Length);
                }
            }
            finally { bitmap.UnlockBits(bits); }
            return bitmap;
        }
        catch { bitmap.Dispose(); throw; }
    }

    public void SetPlayer(Point? point)
    {
        if (player == point) return;
        player = point;
        Invalidate();
    }

    public void ClearRoute()
    {
        routeVersion++;
        start = goal = null;
        path = [];
        line = [];
        secondary = [];
        secondaryLine = [];
        lineBounds = RectangleF.Empty;
        Invalidate();
    }

    // 仅格式化显示；栅格命中、标记与寻路始终使用原始整数。
    internal static string Coordinates(Point p) =>
        FormattableString.Invariant($"{p.X},{p.Y} → {p.X / 10m:0.0},{p.Y / 10m:0.0}");

    private int RowHeight => Font.Height + LogicalToDeviceUnits(2);
    private int Bar => RowHeight * 3;
    private Rectangle View => new(0, 0, ClientSize.Width, Math.Max(0, ClientSize.Height - Bar));

    protected override void OnResize(EventArgs e)
    {
        hover = null;
        base.OnResize(e);
    }

    private RectangleF BoundsOfMap()
    {
        var v = View;
        if (map == null || v.Width <= 0 || v.Height <= 0) return RectangleF.Empty;
        float scale = zoom * Math.Min((float)v.Width / map.Width, (float)v.Height / map.Height);
        float w = map.Width * scale, h = map.Height * scale;
        float dx = Math.Max(0, (w - v.Width) / 2), dy = Math.Max(0, (h - v.Height) / 2);
        pan = new PointF(Math.Clamp(pan.X, -dx, dx), Math.Clamp(pan.Y, -dy, dy));
        return new RectangleF((v.Width - w) / 2 + pan.X, (v.Height - h) / 2 + pan.Y, w, h);
    }

    private bool Inside(Point p) => map != null && (uint)p.X < (uint)map.Width && (uint)p.Y < (uint)map.Height;

    private Point? Cell(Point p)
    {
        var r = BoundsOfMap();
        if (map == null || image == null || !View.Contains(p) || !r.Contains(p)) return null;
        var cell = new Point((int)((p.X - r.X) / r.Width * map.Width), (int)((p.Y - r.Y) / r.Height * map.Height));
        return Inside(cell) ? cell : null;
    }

    protected override void OnMouseWheel(MouseEventArgs e)
    {
        base.OnMouseWheel(e);
        if (map == null || !View.Contains(e.Location)) return;
        var r = BoundsOfMap();
        float old = zoom;
        zoom = Math.Clamp(zoom * MathF.Pow(1.25f, e.Delta / 120f), 1, 64);
        pan = new PointF(e.X - (e.X - r.Left) * zoom / old - (View.Width - r.Width * zoom / old) / 2,
                         e.Y - (e.Y - r.Top) * zoom / old - (View.Height - r.Height * zoom / old) / 2);
        hover = Cell(e.Location);
        Invalidate();
    }

    protected override void OnMouseMove(MouseEventArgs e)
    {
        base.OnMouseMove(e);
        if (drag is Point last && e.Button.HasFlag(MouseButtons.Middle))
        {
            pan.X += e.X - last.X;
            pan.Y += e.Y - last.Y;
            drag = e.Location;
            Invalidate();
        }
        var next = Cell(e.Location);
        if (hover == next) return;
        hover = next;
        Invalidate(new Rectangle(0, View.Bottom, Width, Bar));
    }

    protected override void OnMouseLeave(EventArgs e)
    {
        base.OnMouseLeave(e);
        hover = null;
        Invalidate();
    }

    protected override void OnMouseCaptureChanged(EventArgs e)
    {
        base.OnMouseCaptureChanged(e);
        if (!Capture) drag = null;
    }

    protected override void OnMouseDown(MouseEventArgs e)
    {
        base.OnMouseDown(e);
        Focus();
        if (e.Button == MouseButtons.Middle)
        {
            if (e.Clicks > 1) { zoom = 1; pan = default; hover = null; Invalidate(); }
            else drag = e.Location;
            return;
        }
        if (e.Button == MouseButtons.Right) { ClearRoute(); Info?.Invoke("路线已清空"); return; }
        if (e.Button != MouseButtons.Left || map == null || Cell(e.Location) is not Point p) return;
        if (!map.IsWalkable(p.X, p.Y)) { Info?.Invoke("此处为障碍，请重新选点"); return; }
        if (start is not Point from || goal != null)
        {
            ClearRoute();
            start = p;
            Info?.Invoke($"起点 ({p.X}, {p.Y})，请选择终点");
        }
        else
        {
            goal = p;
            Invalidate();
            FindRoute(map, from, p, ++routeVersion);
        }
    }

    private async void FindRoute(HitGrid grid, Point from, Point to, long version)
    {
        Info?.Invoke("正在计算离线路线…");
        RoutePreview result;
        try { result = await comparison.CalculateAsync(grid, mapPath, mapId, from, to, mapPath.Length == 0 ? 0 : routeMode); }
        catch (Exception)
        {
            if (!IsDisposed && !Disposing && version == routeVersion) { goal = null; Invalidate(); Info?.Invoke("计算失败，请重选终点"); }
            return;
        }
        if (IsDisposed || Disposing || version != routeVersion || !ReferenceEquals(grid, map)) return;
        path = result.Primary;
        secondary = result.Secondary;
        lineBounds = RectangleF.Empty;
        if (path.Length == 0 && secondary.Length == 0) goal = null;
        Invalidate();
        string note = goal == null ? "无法到达，请重选终点" : $"终点 ({to.X}, {to.Y})";
        Info?.Invoke($"{result.Summary} · {note}");
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        base.OnPaint(e);
        var g = e.Graphics;
        var view = View;
        if (map == null || image == null || view.IsEmpty)
        {
            TextRenderer.DrawText(g, placeholder, Font, ClientRectangle, ForeColor,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine);
            return;
        }
        if (e.ClipRectangle.IntersectsWith(view))
        {
            var state = g.Save();
            g.SetClip(view, CombineMode.Intersect);
            var r = BoundsOfMap();
            float scale = r.Width / map.Width;
            PointF Center(Point p) => new(r.X + (p.X + .5f) * scale, r.Y + (p.Y + .5f) * scale);
            g.InterpolationMode = InterpolationMode.NearestNeighbor;
            g.PixelOffsetMode = PixelOffsetMode.Half;
            g.DrawImage(image, r, new RectangleF(0, 0, image.Width, image.Height), GraphicsUnit.Pixel);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            if (path.Length > 1 || secondary.Length > 1)
            {
                if (lineBounds != r)
                {
                    if (line.Length != path.Length) line = new PointF[path.Length];
                    for (int i = 0; i < path.Length; i++) line[i] = Center(path[i]);
                    if (secondaryLine.Length != secondary.Length) secondaryLine = new PointF[secondary.Length];
                    for (int i = 0; i < secondary.Length; i++) secondaryLine[i] = Center(secondary[i]);
                    lineBounds = r;
                }
                if (line.Length > 1)
                {
                    using var edge = new Pen(BackColor, 4) { LineJoin = LineJoin.Round };
                    using var ink = new Pen(Aqua, 2) { LineJoin = LineJoin.Round };
                    g.DrawLines(edge, line);
                    g.DrawLines(ink, line);
                }
                if (secondaryLine.Length > 1)
                {
                    // 仅覆盖虚线段，重合部分的间隙仍能看到主路线。
                    using var edge = new Pen(BackColor, 5) { DashPattern = [2.4f, 1.8f], LineJoin = LineJoin.Round };
                    using var ink = new Pen(Color.FromArgb(255, 157, 66), 3) { DashPattern = [4f, 3f], LineJoin = LineJoin.Round };
                    g.DrawLines(edge, secondaryLine);
                    g.DrawLines(ink, secondaryLine);
                }
            }
            void Mark(Point? cell, Color color, float radius)
            {
                if (cell is not Point p || !Inside(p) || !map.IsWalkable(p.X, p.Y)) return;
                var c = Center(p);
                var dot = new RectangleF(c.X - radius, c.Y - radius, radius * 2, radius * 2);
                using var fill = new SolidBrush(color);
                using var border = new Pen(BackColor, 2);
                g.FillEllipse(fill, dot);
                g.DrawEllipse(border, dot);
            }
            Mark(start, Aqua, 5);
            Mark(goal, Color.Salmon, 5);
            Mark(player, Gold, 7);
            g.Restore(state);
        }
        int inset = LogicalToDeviceUnits(4);
        int width = Math.Max(0, view.Width - 2 * inset);
        const TextFormatFlags style = TextFormatFlags.SingleLine | TextFormatFlags.VerticalCenter |
            TextFormatFlags.NoPrefix | TextFormatFlags.NoPadding;
        void DrawRow(int row, string text, Color color, string suffix = "")
        {
            var bounds = new Rectangle(inset, view.Bottom + row * RowHeight, width, RowHeight);
            bool Fits(string value) => TextRenderer.MeasureText(g, value, Font, Size.Empty, style).Width <= width;
            if (suffix.Length > 0 && Fits(text + suffix))
                text += suffix;
            else if (!Fits(text))
                text = text.Replace(" ", "").Replace("游戏候选÷10（未证实）", "候选÷10未证实");
            TextRenderer.DrawText(g, text, Font, bounds, color, style | TextFormatFlags.EndEllipsis);
        }
        DrawRow(0, "原始 → 游戏候选÷10（未证实）", ForeColor, $"   {zoom:0.#}×");
        DrawRow(1, player is Point a && Inside(a) ? $"角色 {Coordinates(a)}" : "角色 —", Gold);
        if (hover is Point h && Inside(h))
            DrawRow(2, $"鼠标 {Coordinates(h)}", Aqua, map.IsWalkable(h.X, h.Y) ? "  可走" : "  障碍");
        else DrawRow(2, "鼠标 —", Aqua);
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing && !IsDisposed) { routeVersion++; StopPainting(); comparison.Dispose(); }
        base.Dispose(disposing);
    }
}
