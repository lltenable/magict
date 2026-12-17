using System.Text;
using System.Text.Json;

namespace 魔力脚本;

internal sealed class PlaceCatalog
{
    private sealed record Map(int Id, string Name, int Width, int Height, int Level);
    private sealed record Npc(int Id, string Name, int? MapId, int X, int Y, string QidRaw);
    private sealed record Quest(int Id, string Name, int StartNpc, int FinishNpc);
    private sealed record Loop(int Id, string Name, int NpcId);
    private sealed record MapCreature(int MapId, int MonsterId, string? Name, int Rows);
    private sealed record NpcCreature(int NpcId, int MonsterId, string? Name, int Rows);
    private sealed record Data(int Version, Map[] Maps, Npc[] Npcs, Quest[] Quests, Loop[] Loops,
        MapCreature[] MapCreatures, NpcCreature[] NpcCreatures);

    internal sealed record Row(int Id, string Name, string Location, string Summary);
    private readonly Dictionary<int, Map> maps;
    private readonly Dictionary<int, Npc> npcs;
    private readonly ILookup<int, Npc> residents;
    private readonly ILookup<int, string> quests;
    private readonly ILookup<int, string> mapMonsters;
    private readonly ILookup<int, string> npcMonsters;
    private readonly int[] missing;
    internal string MissingIds => string.Join("、", missing);

    internal static PlaceCatalog Load()
    {
        using var stream = File.OpenRead(Path.Combine(AppContext.BaseDirectory, "Data", "PlaceCatalog.json"));
        var data = JsonSerializer.Deserialize<Data>(stream, new JsonSerializerOptions
        {
            PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
            RespectRequiredConstructorParameters = true,
            RespectNullableAnnotations = true
        });
        if (data is not { Version: 1 } || data.Maps.Length == 0 || data.Npcs.Length == 0 ||
            data.Maps.Contains(null) || data.Npcs.Contains(null) || data.Quests.Contains(null) ||
            data.Loops.Contains(null) || data.MapCreatures.Any(m => m is null || m.Rows <= 0) ||
            data.NpcCreatures.Any(m => m is null || m.Rows <= 0))
            throw new InvalidDataException("资料版本或内容无效");
        return new PlaceCatalog(data);
    }

    private PlaceCatalog(Data data)
    {
        maps = data.Maps.ToDictionary(m => m.Id);
        npcs = data.Npcs.ToDictionary(n => n.Id);
        residents = data.Npcs.Where(n => n.MapId.HasValue).ToLookup(n => n.MapId!.Value);
        missing = residents.Select(g => g.Key).Concat(data.MapCreatures.Select(m => m.MapId))
            .Except(maps.Keys).Order().ToArray();
        var starts = data.Quests.Where(q => q.StartNpc != 0).Select(q => (q.StartNpc, $"接取 · {q.Name} [{q.Id}]"));
        var ends = data.Quests.Where(q => q.FinishNpc != 0).Select(q => (q.FinishNpc, $"交付 · {q.Name} [{q.Id}]"));
        var loops = data.Loops.Select(q => (q.NpcId, $"循环关联 · {q.Name} [{q.Id}]"));
        quests = starts.Concat(ends).Concat(loops).ToLookup(q => q.Item1, q => q.Item2);
        mapMonsters = data.MapCreatures.ToLookup(m => m.MapId, m => Monster(m.Name, m.MonsterId, m.Rows));
        npcMonsters = data.NpcCreatures.ToLookup(m => m.NpcId, m => Monster(m.Name, m.MonsterId, m.Rows));
    }

    private static string Monster(string? name, int id, int rows) => $"{name ?? "名称未知"} [{id}] · {rows} 条记录";
    private static string Name(Npc npc) => string.IsNullOrWhiteSpace(npc.Name) ? "（未命名）" : npc.Name;
    private static string Position(Npc npc) => $"({npc.X}, {npc.Y})";
    private string Location(int? id) => id is null ? "地图编号为空" :
        $"{maps.GetValueOrDefault(id.Value)?.Name ?? "未收录地图"} [{id}]";

    private static bool Matches(string term, int? id, string? name) => term.Length == 0 ||
        (int.TryParse(term, out int number) ? number == id : name?.Contains(term, StringComparison.OrdinalIgnoreCase) == true);

    internal Row[] Search(bool showMaps, string mapTerm, string npcTerm)
    {
        bool MatchNpc(Npc n) => Matches(npcTerm, n.Id, Name(n));
        if (!showMaps)
            return npcs.Values.Where(n => MatchNpc(n) && Matches(mapTerm, n.MapId,
                    n.MapId is int id ? maps.GetValueOrDefault(id)?.Name : null))
                .Select(n => new Row(n.Id, Name(n), Location(n.MapId), Position(n))).ToArray();

        // 未收录编号只作查询引用，默认列表不把它们计为地图实体。
        IEnumerable<int> ids = maps.Keys;
        if (mapTerm.Length != 0 || npcTerm.Length != 0) ids = ids.Concat(missing);
        return ids.Where(id => Matches(mapTerm, id, maps.GetValueOrDefault(id)?.Name) &&
                (npcTerm.Length == 0 || residents[id].Any(MatchNpc)))
            .Select(id => new Row(id, maps.GetValueOrDefault(id)?.Name ?? "未收录（仅引用）",
                residents[id].Count().ToString(), mapMonsters[id].Count().ToString())).ToArray();
    }

    internal string Describe(bool showMaps, int id)
    {
        var text = new StringBuilder();
        if (showMaps)
        {
            text.AppendLine(Location(id));
            if (maps.TryGetValue(id, out var map))
                text.AppendLine($"尺寸：{map.Width} × {map.Height}　等级：{map.Level}");
            Section(text, "地图怪物", mapMonsters[id]);
            text.AppendLine().AppendLine($"NPC 与关联任务（{residents[id].Count()} 位）");
            foreach (var n in residents[id])
            {
                text.AppendLine($"{Name(n)} [{n.Id}]　{Position(n)}");
                foreach (string role in quests[n.Id]) text.AppendLine("    " + role);
            }
        }
        else
        {
            var n = npcs[id];
            text.AppendLine($"{Name(n)} [{n.Id}]").AppendLine(Location(n.MapId))
                .AppendLine($"坐标：{Position(n)}").AppendLine($"qid 原值：{n.QidRaw}");
            Section(text, "关联任务", quests[id]);
            Section(text, "NPC 关联怪物（非地图分布）", npcMonsters[id]);
        }
        return text.ToString();
    }

    private static void Section(StringBuilder text, string title, IEnumerable<string> lines)
    {
        text.AppendLine().AppendLine(title);
        foreach (string line in lines.DefaultIfEmpty("暂无记录")) text.AppendLine(line);
    }
}
