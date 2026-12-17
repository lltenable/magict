using System.Text.Json;

namespace 魔力脚本;

public partial class Form1
{
    private void ShowMapRelations(int initialMapId)
    {
        int Px(int value) => LogicalToDeviceUnits(value);
        var area = Screen.FromControl(this).WorkingArea;
        using var dialog = new Form
        {
            Name = "mapRelations", Text = "地图关联资料 · 只读", Font = Font,
            StartPosition = FormStartPosition.CenterParent, ShowInTaskbar = false,
            AutoScaleMode = AutoScaleMode.None,
            MinimumSize = new Size(Math.Min(Px(420), area.Width), Math.Min(Px(310), area.Height)),
            Size = new Size(Math.Min(Px(720), area.Width), Math.Min(Px(560), area.Height)),
            Padding = new Padding(Px(8)), BackColor = Color.FromArgb(240, 245, 249)
        };
        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 3 };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        dialog.Controls.Add(layout);
        var bar = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true };
        var picker = new ComboBox
        {
            Name = "relationMapId", AccessibleName = "资料地图 ID", DropDownStyle = ComboBoxStyle.DropDownList,
            Width = Px(94), Anchor = AnchorStyles.Left, Enabled = false
        };
        var close = new Button { Text = "关闭", AutoSize = true, DialogResult = DialogResult.Cancel };
        dialog.CancelButton = close;
        bar.Controls.AddRange([new Label { Text = "地图 ID", AutoSize = true, Anchor = AnchorStyles.Left }, picker,
            new Label { Text = "独立查阅，不切换预览", AutoSize = true, Anchor = AnchorStyles.Left }, close]);
        layout.Controls.Add(bar, 0, 0);
        layout.Controls.Add(new Label
        {
            AutoSize = true, Dock = DockStyle.Fill, ForeColor = Color.FromArgb(15, 111, 110),
            Text = "静态资料，不代表实时进度。任务地点按怪物分布推定，需求量为任务总量。"
        }, 0, 1);
        var detail = new TextBox
        {
            Name = "relationDetails", AccessibleName = "关联怪物与任务目标", Dock = DockStyle.Fill,
            Multiline = true, ReadOnly = true, WordWrap = true, ScrollBars = ScrollBars.Vertical,
            BackColor = Color.White, Text = $"正在读取地图 {initialMapId} 的关联资料…"
        };
        layout.Controls.Add(detail, 0, 2);

        dialog.Shown += async (_, _) =>
        {
            var creatures = await ReadRelationsAsync<CreatureEntry>("CreatureCatalog.json", c => c.Name != null);
            if (dialog.IsDisposed || !dialog.Visible) return;
            var quests = await ReadRelationsAsync<CatalogQuest>("QuestCatalog.json", q => q.Name != null &&
                q.Objectives != null && q.Objectives.All(o => o?.Maps != null));
            if (dialog.IsDisposed || !dialog.Visible) return;

            var ids = new SortedSet<int> { initialMapId, 9, 16, 31, 35 };
            if (creatures != null) ids.UnionWith(creatures.Select(c => c.MapId));
            if (quests != null) ids.UnionWith(quests.SelectMany(q => q.Objectives).SelectMany(o => o.Maps));
            foreach (int id in ids) picker.Items.Add(id);
            picker.SelectedIndexChanged += (_, _) =>
            {
                if (picker.SelectedItem is not int map) return;
                detail.Text = DescribeRelations(map, creatures, quests);
                detail.Select(0, 0);
                detail.ScrollToCaret();
            };
            picker.SelectedItem = initialMapId;
            picker.Enabled = true;
        };
        dialog.ShowDialog(this);
    }

    private static async Task<T[]?> ReadRelationsAsync<T>(string file, Func<T, bool> valid) where T : class
    {
        try
        {
            using var stream = File.OpenRead(Path.Combine(AppContext.BaseDirectory, "Data", file));
            var options = new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.CamelCase, RespectRequiredConstructorParameters = true };
            var rows = await JsonSerializer.DeserializeAsync<T[]>(stream, options);
            return rows != null && rows.All(row => row != null && valid(row)) ? rows : null;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
        {
            return null;
        }
    }

    private static string DescribeRelations(int map, CreatureEntry[]? creatures, CatalogQuest[]? quests)
    {
        var monsters = (creatures ?? []).Where(c => c.MapId == map).OrderBy(c => c.MonsterId).ToArray();
        var mapName = monsters.Select(c => c.MapName).FirstOrDefault(n => !string.IsNullOrWhiteSpace(n));
        var lines = new List<string> { $"地图 {map} · {mapName ?? "地图名未知"}", "" };
        if (creatures == null) lines.Add("怪物资料不可读，请检查 Data/CreatureCatalog.json。");
        else if (monsters.Length == 0) lines.Add("暂无该地图的怪物资料，不代表没有怪物。");
        else
        {
            lines.Add($"怪物模板（{monsters.Length} 种）");
            foreach (var c in monsters) lines.Add($"#{c.MonsterId}　{c.Name}　{c.Flags}");
        }

        lines.Add("");
        if (quests == null) lines.Add("任务资料不可读，请检查 Data/QuestCatalog.json。");
        else
        {
            var targets = (from q in quests from o in q.Objectives
                           where o.Maps.Contains(map) orderby q.Id, o.Id
                           select $"#{q.Id}　{q.Name}　·　{o.Category} {o.Name ?? "未知目标"}（ID {o.TargetId?.ToString() ?? "—"}）　需求 {o.Count?.ToString() ?? "未知"}").ToArray();
            lines.Add(targets.Length == 0 ? "暂无该地图的关联任务目标资料。" : $"关联任务目标（推定 · {targets.Length} 条）");
            lines.AddRange(targets);
        }
        return string.Join(Environment.NewLine, lines);
    }
}
