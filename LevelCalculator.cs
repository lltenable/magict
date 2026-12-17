using System.Text.Json;

namespace 魔力脚本;

public enum LevelTrack { Character, CharacterRebirth, Pet, PetRebirth }
public sealed record LevelProgress(int Level, long Experience, long CurrentThreshold, long? NextThreshold, long ExperienceToNext, bool IsRebirth);

public static class LevelCalculator
{
    private static readonly Lazy<IReadOnlyDictionary<LevelTrack, long[]>> Catalog = new(Load);
    private static IReadOnlyDictionary<LevelTrack, long[]> Load()
    {
        try
        {
            var file = Path.Combine(AppContext.BaseDirectory, "Data", "LevelCatalog.json");
            using var doc = JsonDocument.Parse(File.ReadAllText(file));
            var result = new Dictionary<LevelTrack, long[]>();
            foreach (var (name, track) in new[] { ("character", LevelTrack.Character), ("characterRebirth", LevelTrack.CharacterRebirth), ("pet", LevelTrack.Pet), ("petRebirth", LevelTrack.PetRebirth) })
            {
                if (!doc.RootElement.TryGetProperty(name, out var element)) continue;
                var values = element.EnumerateArray().Select(x => x.GetInt64()).ToArray();
                if (values.Length == 0 || values.Any(x => x < 0 || x > 9007199254740991L) || values.Zip(values.Skip(1)).Any(p => p.First >= p.Second)) continue;
                result[track] = values;
            }
            return result;
        }
        catch { return new Dictionary<LevelTrack, long[]>(); }
    }
    public static IReadOnlyList<LevelTrack> AvailableTracks => Catalog.Value.Keys.ToArray();
    public static bool TryGetProgress(LevelTrack track, double experience, out LevelProgress? progress)
    {
        progress = null;
        if (!double.IsFinite(experience) || experience < 0 || experience > 9007199254740991d || experience != Math.Truncate(experience)) return false;
        if (!Catalog.Value.TryGetValue(track, out var thresholds)) return false;
        var exp = (long)experience;
        var index = Array.BinarySearch(thresholds, exp);
        index = index >= 0 ? index : (~index) - 1;
        index = Math.Clamp(index, 0, thresholds.Length - 1);
        var nextIndex = index + 1;
        var next = nextIndex < thresholds.Length ? thresholds[nextIndex] : (long?)null;
        progress = new LevelProgress(index + 1, exp, thresholds[index], next, next is null ? 0 : next.Value - exp, track is LevelTrack.CharacterRebirth or LevelTrack.PetRebirth);
        return true;
    }
    public static long? GetThreshold(LevelTrack track, int level)
    {
        if (level < 1 || !Catalog.Value.TryGetValue(track, out var values) || level > values.Length) return null;
        return values[level - 1];
    }
}
