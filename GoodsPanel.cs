using System.Text.Json;

namespace 魔力脚本;

internal sealed class GoodsPanel : UserControl
{
    private readonly bool showDrops;
    private readonly ComboBox category = Selector("类别");
    private readonly ComboBox type = Selector("类型码");
    private readonly TextBox[] terms;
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
    private GoodsCatalog? catalog;
    private GoodsCatalog.Entry[] goods = [];
    private GoodsCatalog.Drop[] drops = [];

    private static ComboBox Selector(string name) => new()
    {
        AccessibleName = name, DropDownStyle = ComboBoxStyle.DropDownList, Anchor = AnchorStyles.Left, Width = 96
    };

    internal GoodsPanel(bool showDrops)
    {
        this.showDrops = showDrops;
        Dock = DockStyle.Fill;
        BackColor = Color.FromArgb(240, 245, 249);
        Padding = new Padding(4);
        string caption = showDrops ? "掉落" : "物品装备";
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
        string[] labels = showDrops ? ["怪物", "物品", "任务"] : ["物品或装备"];
        terms = labels.Select(label => new TextBox
        {
            PlaceholderText = label + "名或 ID", AccessibleName = label + "名或 ID",
            Anchor = AnchorStyles.Left, Width = showDrops ? 132 : 182
        }).ToArray();
        foreach (var input in terms)
        {
            bar.Controls.Add(input);
            input.TextChanged += (_, _) => Filter();
        }
        category.Items.AddRange(["全部类别", "物品", "装备"]);
        category.SelectedIndex = 0;
        type.Items.Add("全部类型");
        type.SelectedIndex = 0;
        bar.Controls.AddRange([category, type]);
        category.Visible = type.Visible = !showDrops;
        category.SelectedIndexChanged += (_, _) => Filter();
        type.SelectedIndexChanged += (_, _) => Filter();
        var clear = new Button { Text = "清空", AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
        bar.Controls.AddRange([clear, reload, status]);
        clear.Click += (_, _) =>
        {
            foreach (var input in terms) input.Clear();
            category.SelectedIndex = type.SelectedIndex = 0;
        };
        (string Title, int Weight)[] columns = showDrops ? [("掉落 ID", 14), ("怪物", 28), ("物品", 30), ("任务", 28)] :
            [("类别", 16), ("编号", 18), ("名称", 48), ("类型码", 18)];
        foreach (var (title, weight) in columns)
            grid.Columns.Add(new DataGridViewTextBoxColumn { HeaderText = title, FillWeight = weight, SortMode = DataGridViewColumnSortMode.NotSortable });
        grid.CellValueNeeded += (_, e) =>
        {
            if ((uint)e.RowIndex < drops.Length)
            {
                var d = drops[e.RowIndex];
                e.Value = e.ColumnIndex switch { 0 => d.Id, 1 => d.Monster, 2 => d.Item, _ => d.Quest };
            }
            else if ((uint)e.RowIndex < goods.Length)
            {
                var row = goods[e.RowIndex];
                e.Value = e.ColumnIndex switch { 0 => row.Category, 1 => row.Good.Id, 2 => row.Good.Name, _ => row.Good.Type };
            }
        };
        grid.CurrentCellChanged += (_, _) => ShowDetail();
        reload.Click += async (_, _) => await ReloadAsync();
        Load += async (_, _) => await ReloadAsync();
    }

    private void ShowDetail()
    {
        int i = grid.CurrentCellAddress.Y;
        detail.Text = (uint)i < drops.Length ? catalog?.Describe(drops[i]) :
            (uint)i < goods.Length ? catalog?.Describe(goods[i]) : "";
    }

    private void Filter()
    {
        if (catalog == null) return;
        if (showDrops) drops = catalog.SearchDrops(terms[0].Text.Trim(), terms[1].Text.Trim(), terms[2].Text.Trim());
        else goods = catalog.Search(terms[0].Text.Trim(), category.SelectedIndex switch { 1 => false, 2 => true, _ => null }, type.SelectedItem as int?);
        grid.RowCount = showDrops ? drops.Length : goods.Length;
        if (grid.RowCount > 0) grid.CurrentCell = grid[0, 0];
        grid.Invalidate();
        ShowDetail();
        status.ForeColor = Color.Teal;
        status.Text = grid.RowCount == 0 ? "没有匹配项" : $"匹配 {grid.RowCount} 条";
    }

    private async Task ReloadAsync()
    {
        if (!reload.Enabled || IsDisposed) return;
        reload.Enabled = false;
        catalog = null;
        drops = [];
        goods = [];
        grid.RowCount = 0;
        detail.Clear();
        status.Text = "正在读取…";
        try
        {
            var result = await Task.Run(GoodsCatalog.Load);
            if (IsDisposed) return;
            if (!showDrops)
            {
                type.Items.Clear();
                type.Items.Add("全部类型");
                foreach (int code in result.Search("", null, null).Select(e => e.Good.Type).Distinct().Order()) type.Items.Add(code);
                type.SelectedIndex = 0;
            }
            catalog = result;
            Filter();
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
        {
            if (IsDisposed) return;
            status.ForeColor = Color.Firebrick;
            status.Text = ex is JsonException ? "资料格式错误" : "资料缺失或不可读";
            detail.Text = "请检查 Data/GoodsCatalog.json，修复后点击“重载”。";
        }
        finally { if (!IsDisposed) reload.Enabled = true; }
    }
}
