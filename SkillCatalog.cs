using System.Text.Json;

namespace 魔力脚本;

internal sealed class SkillCatalog
{
    internal sealed record Skill(int Id, string Name, int Level, int ReqLevel, int Kind, string? KindName,
        int Type, string? TypeName, int[] ClassIds, string Description, string Info, string UseMp,
        string UseHp, string UseSp, int UseItemType, int UseItemId, int UseItemNum, int TargetType,
        int TargetNum, int BuffId, string? BuffName, int BuffRate, string BuffRound, string ReqClass = "")
    {
        [System.Text.Json.Serialization.JsonIgnore]
        internal string DisplayName => string.IsNullOrWhiteSpace(Name) ? "名称未知" : Name;
    }
    internal sealed record Good(int Id, string Name);
    internal sealed record Profession(int Id, string Name, string Description, string SchoolDescription,
        int[] StartSkillIds, int[] SkillIds, Good[] Items, Good[] Equipment)
    {
        public override string ToString() => $"{Name} (#{Id})";
    }
    private sealed record Data(Skill[] Skills, Profession[] Classes);
    internal enum Relation { 全部关联, 初始技能, 适用技能, 装备, 物品 }
    private sealed record Link(Relation Kind, int Id, string Name, string Level = "");
    private readonly Dictionary<int, Link[]> links;
    private readonly Dictionary<int, Profession> classes;
    private readonly ILookup<int, Profession> initial;
    private readonly Skill[] skills;
    internal Profession[] Classes { get; }

    private SkillCatalog(Data data)
    {
        skills = data.Skills;
        Classes = data.Classes;
        classes = Classes.ToDictionary(c => c.Id);
        initial = Classes.SelectMany(c => c.StartSkillIds.Distinct().Select(id => (id, c))).ToLookup(x => x.id, x => x.c);
        var byId = skills.ToDictionary(s => s.Id);
        Link SkillLink(Relation kind, int id) => byId.TryGetValue(id, out var s)
            ? new(kind, id, s.DisplayName, $"　等级 {s.Level}") : new(kind, id, "名称未知");
        // 同号装备、物品和技能分属不同表；初始技能不反推适用职业。
        links = Classes.ToDictionary(c => c.Id, c => c.StartSkillIds.Select(id => SkillLink(Relation.初始技能, id))
            .Concat(c.SkillIds.Select(id => SkillLink(Relation.适用技能, id)))
            .Concat(c.Equipment.Select(g => new Link(Relation.装备, g.Id, g.Name)))
            .Concat(c.Items.Select(g => new Link(Relation.物品, g.Id, g.Name))).ToArray());
    }

    internal static SkillCatalog Load()
    {
        using var stream = File.OpenRead(Path.Combine(AppContext.BaseDirectory, "Data", "SkillCatalog.json"));
        var data = JsonSerializer.Deserialize<Data>(stream, new JsonSerializerOptions
        {
            PropertyNamingPolicy = JsonNamingPolicy.CamelCase, RespectRequiredConstructorParameters = true,
            RespectNullableAnnotations = true
        });
        if (data == null || data.Skills.Any(s => s == null) || data.Classes.Any(c => c == null ||
            c.Equipment.Any(g => g == null) || c.Items.Any(g => g == null)) ||
            data.Skills.DistinctBy(s => s.Id).Count() != data.Skills.Length ||
            data.Classes.DistinctBy(c => c.Id).Count() != data.Classes.Length) throw new JsonException();
        return new SkillCatalog(data);
    }

    private static bool Matches(string term, int id, string name) => term.Length == 0 ||
        (int.TryParse(term, out int number) ? number == id : name.Contains(term, StringComparison.OrdinalIgnoreCase));

    internal Skill[] SearchSkills(string term, Profession? profession) => skills.Where(s =>
        Matches(term, s.Id, s.Name) && (profession == null || s.ClassIds.Contains(profession.Id))).ToArray();

    private IEnumerable<Link> Related(Profession c, Relation kind, string term) => links[c.Id].Where(l =>
        (kind == Relation.全部关联 || kind == l.Kind) && Matches(term, l.Id, l.Name));

    internal Profession[] SearchClasses(string term, Relation kind, string related) => Classes.Where(c =>
        Matches(term, c.Id, c.Name) && ((kind == Relation.全部关联 && related.Length == 0) || Related(c, kind, related).Any())).ToArray();

    internal string Describe(Profession c, Relation kind, string related)
    {
        var lines = new List<string> { $"职业　{c}", c.Description, c.SchoolDescription };
        foreach (var group in Related(c, kind, related).GroupBy(l => l.Kind))
        {
            lines.Add($"\r\n【{group.Key} · {group.Count()}】");
            lines.AddRange(group.Select(l => $"#{l.Id}　{l.Name}{l.Level}"));
        }
        if (lines.Count == 3) lines.Add("暂无明确关联记录");
        return string.Join("\r\n", lines.Where(l => !string.IsNullOrWhiteSpace(l))).ReplaceLineEndings();
    }

    internal string Describe(Skill s)
    {
        static string Code(int id, string? name) => string.IsNullOrWhiteSpace(name) ? $"#{id}" : $"{name} (#{id})";
        var jobs = s.ClassIds.Select(id => classes.TryGetValue(id, out var c) ? c.ToString() : $"未知职业 (#{id})");
        var lines = new List<string>
        {
            $"技能 #{s.Id}　{s.DisplayName}　等级 {s.Level}　需求等级 {s.ReqLevel}",
            $"类别：{Code(s.Kind, s.KindName)}　类型：{Code(s.Type, s.TypeName)}",
            "适用职业：" + string.Join("、", jobs.DefaultIfEmpty(s.ReqClass.Length == 0 ? "未标明" : "未确认")) +
                (s.ReqClass.Length == 0 ? "" : $"　原码：{s.ReqClass}"),
            "初始职业：" + string.Join("、", initial[s.Id].Select(c => c.ToString()).DefaultIfEmpty("未标明")),
            $"\r\n消耗：MP {s.UseMp}　HP {s.UseHp}　SP {s.UseSp}",
            $"物品消耗（原值）：类型 {s.UseItemType}　#{s.UseItemId} × {s.UseItemNum}",
            $"目标（原值）：类型 {s.TargetType}　数量 {s.TargetNum}",
            $"状态：{Code(s.BuffId, s.BuffName)}　buffRate={s.BuffRate}　回合：{(s.BuffRound.Length == 0 ? "未标明" : s.BuffRound)}",
            "\r\n效果：" + (string.IsNullOrWhiteSpace(s.Description + s.Info) ? "未标明" : s.Description)
        };
        if (s.Info != s.Description) lines.Add(s.Info);
        return string.Join("\r\n", lines).ReplaceLineEndings();
    }
}
