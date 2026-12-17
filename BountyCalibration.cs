using System.Drawing.Imaging;
using System.Runtime.InteropServices;

namespace 魔力脚本;

// Fixed client coordinates only. No search for a similar button elsewhere.
internal sealed class BountyCalibration
{
    private readonly int[] pixels;
    public BountyStage Stage { get; }
    public Size FrameSize { get; }
    public Rectangle Region { get; }
    public Point Center => new(Region.Left + Region.Width / 2, Region.Top + Region.Height / 2);
    public static bool IsAction(BountyStage stage) => stage is BountyStage.Accept or BountyStage.Track or BountyStage.Deliver;

    private BountyCalibration(BountyStage stage, Size size, Rectangle region, int[] sample)
        => (Stage, FrameSize, Region, pixels) = (stage, size, region, sample);

    public static BountyCalibration? Create(BountyStage stage, Bitmap frame, Rectangle region)
    {
        if ((!IsAction(stage) && stage is not (BountyStage.Waiting or BountyStage.Done)) ||
            region.Width is < 16 or > 512 || region.Height is < 10 or > 256 ||
            !new Rectangle(Point.Empty, frame.Size).Contains(region)) return null;
        var sample = Read(frame, region);
        // A plain fill or a single stray pixel is not a stage marker.
        double sum = 0, squares = 0;
        foreach (int pixel in sample)
        {
            int value = ((pixel >> 16 & 255) + 2 * (pixel >> 8 & 255) + (pixel & 255)) / 4;
            sum += value;
            squares += value * value;
        }
        if (squares / sample.Length - Math.Pow(sum / sample.Length, 2) < 18 * 18) return null;
        return new(stage, frame.Size, region, sample);
    }

    private static int[] Read(Bitmap frame, Rectangle region)
    {
        var result = new int[region.Width * region.Height];
        var data = frame.LockBits(region, ImageLockMode.ReadOnly, PixelFormat.Format32bppRgb);
        try
        {
            for (int y = 0; y < region.Height; y++)
                Marshal.Copy(data.Scan0 + y * data.Stride, result, y * region.Width, region.Width);
        }
        finally { frame.UnlockBits(data); }
        return result;
    }

    public static BountyStage Match(Bitmap frame, IEnumerable<BountyCalibration> samples)
    {
        var result = BountyStage.Unknown;
        foreach (var sample in samples)
        {
            if (frame.Size != sample.FrameSize) return BountyStage.Unknown;
            var current = Read(frame, sample.Region);
            int error = 0, changed = 0;
            for (int i = 0; i < current.Length; i++)
            {
                int a = sample.pixels[i], b = current[i];
                int delta = Math.Max(Math.Abs((a & 255) - (b & 255)), Math.Max(
                    Math.Abs((a >> 8 & 255) - (b >> 8 & 255)), Math.Abs((a >> 16 & 255) - (b >> 16 & 255))));
                error += delta;
                if (delta > 16) changed++;
            }
            // A second plausible match vetoes the click, even if one match is exact.
            if (error > current.Length * 10 || changed * 100 > current.Length * 8) continue;
            if (result != BountyStage.Unknown || error > current.Length * 3 || changed * 1000 > current.Length * 3)
                return BountyStage.Unknown;
            result = sample.Stage;
        }
        return result;
    }
}
