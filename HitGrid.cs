using System.Buffers.Binary;
using System.Drawing;

namespace 魔力脚本;

internal sealed class HitGrid
{
    private const int MaxPixels = 32 * 1024 * 1024;
    private const int MaxVisits = 300_000;
    private readonly byte[] bits;
    public int Width { get; }
    public int Height { get; }

    private HitGrid(int width, int height, byte[] data) => (Width, Height, bits) = (width, height, data);

    public static HitGrid Load(string path)
    {
        using var file = File.OpenRead(path);
        if (file.Length is < 13 or > MaxPixels + 65536L)
            throw new InvalidDataException("HIT1 文件长度异常。");
        Span<byte> header = stackalloc byte[12];
        file.ReadExactly(header);
        if (!header[..4].SequenceEqual("HIT1"u8)) throw new InvalidDataException("缺少 HIT1 标识。");
        int width = BinaryPrimitives.ReadUInt16LittleEndian(header[4..]);
        int height = BinaryPrimitives.ReadUInt16LittleEndian(header[6..]);
        long pixels = (long)width * height;
        if (pixels is 0 or > MaxPixels) throw new InvalidDataException("地图尺寸无效或超限。");
        uint bytes = BinaryPrimitives.ReadUInt32LittleEndian(header[8..]);
        // The three reference maps reserve bits through index width * height + width.
        if (bytes != (pixels + width + 8) / 8 && bytes != (pixels + 7) / 8)
            throw new InvalidDataException("HIT1 位图长度与地图尺寸不符。");
        var data = new byte[bytes];
        int total = data.Length * 8, cursor = 0;
        bool marked = false;
        while (cursor < total)
        {
            int run = 0;
            for (int shift = 0; ; shift += 7)
            {
                int part = file.ReadByte();
                if (part < 0 || shift > 21) throw new InvalidDataException("HIT1 游程截断或过长。");
                run |= (part & 127) << shift;
                if (part < 128) break;
            }
            if (run > total - cursor || (run == 0 && (cursor != 0 || marked)))
                throw new InvalidDataException("HIT1 游程越界或为空。");
            int end = cursor + run;
            if (marked)
                for (int i = cursor; i < end; i++) data[i >> 3] |= (byte)(1 << (i & 7));
            cursor = end;
            marked = !marked;
        }
        if (file.ReadByte() != -1) throw new InvalidDataException("HIT1 位图末尾存在多余数据。");
        return new HitGrid(width, height, data);
    }

    public bool IsWalkable(int x, int y)
    {
        if ((uint)x >= Width || (uint)y >= Height) return false;
        int bit = y * Width + x;
        return (bits[bit >> 3] & (1 << (bit & 7))) != 0;
    }

    // Weighted A* on individual pixels. The preview includes both endpoints and need not be shortest.
    public Point[] Route(Point start, Point goal)
    {
        if (!IsWalkable(start.X, start.Y) || !IsWalkable(goal.X, goal.Y)) return [];
        if (start == goal) return [start];
        int origin = start.Y * Width + start.X;
        int target = goal.Y * Width + goal.X;
        var nodes = new Dictionary<int, (int Cost, int Parent)> { [origin] = (0, -1) };
        var open = new PriorityQueue<(int Index, int Cost), int>();
        open.Enqueue((origin, 0), 0);
        for (int visit = 0; visit < MaxVisits && open.TryDequeue(out var current, out _); visit++)
        {
            var node = nodes[current.Index];
            if (node.Cost != current.Cost) continue;
            // Closed nodes use a negative cost so a weighted search cannot repeatedly reopen them.
            nodes[current.Index] = (-1, node.Parent);
            if (current.Index == target)
            {
                var path = new List<Point>();
                for (int i = target; i != -1; i = nodes[i].Parent)
                    path.Add(new Point(i % Width, i / Width));
                path.Reverse();
                return path.ToArray();
            }
            int x = current.Index % Width, y = current.Index / Width;
            for (int dy = -1; dy <= 1; dy++)
            for (int dx = -1; dx <= 1; dx++)
            {
                int nx = x + dx, ny = y + dy;
                if ((dx == 0 && dy == 0) || !IsWalkable(nx, ny)) continue;
                bool diagonal = dx != 0 && dy != 0;
                if (diagonal && (!IsWalkable(nx, y) || !IsWalkable(x, ny))) continue;
                int index = ny * Width + nx, cost = current.Cost + (diagonal ? 14 : 10);
                if (nodes.TryGetValue(index, out var old) && old.Cost <= cost) continue;
                if (nodes.Count >= MaxVisits || open.Count >= MaxVisits) return [];
                nodes[index] = (cost, current.Index);
                int ax = Math.Abs(nx - goal.X), ay = Math.Abs(ny - goal.Y);
                int heuristic = 10 * Math.Max(ax, ay) + 4 * Math.Min(ax, ay);
                open.Enqueue((index, cost), cost + 2 * heuristic);
            }
        }
        return [];
    }
}
