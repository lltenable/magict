namespace 魔力脚本;

public partial class Form1
{
    private RoleQueue queue = new();
    private DataGridView roleGrid = null!;
    private NumericUpDown concurrency = null!;
    private Action resetQueue = null!;

    private void InitializeControlCenter()
    {
        components ??= new System.ComponentModel.Container();
        var clock = new System.Windows.Forms.Timer(components) { Interval = 500 };
        int Px(int value) => LogicalToDeviceUnits(value);
        var accent = Color.FromArgb(15, 111, 110);
        var ink = Color.FromArgb(32, 54, 76);
        tabPage2.Text = "角色中控";
        tabPage2.UseVisualStyleBackColor = false;
        tabPage2.BackColor = Color.FromArgb(240, 245, 249);
        tabPage2.AutoScroll = true;
        tabPage2.Padding = new Padding(Px(8));

        var layout = new TableLayoutPanel
        {
            Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 4,
            MinimumSize = new Size(Px(690), Px(210)), ForeColor = ink
        };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 62));
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 38));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        tabPage2.Controls.Add(layout);

        Label Caption(string text) => new()
        {
            Text = text, AutoSize = true, Anchor = AnchorStyles.Left,
            Margin = new Padding(Px(6), Px(5), Px(6), Px(5))
        };
        Button Command(string text, Color? fill = null) => new()
        {
            Text = text, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
            FlatStyle = FlatStyle.Flat, FlatAppearance = { BorderSize = 0 },
            Padding = new Padding(Px(6), 0, Px(6), 0),
            BackColor = fill ?? Color.White, ForeColor = fill.HasValue ? Color.White : ink
        };
        FlowLayoutPanel Toolbar(int row)
        {
            var bar = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, Margin = Padding.Empty };
            layout.Controls.Add(bar, 0, row);
            layout.SetColumnSpan(bar, 2);
            return bar;
        }

        var heading = Toolbar(0);
        heading.BackColor = ink;
        heading.ForeColor = Color.White;
        heading.Controls.Add(Caption("多角色调度   /   本地演练 · 未连接真实 PC · 不会自动登录"));
        var stats = Caption("");
        stats.ForeColor = Color.FromArgb(133, 233, 213);
        heading.Controls.Add(stats);

        var role = new ComboBox
        {
            Width = Px(106), DropDownStyle = ComboBoxStyle.DropDownList,
            Anchor = AnchorStyles.Left, AccessibleName = "角色位置"
        };
        role.Items.AddRange(["账号默认", "角色 1", "角色 2", "角色 3"]);
        role.SelectedIndex = 0;
        var add = Command("加入所选", accent);
        var batch = Command("加入勾选");
        var remove = Command("移除选中");
        Toolbar(1).Controls.AddRange([Caption("角色位置"), role, add, batch, remove]);

        var limit = new NumericUpDown
        {
            Minimum = 1, Maximum = 1, Width = Px(66), Anchor = AnchorStyles.Left,
            AccessibleName = "并发账号数"
        };
        var start = Command("启动演练", accent);
        concurrency = limit;
        var pause = Command("暂停");
        var stop = Command("停止");
        stop.ForeColor = Color.Firebrick;
        Toolbar(2).Controls.AddRange([Caption("并发账号"), limit, start, pause, stop, Caption("同一账号的角色依次运行")]);

        var grid = new DataGridView
        {
            Dock = DockStyle.Fill, ReadOnly = true, AllowUserToAddRows = false,
            AllowUserToDeleteRows = false, AllowUserToResizeRows = false,
            RowHeadersVisible = false, SelectionMode = DataGridViewSelectionMode.FullRowSelect,
            AutoSizeColumnsMode = DataGridViewAutoSizeColumnsMode.Fill,
            ColumnHeadersHeightSizeMode = DataGridViewColumnHeadersHeightSizeMode.AutoSize,
            BackgroundColor = Color.White, BorderStyle = BorderStyle.None,
            CellBorderStyle = DataGridViewCellBorderStyle.SingleHorizontal,
            GridColor = tabPage2.BackColor, EnableHeadersVisualStyles = false,
            ColumnHeadersDefaultCellStyle = { BackColor = Color.FromArgb(216, 231, 239), ForeColor = ink },
            DefaultCellStyle = { SelectionBackColor = accent, SelectionForeColor = Color.White },
            AlternatingRowsDefaultCellStyle = { BackColor = Color.FromArgb(247, 250, 252) },
            AccessibleName = "角色队列"
        };
        grid.RowTemplate.Height = Math.Max(Px(28), Font.Height + Px(8));
        roleGrid = grid;
        foreach (var (name, weight) in new[] { ("账号", 42), ("区服", 23), ("角色", 14), ("状态", 21) })
            grid.Columns.Add(new DataGridViewTextBoxColumn
            {
                HeaderText = name, FillWeight = weight, SortMode = DataGridViewColumnSortMode.NotSortable
            });
        layout.Controls.Add(grid, 0, 3);
        var log = new TextBox
        {
            Dock = DockStyle.Fill, Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical,
            BorderStyle = BorderStyle.None, BackColor = Color.White, ForeColor = ink,
            AccessibleName = "演练日志"
        };
        layout.Controls.Add(log, 1, 3);

        void WriteLog(string message)
        {
            if (log.TextLength > 48000)
            {
                log.Select(0, log.Text.IndexOf('\n', 16000) + 1);
                log.SelectedText = "";
            }
            log.AppendText($"{DateTime.Now:HH:mm:ss}  {message}{Environment.NewLine}");
        }
        void UpdateActions()
        {
            bool idle = !queue.IsRunning;
            add.Enabled = idle && listView1.SelectedItems.Count > 0;
            batch.Enabled = idle && listView1.CheckedItems.Count > 0;
            remove.Enabled = idle && grid.SelectedRows.Count > 0;
            role.Enabled = idle;
            start.Enabled = limit.Enabled = idle && grid.Rows.Count > 0;
            pause.Enabled = stop.Enabled = !idle;
            pause.Text = queue.IsPaused ? "继续" : "暂停";
            clock.Enabled = !idle && !queue.IsPaused;
        }
        void RefreshQueue()
        {
            var counts = new Dictionary<string, int>();
            foreach (DataGridViewRow row in grid.Rows)
            {
                string state = queue.Status((RoleTarget)row.Tag!);
                if (!Equals(row.Cells[3].Value, state)) row.Cells[3].Value = state;
                counts[state] = counts.GetValueOrDefault(state) + 1;
            }
            stats.Text = $"共 {grid.Rows.Count} 个角色" + string.Concat(counts.Select(p => $"    {p.Key} {p.Value}"));
            UpdateActions();
        }
        void QueueChanged()
        {
            // 调整队列后清除上一轮结果，避免重新加入的角色沿用完成状态。
            queue.Log -= WriteLog;
            queue = new RoleQueue();
            queue.Log += WriteLog;
            limit.Maximum = Math.Clamp(Targets().Select(t => t.Account).Distinct(StringComparer.OrdinalIgnoreCase).Count(), 1, 10);
            RefreshQueue();
            SaveConfig();
        }
        resetQueue = QueueChanged;
        limit.ValueChanged += (_, _) => SaveConfig();
        void AddRows(IEnumerable<ListViewItem> rows)
        {
            static RoleTarget Key(RoleTarget item) => item with { Account = item.Account.ToUpperInvariant() };
            var existing = Targets().Select(Key).ToHashSet();
            int added = 0, duplicates = 0;
            foreach (var item in rows)
            {
                if (item.Tag is not SavedAccount account) continue;
                int index = role.SelectedIndex == 0 ? account.RoleIndex : role.SelectedIndex;
                var target = new RoleTarget(account.Email, account.Server, index);
                if (!existing.Add(Key(target))) { duplicates++; continue; }
                AddTarget(target);
                added++;
            }
            WriteLog($"加入 {added} 个角色，跳过 {duplicates} 个重复项。");
            if (added > 0) QueueChanged();
        }

        add.Click += (_, _) => AddRows(SelectedAccounts());
        batch.Click += (_, _) => AddRows(listView1.CheckedItems.Cast<ListViewItem>());
        remove.Click += (_, _) =>
        {
            var selected = grid.SelectedRows.Cast<DataGridViewRow>().ToArray();
            foreach (var row in selected) grid.Rows.Remove(row);
            WriteLog($"移除 {selected.Length} 个角色。");
            QueueChanged();
        };
        start.Click += (_, _) => { queue.Start(Targets().ToArray(), (int)limit.Value); RefreshQueue(); };
        pause.Click += (_, _) =>
        {
            if (queue.IsPaused) queue.Resume(); else queue.Pause();
            RefreshQueue();
        };
        stop.Click += (_, _) => { queue.Stop(); RefreshQueue(); };
        clock.Tick += (_, _) => { queue.Tick(); RefreshQueue(); };
        queue.Log += WriteLog;
        grid.SelectionChanged += (_, _) => remove.Enabled = !queue.IsRunning && grid.SelectedRows.Count > 0;
        listView1.SelectedIndexChanged += (_, _) => UpdateActions();
        listView1.ItemChecked += (_, _) => UpdateActions();
        tabPage2.Enter += (_, _) => UpdateActions();
        WriteLog("演练日志 · 在上方选择或勾选账号，再加入队列。切换角色位置可追加同一账号的其他角色。");
        RefreshQueue();
    }

    private IEnumerable<RoleTarget> Targets() => roleGrid.Rows.Cast<DataGridViewRow>().Select(row => (RoleTarget)row.Tag!);

    private void AddTarget(RoleTarget target)
    {
        int position = roleGrid.Rows.Add(target.Account, target.Server, target.RoleIndex, "未开始");
        roleGrid.Rows[position].Tag = target;
    }
}
