namespace 魔力脚本;

internal sealed class StoragePage : TabPage
{
    private readonly Func<ManagerConfig> _capture;
    private readonly Action<ManagerConfig> _restore;
    private readonly Func<bool> _canRestore;
    private readonly string _databasePath;
    private readonly Label _status = Caption("等待加载配置…");
    private readonly TextBox _result = ReadOnlyLine("");

    public StoragePage(Func<ManagerConfig> capture, Action<ManagerConfig> restore,
        Func<bool> canRestore, string databasePath)
    {
        (_capture, _restore, _canRestore, _databasePath) = (capture, restore, canRestore, databasePath);
        Text = "数据管理";
        UseVisualStyleBackColor = true;
        var grid = new TableLayoutPanel
        {
            Dock = DockStyle.Fill, AutoScroll = true, Padding = new Padding(10), ColumnCount = 2, RowCount = 5
        };
        grid.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        grid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        for (int i = 0; i < grid.RowCount; i++) grid.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        grid.Controls.Add(Caption("数据库位置"), 0, 0);
        grid.Controls.Add(ReadOnlyLine(databasePath), 1, 0);
        grid.Controls.Add(Caption("保存状态"), 0, 1);
        _status.AutoSize = false;
        _status.AutoEllipsis = true;
        _status.Dock = DockStyle.Fill;
        _status.TextAlign = ContentAlignment.MiddleLeft;
        grid.Controls.Add(_status, 1, 1);
        var buttons = new FlowLayoutPanel { AutoSize = true, Dock = DockStyle.Top, Margin = Padding.Empty };
        var save = new Button { AutoSize = true, Text = "导出备份…" };
        var load = new Button { AutoSize = true, Text = "恢复备份…" };
        save.Click += (_, _) => Run(Export);
        load.Click += (_, _) => Run(Import);
        buttons.Controls.AddRange([save, load]);
        grid.Controls.Add(buttons, 1, 2);
        grid.Controls.Add(Caption("备份范围"), 0, 3);
        grid.Controls.Add(Caption("账号、角色队列和并发数。明文含邮箱，请妥善保管；不含密码或 Windows 窗口绑定。"), 1, 3);
        var resultLabel = Caption("操作结果");
        resultLabel.Anchor = AnchorStyles.Top | AnchorStyles.Left;
        grid.Controls.Add(resultLabel, 0, 4);
        grid.Controls.Add(_result, 1, 4);
        Controls.Add(grid);
    }

    private static Label Caption(string text) => new()
    {
        Text = text, AutoSize = true, UseMnemonic = false, Anchor = AnchorStyles.Left, Margin = new Padding(4, 6, 4, 6)
    };

    private static TextBox ReadOnlyLine(string text) => new()
    {
        Text = text, ReadOnly = true, Dock = DockStyle.Top, Margin = new Padding(4, 5, 4, 5)
    };

    public void SetStatus(string message, bool error)
    {
        _status.Text = message;
        _status.ForeColor = error ? Color.Firebrick : SystemColors.ControlText;
    }

    private void Run(Action operation)
    {
        try { operation(); }
        catch (Exception ex)
        {
            _result.Text = $"操作失败：{ex.Message}";
            MessageBox.Show(this, _result.Text, Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private void Export()
    {
        using var dialog = new SaveFileDialog
        {
            Title = "导出明文配置（含邮箱）", Filter = "JSON 备份 (*.json)|*.json", DefaultExt = "json",
            FileName = $"manager-{DateTime.Now:yyyyMMdd-HHmmss}.json", OverwritePrompt = true, RestoreDirectory = true
        };
        if (dialog.ShowDialog(this) != DialogResult.OK) return;
        if (!string.Equals(Path.GetExtension(dialog.FileName), ".json", StringComparison.OrdinalIgnoreCase) ||
            string.Equals(Path.GetFullPath(dialog.FileName), Path.GetFullPath(_databasePath), StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("请选择独立的 .json 备份文件。");
        ConfigBackup.Save(dialog.FileName, _capture());
        _result.Text = $"备份已导出：{dialog.FileName}";
    }

    private void Import()
    {
        if (!_canRestore()) throw new InvalidOperationException("请等待配置就绪并停止运行后再恢复。");
        using var dialog = new OpenFileDialog
        {
            Title = "选择配置备份", Filter = "JSON 备份 (*.json)|*.json", RestoreDirectory = true
        };
        if (dialog.ShowDialog(this) != DialogResult.OK) return;
        var incoming = ConfigBackup.Load(dialog.FileName);
        var preview = $"来源：{dialog.FileName}\n账号 {incoming.Accounts.Length} 个，队列 {incoming.Queue.Length} 项，并发 {incoming.Concurrency}。\n\n" +
            "将覆盖当前账号、角色队列和并发设置，不会合并。\n覆盖前将在数据库旁的 Backups 目录自动备份当前配置（明文含邮箱）。\n\n确认覆盖并恢复吗？";
        if (MessageBox.Show(this, preview, "确认覆盖当前配置", MessageBoxButtons.YesNo,
            MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
        var path = ConfigBackup.Restore(_databasePath, incoming, _capture, _restore, _canRestore);
        _result.Text = $"恢复成功。覆盖前的自动备份：{path}";
    }
}
