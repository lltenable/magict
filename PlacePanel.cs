using System.Text.Json;

namespace 魔力脚本;

internal sealed class PlacePanel : UserControl
{
    private readonly bool showMaps;
    private readonly TextBox map = Input("地图名或 ID");
    private readonly TextBox npc = Input("NPC 名或 ID");
    private readonly Button reload = new() { Text = "重载", AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
    private readonly Label status = new() { AutoSize = true, Anchor = AnchorStyles.Left, Text = "等待读取" };
    private readonly DataGridView grid = new()
    {
        Dock = DockStyle.Fill, ReadOnly = true, VirtualMode = true, RowHeadersVisible = false,
        AllowUserToAddRows = false, AllowUserToDeleteRows = false, BackgroundColor = Color.White,
        MultiSelect = false, SelectionMode = DataGridViewSelectionMode.FullRowSelect,
        AutoSizeColumnsMode = DataGridViewAutoSizeColumnsMode.Fill,
        ColumnHeadersHeightSizeMode = DataGridViewColumnHeadersHeightSizeMode.AutoSize
    };
    private readonly TextBox detail = new()
    {
        Dock = DockStyle.Fill, ReadOnly = true, Multiline = true, ScrollBars = ScrollBars.Vertical,
        BackColor = Color.White, ForeColor = Color.FromArgb(32, 54, 76)
    };
    private PlaceCatalog? catalog;
    private PlaceCatalog.Row[] rows = [];

    private static TextBox Input(string caption) => new()
    {
        PlaceholderText = caption, AccessibleName = caption, Width = 145, Anchor = AnchorStyles.Left
    };

    internal PlacePanel(bool showMaps)
    {
        this.showMaps = showMaps;
        Dock = DockStyle.Fill;
        BackColor = Color.FromArgb(240, 245, 249);
        Padding = new Padding(4);
        string caption = showMaps ? "地图" : "NPC";
        grid.AccessibleName = caption + "结果";
        detail.AccessibleName = caption + "明细";
        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 2 };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 57));
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 43));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        Controls.Add(layout);
        var bar = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, Margin = Padding.Empty };
        layout.Controls.Add(bar, 0, 0);
        layout.SetColumnSpan(bar, 2);
        layout.Controls.Add(grid, 0, 1);
        layout.Controls.Add(detail, 1, 1);
        var clear = new Button { Text = "清空", AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
        bar.Controls.AddRange(showMaps ? [map, npc, clear, reload, status] : [npc, map, clear, reload, status]);
        map.TextChanged += (_, _) => Filter();
        npc.TextChanged += (_, _) => Filter();
        clear.Click += (_, _) => { map.Clear(); npc.Clear(); };
        (string Title, int Weight)[] columns = showMaps ?
            [("编号", 17), ("地图", 45), ("NPC 数", 18), ("怪物种数", 20)] :
            [("编号", 15), ("NPC", 26), ("地图", 35), ("坐标", 24)];
        foreach (var (title, weight) in columns)
            grid.Columns.Add(new DataGridViewTextBoxColumn { HeaderText = title, FillWeight = weight, SortMode = DataGridViewColumnSortMode.NotSortable });
        grid.CellValueNeeded += (_, e) =>
        {
            if ((uint)e.RowIndex >= rows.Length) return;
            var row = rows[e.RowIndex];
            e.Value = e.ColumnIndex switch { 0 => row.Id, 1 => row.Name, 2 => row.Location, _ => row.Summary };
        };
        grid.CurrentCellChanged += (_, _) => ShowDetail();
        reload.Click += async (_, _) => await ReloadAsync();
        Load += async (_, _) => await ReloadAsync();
    }

    private void ShowDetail()
    {
        int index = grid.CurrentCellAddress.Y;
        detail.Text = (uint)index < rows.Length ? catalog?.Describe(showMaps, rows[index].Id) : "";
        detail.Select(0, 0);
        detail.ScrollToCaret();
    }

    private void Filter()
    {
        if (catalog == null) return;
        rows = catalog.Search(showMaps, map.Text.Trim(), npc.Text.Trim());
        grid.RowCount = rows.Length;
        if (rows.Length > 0) grid.CurrentCell = grid[0, 0];
        grid.Invalidate();
        ShowDetail();
        status.ForeColor = Color.Teal;
        status.Text = rows.Length == 0 ? "没有匹配项" : $"匹配 {rows.Length} 条";
        if (showMaps && map.TextLength == 0 && npc.TextLength == 0 && catalog.MissingIds.Length > 0)
            status.Text += $" · 可查缺图编号：{catalog.MissingIds}";
    }

    private async Task ReloadAsync()
    {
        if (!reload.Enabled || IsDisposed) return;
        reload.Enabled = false;
        catalog = null;
        rows = [];
        grid.RowCount = 0;
        detail.Clear();
        status.Text = "正在读取…";
        try
        {
            var result = await Task.Run(PlaceCatalog.Load);
            if (IsDisposed) return;
            catalog = result;
            Filter();
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or InvalidDataException or JsonException or ArgumentException)
        {
            if (IsDisposed) return;
            status.ForeColor = Color.Firebrick;
            status.Text = ex is FileNotFoundException or DirectoryNotFoundException ? "缺少地图与 NPC 资料" : "资料无法读取或格式不正确";
            detail.Text = "请检查 Data/PlaceCatalog.json，恢复文件后点击“重载”。";
        }
        finally
        {
            if (!IsDisposed) reload.Enabled = true;
        }
    }
}
