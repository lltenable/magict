using System.Text.Json;
using static 魔力脚本.SkillCatalog;

namespace 魔力脚本;

internal sealed class SkillPanel : UserControl
{
    private readonly bool showClasses;
    private readonly TextBox term = new() { Width = 152, Anchor = AnchorStyles.Left };
    private readonly TextBox related = new() { Width = 156, Anchor = AnchorStyles.Left, PlaceholderText = "关联名称或 ID", AccessibleName = "关联名称或 ID" };
    private readonly ComboBox selector = new() { DropDownStyle = ComboBoxStyle.DropDownList, Anchor = AnchorStyles.Left };
    private readonly Label status = new() { AutoSize = true, Anchor = AnchorStyles.Left, Text = "等待读取" };
    private readonly Button reload = new() { Text = "重载", AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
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
    private SkillCatalog? catalog;
    private Skill[] skills = [];
    private Profession[] classes = [];
    private Relation Kind => selector.SelectedItem is Relation kind ? kind : Relation.全部关联;

    internal SkillPanel(bool showClasses)
    {
        this.showClasses = showClasses;
        Dock = DockStyle.Fill;
        BackColor = Color.FromArgb(240, 245, 249);
        Padding = new Padding(4);
        string caption = showClasses ? "职业" : "技能";
        term.AccessibleName = term.PlaceholderText = caption + "名或 ID";
        grid.AccessibleName = caption + "结果";
        detail.AccessibleName = caption + "明细";
        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 2 };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 48));
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 52));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        Controls.Add(layout);
        var bar = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, Margin = Padding.Empty };
        layout.Controls.Add(bar, 0, 0);
        layout.SetColumnSpan(bar, 2);
        layout.Controls.Add(grid, 0, 1);
        layout.Controls.Add(detail, 1, 1);
        bar.Controls.AddRange([term, selector, related]);
        related.Visible = showClasses;
        selector.AccessibleName = showClasses ? "关联类别" : "适用职业";
        selector.Width = showClasses ? 108 : 175;
        if (showClasses) foreach (var kind in Enum.GetValues<Relation>()) selector.Items.Add(kind);
        else selector.Items.Add("全部职业");
        selector.SelectedIndex = 0;
        term.TextChanged += (_, _) => Filter();
        related.TextChanged += (_, _) => Filter();
        selector.SelectedIndexChanged += (_, _) => Filter();
        var clear = new Button { Text = "清空", AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
        bar.Controls.AddRange([clear, reload, status]);
        clear.Click += (_, _) => { term.Clear(); related.Clear(); selector.SelectedIndex = 0; };
        (string Title, int Weight)[] columns = showClasses
            ? [("编号", 17), ("职业", 32), ("适用技能", 21), ("装备", 15), ("物品", 15)]
            : [("编号", 22), ("技能", 42), ("等级", 15), ("需求等级", 21)];
        foreach (var (title, weight) in columns)
            grid.Columns.Add(new DataGridViewTextBoxColumn { HeaderText = title, FillWeight = weight, SortMode = DataGridViewColumnSortMode.NotSortable });
        grid.CellValueNeeded += (_, e) =>
        {
            if ((uint)e.RowIndex < classes.Length)
            {
                var c = classes[e.RowIndex];
                e.Value = e.ColumnIndex switch { 0 => c.Id, 1 => c.Name, 2 => c.SkillIds.Length, 3 => c.Equipment.Length, _ => c.Items.Length };
            }
            else if ((uint)e.RowIndex < skills.Length)
            {
                var s = skills[e.RowIndex];
                e.Value = e.ColumnIndex switch { 0 => s.Id, 1 => s.DisplayName, 2 => s.Level, _ => s.ReqLevel };
            }
        };
        grid.CurrentCellChanged += (_, _) => ShowDetail();
        reload.Click += async (_, _) => await ReloadAsync();
        Load += async (_, _) => await ReloadAsync();
    }

    private void ShowDetail()
    {
        int i = grid.CurrentCellAddress.Y;
        detail.Text = (uint)i < classes.Length ? catalog?.Describe(classes[i], Kind, related.Text.Trim()) :
            (uint)i < skills.Length ? catalog?.Describe(skills[i]) : "";
    }

    private void Filter()
    {
        if (catalog == null) return;
        if (showClasses) classes = catalog.SearchClasses(term.Text.Trim(), Kind, related.Text.Trim());
        else skills = catalog.SearchSkills(term.Text.Trim(), selector.SelectedItem as Profession);
        grid.RowCount = showClasses ? classes.Length : skills.Length;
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
        classes = [];
        skills = [];
        grid.RowCount = 0;
        detail.Clear();
        status.Text = "正在读取…";
        try
        {
            var result = await Task.Run(SkillCatalog.Load);
            if (IsDisposed) return;
            if (!showClasses)
            {
                int? previous = (selector.SelectedItem as Profession)?.Id;
                selector.Items.Clear();
                selector.Items.Add("全部职业");
                foreach (var c in result.Classes) selector.Items.Add(c);
                selector.SelectedIndex = 1 + Array.FindIndex(result.Classes, c => c.Id == previous);
            }
            catalog = result;
            Filter();
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
        {
            if (IsDisposed) return;
            status.ForeColor = Color.Firebrick;
            status.Text = ex is JsonException ? "资料格式错误" : "资料缺失或不可读";
            detail.Text = "请检查 Data/SkillCatalog.json，修复后点击“重载”。";
        }
        finally { if (!IsDisposed) reload.Enabled = true; }
    }
}
