using System.Text.Json;

namespace 魔力脚本;

internal sealed class GoodsCatalog
{
    internal sealed record Good(int Id, string Name, int Kind, int Type, string Description,
        int? ItemLevel, int? ReqLevel, string[] Classes, string[] Attributes);
    internal sealed record Drop(int Id, int MonsterId, string? MonsterName, int Type, int ItemId,
        string? ItemName, int? QuestId, string? QuestName, int Rate, int Quality, int B)
    {
        public string Monster => $"#{MonsterId} {MonsterName ?? "名称未知"}";
        public string Item => $"#{ItemId} {ItemName ?? "名称未知"}";
        public string Quest => QuestId switch
        {
            null => "—", -1 => "未指定 (-1)", _ => $"#{QuestId} {QuestName ?? "名称未知"}"
        };
        public string Summary => $"掉落 #{Id}　怪物 {Monster}\r\n任务 {Quest}\r\n" +
            $"配置原值：rate={Rate}　quality={Quality}　b={B}　type={Type}";
    }
    private sealed record Data(Good[] Items, Good[] Equipment, Drop[] Drops);
    internal sealed record Entry(Good Good, bool IsEquipment)
    {
        public string Category => IsEquipment ? "装备" : "物品";
    }

    // 掉落表的 type=29 指向物品表，装备表的编号空间独立。
    private const int ItemDropType = 29;
    private readonly ILookup<int, Drop> sources;
    private readonly Dictionary<int, Entry> items;
    private readonly Entry[] entries;
    private readonly Drop[] drops;

    private GoodsCatalog(Data data)
    {
        entries = data.Items.Select(i => new Entry(i, false))
            .Concat(data.Equipment.Select(i => new Entry(i, true))).ToArray();
        items = entries.Where(e => !e.IsEquipment).ToDictionary(e => e.Good.Id);
        drops = data.Drops;
        sources = drops.Where(d => d.Type == ItemDropType).ToLookup(d => d.ItemId);
    }

    public static GoodsCatalog Load()
    {
        using var stream = File.OpenRead(Path.Combine(AppContext.BaseDirectory, "Data", "GoodsCatalog.json"));
        var data = JsonSerializer.Deserialize<Data>(stream, new JsonSerializerOptions
        {
            PropertyNamingPolicy = JsonNamingPolicy.CamelCase, RespectRequiredConstructorParameters = true,
            RespectNullableAnnotations = true
        });
        static bool Valid(Good[] rows) => rows.All(g => g != null) && rows.DistinctBy(g => g.Id).Count() == rows.Length;
        if (data == null || !Valid(data.Items) || !Valid(data.Equipment) || data.Drops.Any(d => d == null))
            throw new JsonException();
        return new GoodsCatalog(data);
    }

    private static bool Matches(string term, int? id, string? name) => term.Length == 0 ||
        (int.TryParse(term, out int number) ? id == number : name?.Contains(term, StringComparison.OrdinalIgnoreCase) == true);

    public Entry[] Search(string term, bool? equipment, int? type) => entries.Where(e =>
        (equipment == null || e.IsEquipment == equipment) && (type == null || e.Good.Type == type) &&
        Matches(term, e.Good.Id, e.Good.Name)).ToArray();

    public Drop[] SearchDrops(string monster, string item, string quest) => drops.Where(d =>
        Matches(monster, d.MonsterId, d.MonsterName) && Matches(item, d.ItemId, d.ItemName) &&
        Matches(quest, d.QuestId, d.QuestName)).ToArray();

    private static string Details(Entry entry)
    {
        var g = entry.Good;
        var lines = new List<string> { $"{entry.Category} #{g.Id}　{g.Name}", $"kind={g.Kind}　type={g.Type}" };
        if (g.ItemLevel.HasValue) lines.Add($"物品等级：{g.ItemLevel}");
        if (g.ReqLevel.HasValue) lines.Add($"需求等级：{g.ReqLevel}");
        if (g.Classes.Length > 0) lines.Add("职业：" + string.Join("、", g.Classes));
        if (g.Attributes.Length > 0) lines.Add("属性：" + string.Join("、", g.Attributes));
        if (!string.IsNullOrWhiteSpace(g.Description)) lines.Add(g.Description.ReplaceLineEndings());
        return string.Join(Environment.NewLine, lines);
    }

    public string Describe(Entry entry)
    {
        string details = Details(entry);
        if (entry.IsEquipment) return details + "\r\n\r\n当前掉落表未关联装备。";
        var links = sources[entry.Good.Id];
        return details + "\r\n\r\n" + (!links.Any() ? "暂无掉落记录" :
            string.Join("\r\n\r\n", links.Select(d => d.Summary)));
    }

    public string Describe(Drop drop) => drop.Summary + "\r\n\r\n" +
        (drop.Type == ItemDropType && items.TryGetValue(drop.ItemId, out var item) ? Details(item) : $"物品 {drop.Item}");
}
