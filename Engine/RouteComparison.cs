using System.Buffers.Binary;
using System.Diagnostics;
using System.Drawing;
using System.Text.Json;

namespace 魔力脚本;

internal sealed record RoutePreview(Point[] Primary, Point[] Secondary, string Summary);

internal sealed class RouteComparison : IDisposable
{
    private readonly NodeHost host = new(); // NodeHost only starts its own worker on first request.
    private int disposed;
    private sealed record Result(Point[] Points, string Description);

    public void Dispose()
    {
        if (Interlocked.Exchange(ref disposed, 1) == 0) host.Dispose();
    }

    public Task<RoutePreview> CalculateAsync(HitGrid grid, string mapPath, int mapId, Point start, Point goal, int mode)
    {
        ObjectDisposedException.ThrowIf(Volatile.Read(ref disposed) != 0, this);
        if (mode is < 0 or > 2) throw new ArgumentOutOfRangeException(nameof(mode));
        return Task.Run(async () =>
        {
            if (!grid.IsWalkable(start.X, start.Y) || !grid.IsWalkable(goal.X, goal.Y))
                return new RoutePreview([], [], "起点或终点越界或被阻挡，未计算路线。");
            Result? js = mode == 0 ? null : await OriginalAsync(grid, mapPath, mapId, start, goal).ConfigureAwait(false);
            if (mode == 1 && js is { Points.Length: > 0 }) return new RoutePreview(js.Points, [], js.Description);
            ObjectDisposedException.ThrowIf(Volatile.Read(ref disposed) != 0, this);
            var timer = Stopwatch.StartNew();
            var points = grid.Route(start, goal);
            var local = Verify(grid, start, goal, points, "C#", timer.Elapsed.TotalMilliseconds);
            if (js is null) return new RoutePreview(local.Points, [], local.Description);
            if (mode == 1) return new RoutePreview(local.Points, [], $"{js.Description}；回退 {local.Description}");
            if (local.Points.Length == 0 && js.Points.Length == 0)
                return new RoutePreview([], [], $"均无有效路线：{local.Description}；{js.Description}");
            var (primary, secondary) = local.Points.Length > 0 ? (local, js) : (js, local);
            string label = secondary.Points.Length > 0 ? "次" : "未绘制";
            return new RoutePreview(primary.Points, secondary.Points, $"主：{primary.Description}；{label}：{secondary.Description}");
        });
    }

    private async Task<Result> OriginalAsync(HitGrid grid, string path, int mapId, Point start, Point goal)
    {
        const string algorithm = "原版 JS";
        var timer = Stopwatch.StartNew();
        Result Fail(string reason) => new([], $"{algorithm}：{reason}（等待 {timer.Elapsed.TotalMilliseconds:F1} ms）");
        try
        {
            // System.Text.Json writes byte[] directly as Base64, without expanding '+' into \u002B.
            byte[] hitBase64;
            using (var stream = File.OpenRead(path))
            {
                if (stream.Length is < 13 or > 4 * 1024 * 1024) return Fail("HIT 文件长度无效或超过 4 MiB");
                var bytes = new byte[(int)stream.Length];
                stream.ReadExactly(bytes);
                if (!bytes.AsSpan(0, 4).SequenceEqual("HIT1"u8) ||
                    BinaryPrimitives.ReadUInt16LittleEndian(bytes.AsSpan(4)) != grid.Width ||
                    BinaryPrimitives.ReadUInt16LittleEndian(bytes.AsSpan(6)) != grid.Height)
                    return Fail("HIT 格式或地图尺寸不匹配");
                hitBase64 = bytes;
            }
            var data = await host.RequestAsync("route.calculate", new
            {
                mapId, hitBase64, start = new[] { start.X, start.Y }, goal = new[] { goal.X, goal.Y }
            }).ConfigureAwait(false);
            if (!data.TryGetProperty("points", out var array) || array.ValueKind != JsonValueKind.Array ||
                !data.TryGetProperty("elapsedMs", out var elapsed) || elapsed.ValueKind != JsonValueKind.Number ||
                !elapsed.TryGetDouble(out double ms) || !double.IsFinite(ms) || ms < 0 ||
                !data.TryGetProperty("cacheHit", out var cached) || cached.ValueKind is not (JsonValueKind.True or JsonValueKind.False))
                return Fail("返回格式异常");
            if (array.GetArrayLength() > 300_000) return Fail("路径点数超限");
            var points = new List<Point>(array.GetArrayLength() + 1);
            foreach (var pair in array.EnumerateArray())
            {
                if (pair.ValueKind != JsonValueKind.Array || pair.GetArrayLength() != 2 ||
                    pair[0].ValueKind != JsonValueKind.Number || !pair[0].TryGetInt32(out int x) ||
                    pair[1].ValueKind != JsonValueKind.Number || !pair[1].TryGetInt32(out int y))
                    return Fail("坐标格式异常");
                var point = new Point(x, y);
                if (points.Count == 0 && point != start) points.Add(start);
                points.Add(point);
            }
            return Verify(grid, start, goal, points.ToArray(), cached.GetBoolean() ? "原版 JS（缓存）" : algorithm, ms);
        }
        catch (ObjectDisposedException) { throw; }
        catch (InvalidOperationException ex) { return Fail(ex.Message.ReplaceLineEndings(" ")); }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException)
        {
            return Fail("无法读取 HIT 文件或启动引擎");
        }
    }

    private static Result Verify(HitGrid grid, Point start, Point goal, Point[] points, string algorithm, double ms)
    {
        Result Fail(string message) => new([], $"{algorithm}：{message}（{ms:F1} ms）");
        if (points.Length == 0) return Fail("未找到路线或搜索超限");
        if (points[0] != start || points[^1] != goal) return Fail("起终点不匹配");
        double length = 0;
        int budget = 2_000_000;
        for (int i = 1; i < points.Length; i++)
        {
            var a = points[i - 1];
            var b = points[i];
            if (!grid.IsWalkable(b.X, b.Y)) return Fail($"第 {i} 段终点越界或被阻挡");
            int dx = Math.Abs(b.X - a.X), dy = Math.Abs(b.Y - a.Y);
            budget -= dx + dy;
            if (budget < 0) return Fail("像素复核开销超限");
            length += Math.Sqrt((double)dx * dx + (double)dy * dy);
            if (!ClearSegment(grid, a, b, dx, dy)) return Fail($"第 {i} 段穿墙或切角");
        }
        return new Result(points, $"{algorithm} {points.Length} 点 · {length:F1} px · {ms:F1} ms");
    }

    // Traverse from pixel center to pixel center. Compare exact boundary crossing times;
    // ties touch a corner, so both adjacent side cells must also be clear.
    private static bool ClearSegment(HitGrid grid, Point a, Point b, int dx, int dy)
    {
        int sx = Math.Sign(b.X - a.X), sy = Math.Sign(b.Y - a.Y);
        int x = a.X, y = a.Y, ix = 0, iy = 0;
        while (ix < dx || iy < dy)
        {
            long nextX = (2L * ix + 1) * dy, nextY = (2L * iy + 1) * dx;
            if (nextX == nextY && (!grid.IsWalkable(x + sx, y) || !grid.IsWalkable(x, y + sy))) return false;
            if (nextX <= nextY) { x += sx; ix++; }
            if (nextY <= nextX) { y += sy; iy++; }
            if (!grid.IsWalkable(x, y)) return false;
        }
        return true;
    }
}
