using System.Text.Json;

namespace 魔力脚本;

public partial class Form1
{
    private sealed record CatalogQuest(int Id, string Name, int? Level, string? Npc, CatalogObjective[] Objectives);
    private sealed record CatalogObjective(int Id, int Kind, int Type, int? TargetId, string? Name,
        int? Count, int[] Maps, string Category);
    private sealed record CatalogTable(int Id, string Name, int Declared, int Actual, bool Complete,
        string[] Fields, string Purpose);

    private void InitializeCatalog()
    {
        int Px(int n) => LogicalToDeviceUnits(n);
        var page = new TabPage("资料查询") { Name = "catalogPage" };
        var tabs = new TabControl { Dock = DockStyle.Fill, Name = "catalogTabs", Multiline = true };
        page.Controls.Add(tabs);
        TabControl.TabPages.Add(page);

        static bool Matches(string text, int? id, string? name) => text.Length == 0 ||
            (int.TryParse(text, out int number) ? id == number : name?.Contains(text, StringComparison.OrdinalIgnoreCase) == true);
        static string Value(object? value) => string.IsNullOrWhiteSpace(value?.ToString()) ? "—" : value.ToString()!;
        static string QuestDetails(CatalogQuest q)
        {
            var lines = new List<string> { $"#{q.Id}  {q.Name}　等级 {Value(q.Level)}　交付 NPC：{Value(q.Npc)}" };
            if (q.Objectives.Length == 0) lines.Add("暂无条件资料");
            foreach (var o in q.Objectives)
            {
                string maps = o.Maps.Length == 0 ? "—" : string.Join("、", o.Maps);
                lines.Add($"条件 #{o.Id}　kind={o.Kind} / type={o.Type}　{Value(o.Category)}");
                lines.Add($"目标 {Value(o.Name)}（ID {Value(o.TargetId)}）　数量 {Value(o.Count)}　候选地图 {maps}");
            }
            return string.Join(Environment.NewLine, lines);
        }

        AddPage<CatalogQuest>("任务查询", "QuestCatalog.json",
            [("任务", "任务名或 ID", 124), ("目标", "目标名或 ID", 124), ("地图", "候选 ID", 72)],
            [("任务 ID", 22), ("任务名", 56), ("条件数", 22)],
            q => q.Name != null && q.Objectives != null && q.Objectives.All(o => o?.Maps != null && o.Category != null),
            (q, terms) => Matches(terms[0], q.Id, q.Name) &&
                ((terms[1].Length == 0 && terms[2].Length == 0) || q.Objectives.Any(o =>
                    Matches(terms[1], o.TargetId, o.Name) &&
                    (terms[2].Length == 0 || int.TryParse(terms[2], out int map) && o.Maps.Contains(map)))),
            (q, c) => c switch { 0 => q.Id, 1 => q.Name, _ => q.Objectives.Length }, QuestDetails);

        tabs.TabPages.Add(new TabPage("物品装备") { Name = "goodsPage", Controls = { new GoodsPanel(false) } });
        tabs.TabPages.Add(new TabPage("掉落查询") { Name = "dropsPage", Controls = { new GoodsPanel(true) } });
        tabs.TabPages.Add(new TabPage("等级查询") { Name = "levelPage", Controls = { new LevelPanel { Dock = DockStyle.Fill } } });

        AddPage<CatalogTable>("表索引", "TableIndex.json",
            [("搜索", "表名、用途、字段或表 ID", 218)],
            [("表名", 34), ("用途", 32), ("实际 / 声明", 22), ("截断", 12)],
            t => t.Name != null && t.Purpose != null && t.Fields != null && t.Fields.All(f => f != null)
                && t.Actual >= 0 && t.Declared >= 0,
            (t, terms) => int.TryParse(terms[0], out int id) ? t.Id == id :
                t.Name.Contains(terms[0], StringComparison.OrdinalIgnoreCase) || t.Purpose.Contains(terms[0], StringComparison.OrdinalIgnoreCase)
                || t.Fields.Any(f => f.Contains(terms[0], StringComparison.OrdinalIgnoreCase)),
            (t, c) => c switch { 0 => t.Name, 1 => t.Purpose, 2 => $"{t.Actual} / {t.Declared}", _ => t.Complete ? "否" : "是" },
            t => $"#{t.Id}  {t.Name}　{t.Purpose}\r\n实际 / 声明：{t.Actual} / {t.Declared}　{(t.Complete ? "完整" : "截断")}\r\n字段：{string.Join("、", t.Fields)}");

        tabs.TabPages.Add(new TabPage("技能查询") { Name = "skillsPage", Controls = { new SkillPanel(false) { Dock = DockStyle.Fill } } });
        tabs.TabPages.Add(new TabPage("职业查询") { Name = "classesPage", Controls = { new SkillPanel(true) { Dock = DockStyle.Fill } } });
        tabs.TabPages.Add(new TabPage("NPC 查询") { Name = "npcsPage", Controls = { new PlacePanel(false) { Dock = DockStyle.Fill } } });
        tabs.TabPages.Add(new TabPage("地图查询") { Name = "mapsPage", Controls = { new PlacePanel(true) { Dock = DockStyle.Fill } } });

        void AddPage<T>(string caption, string file, (string Label, string Hint, int Width)[] filters,
            (string Title, int Weight)[] columns, Func<T, bool> valid, Func<T, string[], bool> matches,
            Func<T, int, object> cell, Func<T, string> describe) where T : class
        {
            var tab = new TabPage(caption) { Padding = new Padding(Px(4)), BackColor = Color.FromArgb(240, 245, 249) };
            tabs.TabPages.Add(tab);
            var layout = new TableLayoutPanel { Dock = DockStyle.Fill, RowCount = 2, ColumnCount = 2 };
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, filters.Length == 1 ? 59 : 40));
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100 - layout.ColumnStyles[0].Width));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            tab.Controls.Add(layout);
            var bar = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, Margin = Padding.Empty };
            layout.Controls.Add(bar, 0, 0);
            layout.SetColumnSpan(bar, 2);
            var inputs = new List<TextBox>();
            foreach (var (label, hint, width) in filters)
            {
                var input = new TextBox { AccessibleName = hint, PlaceholderText = hint, Width = Px(width), Anchor = AnchorStyles.Left };
                inputs.Add(input);
                bar.Controls.Add(new Label { Text = label, AutoSize = true, Anchor = AnchorStyles.Left });
                bar.Controls.Add(input);
            }
            var clear = new Button { Text = "清空", AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
            var reload = new Button { Text = "重载", AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
            var status = new Label { AutoSize = true, Anchor = AnchorStyles.Left, Text = "等待读取" };
            bar.Controls.AddRange([clear, reload, status]);
            var grid = new DataGridView
            {
                Dock = DockStyle.Fill, AccessibleName = caption + "结果", ReadOnly = true, VirtualMode = true,
                AllowUserToAddRows = false, AllowUserToDeleteRows = false, RowHeadersVisible = false,
                MultiSelect = false, SelectionMode = DataGridViewSelectionMode.FullRowSelect,
                AutoSizeColumnsMode = DataGridViewAutoSizeColumnsMode.Fill, BackgroundColor = Color.White,
                ColumnHeadersHeightSizeMode = DataGridViewColumnHeadersHeightSizeMode.AutoSize
            };
            grid.RowTemplate.Height = Font.Height + Px(7);
            foreach (var (title, weight) in columns)
                grid.Columns.Add(new DataGridViewTextBoxColumn { HeaderText = title, FillWeight = weight, SortMode = DataGridViewColumnSortMode.NotSortable });
            var detail = new TextBox
            {
                AccessibleName = caption + "明细", Dock = DockStyle.Fill, Multiline = true, ReadOnly = true,
                ScrollBars = ScrollBars.Vertical, BackColor = Color.White, ForeColor = Color.FromArgb(32, 54, 76)
            };
            layout.Controls.Add(grid, 0, 1);
            layout.Controls.Add(detail, 1, 1);

            T[]? data = null;
            T[] shown = [];
            void ShowDetail()
            {
                int i = grid.CurrentCellAddress.Y;
                detail.Text = (uint)i < shown.Length ? describe(shown[i]) : "";
            }
            void Filter()
            {
                if (data == null) return;
                string[] terms = inputs.Select(input => input.Text.Trim()).ToArray();
                bool badMap = terms.Length == 3 && terms[2].Length > 0 && (!int.TryParse(terms[2], out int id) || id < 0);
                shown = badMap ? [] : data.Where(row => matches(row, terms)).ToArray();
                grid.RowCount = shown.Length;
                if (shown.Length > 0) grid.CurrentCell = grid[0, 0];
                grid.Invalidate();
                ShowDetail();
                status.ForeColor = badMap ? Color.Firebrick : Color.Teal;
                status.Text = badMap ? "地图 ID 需为非负整数" : data.Length == 0 ? "资料为空" :
                    shown.Length == 0 ? "没有匹配项" : $"匹配 {shown.Length} / {data.Length} 条";
            }
            async Task LoadAsync()
            {
                if (!reload.Enabled || ClosingOrDisposed) return;
                reload.Enabled = false;
                data = null;
                shown = [];
                grid.RowCount = 0;
                detail.Clear();
                status.Text = "正在读取…";
                try
                {
                    var rows = await Task.Run(() =>
                    {
                        using var stream = File.OpenRead(Path.Combine(AppContext.BaseDirectory, "Data", file));
                        var options = new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.CamelCase, RespectRequiredConstructorParameters = true };
                        var result = JsonSerializer.Deserialize<T[]>(stream, options);
                        if (result == null || result.Any(row => row == null || !valid(row))) throw new JsonException();
                        return result;
                    });
                    if (ClosingOrDisposed || tab.IsDisposed) return;
                    data = rows;
                    Filter();
                }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
                {
                    if (ClosingOrDisposed || tab.IsDisposed) return;
                    status.ForeColor = Color.Firebrick;
                    status.Text = ex is JsonException ? "资料格式错误" : "资料缺失或不可读";
                    detail.Text = $"请检查 Data/{file}，修复后点击“重载”。";
                }
                finally { if (!ClosingOrDisposed && !tab.IsDisposed) reload.Enabled = true; }
            }
            grid.CellValueNeeded += (_, e) => { if ((uint)e.RowIndex < shown.Length) e.Value = cell(shown[e.RowIndex], e.ColumnIndex); };
            grid.CurrentCellChanged += (_, _) => ShowDetail();
            foreach (var input in inputs) input.TextChanged += (_, _) => Filter();
            clear.Click += (_, _) => inputs.ForEach(input => input.Clear());
            reload.Click += async (_, _) => await LoadAsync();
            tab.VisibleChanged += async (_, _) => { if (tab.Visible && data == null) await LoadAsync(); };
        }
    }
}
