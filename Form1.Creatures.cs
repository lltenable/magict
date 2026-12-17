using System.Text.Json;

namespace 魔力脚本;

public partial class Form1
{
    private sealed record CreatureEntry(int MapId, string? MapName, int MonsterId, string? Name, string? Flags, int Rows);

    private void InitializeCreatures()
    {
        int Px(int n) => LogicalToDeviceUnits(n);
        var ink = Color.FromArgb(32, 54, 76);
        var teal = Color.FromArgb(15, 111, 110);
        var page = new TabPage("怪物资料")
        {
            Name = "creaturesPage", BackColor = Color.FromArgb(240, 245, 249), Padding = new Padding(Px(6))
        };
        TabControl.TabPages.Add(page);
        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, RowCount = 3, ColumnCount = 1, ForeColor = ink };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        page.Controls.Add(layout);
        var bar = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, Margin = Padding.Empty };
        layout.Controls.Add(bar, 0, 0);
        Label Caption(string text) => new() { AutoSize = true, Anchor = AnchorStyles.Left, Text = text };
        var map = new TextBox { Text = "35", PlaceholderText = "全部", Width = Px(68), AccessibleName = "地图 ID", Anchor = AnchorStyles.Left };
        var monster = new TextBox { PlaceholderText = "名称或完整 ID", Width = Px(145), AccessibleName = "怪物名称或 ID", Anchor = AnchorStyles.Left };
        var clear = new Button { Text = "清空", AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
        var reload = new Button { Text = "重载", AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
        var status = Caption("等待读取本地资料");
        status.ForeColor = teal;
        bar.Controls.AddRange([Caption("地图 ID"), map, Caption("怪物"), monster, clear, reload, status]);
        layout.Controls.Add(new Label
        {
            AutoSize = true, Dock = DockStyle.Fill, Padding = new Padding(Px(5), Px(3), Px(5), Px(3)),
            BackColor = ink, ForeColor = Color.White,
            Text = "静态配置 · 行数不代表出现概率或实时场次。标记按原文显示，推定信息未核实，— 表示未知。"
        }, 0, 1);
        var grid = new DataGridView
        {
            Dock = DockStyle.Fill, ReadOnly = true, VirtualMode = true, AccessibleName = "地图怪物配置",
            AllowUserToAddRows = false, AllowUserToDeleteRows = false, AllowUserToResizeRows = false,
            RowHeadersVisible = false, SelectionMode = DataGridViewSelectionMode.FullRowSelect,
            AutoSizeColumnsMode = DataGridViewAutoSizeColumnsMode.Fill, BackgroundColor = Color.White,
            BorderStyle = BorderStyle.None, CellBorderStyle = DataGridViewCellBorderStyle.SingleHorizontal,
            ColumnHeadersHeightSizeMode = DataGridViewColumnHeadersHeightSizeMode.AutoSize,
            GridColor = page.BackColor, AlternatingRowsDefaultCellStyle = { BackColor = Color.FromArgb(247, 250, 252) },
            DefaultCellStyle = { SelectionBackColor = teal, SelectionForeColor = Color.White }
        };
        grid.RowTemplate.Height = Font.Height + Px(8);
        foreach (var (caption, weight) in new[] { ("地图 ID", 12), ("地图名", 21), ("怪物名", 22), ("怪物 ID", 14), ("标记", 18), ("配置行数", 13) })
            grid.Columns.Add(new DataGridViewTextBoxColumn { HeaderText = caption, FillWeight = weight, SortMode = DataGridViewColumnSortMode.NotSortable });
        layout.Controls.Add(grid, 0, 2);

        CreatureEntry[]? catalog = null;
        CreatureEntry[] matches = [];
        static string Display(string? value) => string.IsNullOrWhiteSpace(value) ? "—" : value;
        grid.CellValueNeeded += (_, e) =>
        {
            if ((uint)e.RowIndex >= matches.Length) return;
            var row = matches[e.RowIndex];
            e.Value = e.ColumnIndex switch
            {
                0 => row.MapId, 1 => Display(row.MapName), 2 => Display(row.Name),
                3 => row.MonsterId, 4 => Display(row.Flags), 5 => row.Rows, _ => null
            };
        };
        void Filter()
        {
            if (catalog is null) return;
            string mapText = map.Text.Trim(), term = monster.Text.Trim();
            bool validMap = int.TryParse(mapText, out int mapId) && mapId >= 0 || mapText.Length == 0;
            bool byId = int.TryParse(term, out int monsterId);
            matches = !validMap ? [] : catalog.Where(row =>
                (mapText.Length == 0 || row.MapId == mapId) && (term.Length == 0 ||
                    (byId ? row.MonsterId == monsterId : row.Name?.Contains(term, StringComparison.OrdinalIgnoreCase) == true))).ToArray();
            grid.RowCount = matches.Length;
            if (matches.Length > 0 && grid.Visible && grid.DisplayedRowCount(true) > 0)
                grid.FirstDisplayedScrollingRowIndex = 0;
            grid.Invalidate();
            status.ForeColor = validMap ? teal : Color.Firebrick;
            status.Text = !validMap ? "地图 ID 请填非负整数或留空" : catalog.Length == 0 ? "资料为空，请更新后重载"
                : matches.Length == 0 ? "没有匹配项，可清空筛选" : $"匹配 {matches.Length} / {catalog.Length} 条";
        }
        async Task LoadCatalogAsync()
        {
            if (!reload.Enabled || ClosingOrDisposed) return;
            reload.Enabled = false;
            catalog = null;
            matches = [];
            grid.RowCount = 0;
            status.Text = "正在读取本地资料…";
            try
            {
                string file = Path.Combine(AppContext.BaseDirectory, "Data", "CreatureCatalog.json");
                var data = await Task.Run(() =>
                {
                    using var stream = File.OpenRead(file);
                    var options = new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.CamelCase, RespectRequiredConstructorParameters = true };
                    var rows = JsonSerializer.Deserialize<CreatureEntry[]>(stream, options);
                    if (rows is null || rows.Any(r => r is null || r.MapId < 0 || r.MonsterId < 0 || r.Rows < 0))
                        throw new JsonException();
                    return rows;
                });
                if (ClosingOrDisposed || page.IsDisposed) return;
                catalog = data;
                Filter();
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
            {
                if (ClosingOrDisposed || page.IsDisposed) return;
                status.ForeColor = Color.Firebrick;
                status.Text = ex is JsonException ? "资料格式有误，请替换后重载" : "资料缺失或不可读，请检查 Data 目录";
            }
            finally { if (!ClosingOrDisposed && !page.IsDisposed) reload.Enabled = true; }
        }
        map.TextChanged += (_, _) => Filter();
        monster.TextChanged += (_, _) => Filter();
        clear.Click += (_, _) => { map.Clear(); monster.Clear(); };
        reload.Click += async (_, _) => await LoadCatalogAsync();
        TabControl.SelectedIndexChanged += async (_, _) =>
        {
            if (TabControl.SelectedTab == page && catalog is null) await LoadCatalogAsync();
        };
    }
}
