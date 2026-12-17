using System.Text;
using System.Text.Json;

namespace 魔力脚本;

internal sealed record PlanQuest(int Id, string Name, int? Level);

internal sealed class PlanCatalog
{
    private sealed record Quest(int Id, string Name, int? Level, string? Npc, Objective[] Objectives);
    private sealed record Objective(int Id, int Kind, int Type, int? TargetId, string? Name,
        long? Count, int[] Maps, string Category);
    private sealed record Creature(int MapId, string? MapName, int MonsterId, string? Name);

    private readonly Dictionary<int, Quest> quests = new();
    private readonly Dictionary<int, string> mapNames = new();
    private readonly Dictionary<(int Map, int Monster), string> monsters = new();

    private PlanCatalog() { }

    public static PlanCatalog Load(string dataDirectory)
    {
        var options = new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.CamelCase };
        T[] Read<T>(string file)
        {
            using var stream = File.OpenRead(Path.Combine(dataDirectory, file));
            return JsonSerializer.Deserialize<T[]>(stream, options) ?? throw new InvalidDataException($"{file} 格式错误。");
        }
        var result = new PlanCatalog();
        foreach (var creature in Read<Creature>("CreatureCatalog.json"))
        {
            if (creature == null) throw new InvalidDataException("怪物资料行为空。");
            if (!string.IsNullOrWhiteSpace(creature.MapName)) result.mapNames.TryAdd(creature.MapId, creature.MapName);
            if (!string.IsNullOrWhiteSpace(creature.Name)) result.monsters.TryAdd((creature.MapId, creature.MonsterId), creature.Name);
        }
        foreach (var quest in Read<Quest>("QuestCatalog.json"))
        {
            if (quest == null || string.IsNullOrWhiteSpace(quest.Name) || quest.Objectives == null ||
                quest.Objectives.Any(o => o == null || o.Maps == null) || !result.quests.TryAdd(quest.Id, quest))
                throw new InvalidDataException("任务资料不完整或任务 ID 重复。");
        }
        return result;
    }

    public PlanQuest[] Search(string query)
    {
        string term = query?.Trim() ?? string.Empty;
        bool numeric = int.TryParse(term, out int id);
        return quests.Values.Where(q => numeric ? q.Id == id : term.Length == 0 ||
                q.Name.Contains(term, StringComparison.OrdinalIgnoreCase) ||
                q.Objectives.Any(o => o.Name?.Contains(term, StringComparison.OrdinalIgnoreCase) == true))
            .OrderBy(q => q.Id).Select(q => new PlanQuest(q.Id, q.Name, q.Level)).ToArray();
    }

    private string MapLabel(int id) => mapNames.TryGetValue(id, out var name) ? $"地图 {id} · {name}" : $"地图 {id}";

    private string Target(Objective o)
    {
        string? name = o.Name;
        if (string.IsNullOrWhiteSpace(name) && o.Category == "击杀" && o.Maps.Length == 1 && o.TargetId is int monster)
            monsters.TryGetValue((o.Maps[0], monster), out name);
        return $"{(string.IsNullOrWhiteSpace(name) ? "名称未知" : name)}（目标 ID {o.TargetId?.ToString() ?? "未知"}）";
    }

    public string Describe(int[] ids)
    {
        ArgumentNullException.ThrowIfNull(ids);
        if (ids.Length == 0) return "请选择任务。";
        var output = new StringBuilder("静态计划 · 假设共同接取且从零起算，非实际剩余。候选地图为推定，不代表实时位置。\r\n");
        var originals = new List<string>();
        var separate = new List<string>();
        var kills = new List<(int Map, int Monster, int QuestId, long Count, string Target)>();
        foreach (int id in ids.Distinct())
        {
            if (!quests.TryGetValue(id, out var q))
            {
                separate.Add($"#{id} 未知任务 ID，静态资料未收录。");
                continue;
            }
            originals.Add($"#{q.Id} {q.Name} · 等级 {q.Level?.ToString() ?? "未知"} · 交付 NPC：{(string.IsNullOrWhiteSpace(q.Npc) ? "未知" : q.Npc)}");
            if (q.Objectives.Length == 0) separate.Add($"#{id} {q.Name}：缺少条件资料。");
            foreach (var o in q.Objectives)
            {
                string category = string.IsNullOrWhiteSpace(o.Category) ? "未知类型" : o.Category;
                string target = Target(o);
                string amount = o.Count is > 0 ? o.Count.Value.ToString() : "数量未知";
                string maps = o.Maps.Length == 0 ? "地图未知" : string.Join("、", o.Maps.Select(MapLabel));
                string detail = $"条件 #{o.Id} · {category} {target} × {amount} · {maps}";
                originals.Add($"    {detail}");
                if (o is { Category: "击杀", Kind: 2, Type: 12, TargetId: > 0, Count: > 0, Maps: [> 0] })
                {
                    kills.Add((o.Maps[0], o.TargetId.Value, id, o.Count.Value, target));
                    continue;
                }
                string reason = o.Category == "收集" ? "独立收集，不推断来源" : o.Maps.Length > 1 ? "多候选地图" : "条件或地点未确定";
                separate.Add($"#{id} {detail}（{reason}）");
            }
        }

        output.AppendLine().AppendLine("候选地图 · 击杀需求");
        if (kills.Count == 0) output.AppendLine("暂无单一候选地图的明确击杀目标。");
        foreach (var map in kills.GroupBy(k => k.Map).OrderBy(g => g.Key))
        {
            output.AppendLine(MapLabel(map.Key));
            foreach (var group in map.GroupBy(k => k.Monster))
            {
                // Never collapse repeated conditions from the same quest into a shared quantity.
                var unambiguous = new List<(int QuestId, long Count)>();
                foreach (var task in group.GroupBy(k => k.QuestId))
                {
                    if (task.Count() == 1) unambiguous.Add((task.Key, task.First().Count));
                    else foreach (var k in task) separate.Add($"#{k.QuestId} {MapLabel(k.Map)} · {k.Target} × {k.Count}（同任务重复目标，不合并）");
                }
                if (unambiguous.Count == 0) continue;
                var amounts = string.Join("、", unambiguous.Select(t => $"#{t.QuestId} × {t.Count}"));
                string rule = unambiguous.Count > 1 ? "共享击杀取最大值" : "单任务";
                output.AppendLine($"    {group.First().Target}：需求 {unambiguous.Max(t => t.Count)} 只（{rule}；{amounts}）");
            }
        }
        if (separate.Count > 0)
        {
            output.AppendLine().AppendLine("单列 · 不参与合并");
            foreach (var line in separate) output.AppendLine(line);
        }
        if (originals.Count > 0)
        {
            output.AppendLine().AppendLine("原任务与条件");
            foreach (var line in originals) output.AppendLine(line);
        }
        return output.ToString().TrimEnd();
    }
}
