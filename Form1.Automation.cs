namespace 魔力脚本;

public partial class Form1
{
    private void InitializeAutomation()
    {
        int Px(int value) => LogicalToDeviceUnits(value);
        var ink = Color.FromArgb(32, 54, 76);
        var page = new TabPage("窗口自动化")
        {
            Name = "automationPage", BackColor = Color.FromArgb(240, 245, 249),
            Padding = new Padding(Px(8)), AutoScroll = true
        };
        TabControl.TabPages.Add(page);
        var layout = new TableLayoutPanel
        {
            Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 4, ForeColor = ink
        };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 60));
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 40));
        for (int i = 0; i < 3; i++) layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        page.Controls.Add(layout);

        var hint = new Label
        {
            Dock = DockStyle.Fill, AutoSize = true, BackColor = ink, ForeColor = Color.White,
            Padding = new Padding(Px(5)),
            Text = "仅识别客户端窗口，无法判断是否已登录。手动排列最多 10 个，仅向响应正常且未最小化的窗口派发。"
        };
        layout.Controls.Add(hint, 0, 0);
        layout.SetColumnSpan(hint, 2);
        var toolbar = new FlowLayoutPanel { AutoSize = true, Dock = DockStyle.Fill, Margin = Padding.Empty };
        var pause = new Button { AutoSize = true, Text = "暂停刷新" };
        var arrange = new Button
        {
            AutoSize = true, Text = "在中控所在屏排列勾选窗口", FlatStyle = FlatStyle.Flat,
            BackColor = Color.FromArgb(15, 111, 110), ForeColor = Color.White, Enabled = false
        };
        var status = new Label { Anchor = AnchorStyles.Left, AutoSize = true, Text = "等待扫描" };
        toolbar.Controls.AddRange([pause, arrange, status]);
        layout.Controls.Add(toolbar, 0, 1);
        layout.SetColumnSpan(toolbar, 2);
        var counts = new Label { AutoSize = true, Text = "窗口列表" };
        layout.Controls.Add(counts, 0, 2);
        layout.Controls.Add(new Label { AutoSize = true, Text = "变更日志" }, 1, 2);
        var list = new ListView
        {
            Dock = DockStyle.Fill, CheckBoxes = true, FullRowSelect = true, View = View.Details,
            HideSelection = false, AccessibleName = "游戏窗口", MultiSelect = false
        };
        list.Columns.Add("PID", Px(85));
        list.Columns.Add("窗口句柄", Px(135));
        list.Columns.Add("响应", Px(80));
        list.Columns.Add("显示状态", Px(92));
        layout.Controls.Add(list, 0, 3);
        var log = new ListBox
        {
            Dock = DockStyle.Fill, IntegralHeight = false, HorizontalScrollbar = true,
            AccessibleName = "窗口变更日志", ForeColor = ink
        };
        layout.Controls.Add(log, 1, 3);

        components ??= new System.ComponentModel.Container();
        var timer = new System.Windows.Forms.Timer(components) { Interval = 2500 };
        bool busy = false, paused = false, valid = false;
        int generation = 0;
        string? scannedPath = null, lastError = null;
        var rows = new Dictionary<(int, nint), ListViewItem>();
        void Note(string message)
        {
            log.Items.Insert(0, $"{DateTime.Now:HH:mm:ss}  {message.ReplaceLineEndings(" ")}");
            if (log.Items.Count > 200) log.Items.RemoveAt(200);
        }
        void UpdateButtons()
        {
            int selected = list.CheckedItems.Count;
            int unresponsive = rows.Values.Count(r => r.Tag is GameWindow { Responding: false });
            int minimized = rows.Values.Count(r => r.Tag is GameWindow { Minimized: true });
            counts.Text = $"窗口 {rows.Count}    无响应 {unresponsive}    最小化 {minimized}    勾选 {selected}/10";
            arrange.Enabled = !busy && valid && selected is >= 1 and <= 10;
        }
        void ApplyScan(string path, GameWindow[] windows)
        {
            list.BeginUpdate();
            try
            {
                if (!string.Equals(path, scannedPath, StringComparison.OrdinalIgnoreCase))
                {
                    list.Items.Clear();
                    rows.Clear();
                    scannedPath = path;
                    Note("开始监测所选客户端窗口");
                }
                var current = windows.Select(w => (w.Pid, w.Handle)).ToHashSet();
                foreach (var key in rows.Keys.Where(k => !current.Contains(k)).ToArray())
                {
                    rows[key].Remove();
                    rows.Remove(key);
                    Note($"PID {key.Item1} · 0x{key.Item2:X} 已离开列表");
                }
                foreach (var w in windows)
                {
                    var key = (w.Pid, w.Handle);
                    if (!rows.TryGetValue(key, out var row))
                    {
                        row = new ListViewItem(new[] { w.Pid.ToString(), $"0x{w.Handle:X}", "", "" });
                        rows.Add(key, row);
                        list.Items.Add(row);
                    }
                    if (Equals(row.Tag, w)) continue;
                    string change = row.Tag is null ? "发现" : "更新";
                    row.Tag = w;
                    row.SubItems[2].Text = w.Responding ? "正常" : "无响应";
                    row.SubItems[3].Text = w.Minimized ? "已最小化" : "未最小化";
                    row.ForeColor = w.Responding ? ink : Color.Firebrick;
                    Note($"{change} PID {w.Pid} · 0x{w.Handle:X} · {row.SubItems[2].Text} · {row.SubItems[3].Text}");
                }
            }
            finally { list.EndUpdate(); }
        }
        async Task ScanAsync()
        {
            if (ClosingOrDisposed || busy || paused) return;
            busy = true;
            int version = generation;
            UpdateButtons();
            try
            {
                var snapshot = await Task.Run(() =>
                {
                    var path = PcLauncher.GetPath();
                    if (string.IsNullOrWhiteSpace(path)) throw new InvalidOperationException("请先选择客户端程序");
                    return (path, windows: GameWindows.Scan(path));
                });
                if (ClosingOrDisposed || generation != version) return;
                ApplyScan(snapshot.path, snapshot.windows);
                valid = true;
                lastError = null;
                status.Text = $"每 2.5 秒刷新 · 最近 {DateTime.Now:HH:mm:ss}";
            }
            catch (Exception ex)
            {
                if (ClosingOrDisposed || generation != version) return;
                valid = false;
                status.Text = "扫描失败，列表未更新";
                if (lastError != ex.Message) Note($"扫描失败 · {ex.Message}");
                lastError = ex.Message;
            }
            finally
            {
                busy = false;
                if (!ClosingOrDisposed) UpdateButtons();
            }
        }
        list.ItemCheck += (_, e) =>
        {
            if (ClosingOrDisposed || e.NewValue != CheckState.Checked || list.CheckedItems.Count < 10) return;
            e.NewValue = e.CurrentValue;
            Note("最多勾选 10 个窗口，请先取消部分勾选");
        };
        list.ItemChecked += (_, _) => { if (!ClosingOrDisposed) UpdateButtons(); };
        pause.Click += async (_, _) =>
        {
            paused = !paused;
            generation++;
            timer.Enabled = !paused;
            pause.Text = paused ? "继续刷新" : "暂停刷新";
            status.Text = paused ? "已暂停 · 显示上次快照" : "等待刷新";
            if (!paused) await ScanAsync();
        };
        clientPath.TextChanged += (_, _) =>
        {
            if (ClosingOrDisposed) return;
            generation++;
            valid = false;
            scannedPath = null;
            rows.Clear();
            list.Items.Clear();
            UpdateButtons();
            status.Text = paused ? "已暂停" : "等待刷新";
        };
        arrange.Click += async (_, _) =>
        {
            if (ClosingOrDisposed || busy || !valid || scannedPath is null) return;
            var selected = list.CheckedItems.Cast<ListViewItem>().Select(r => (GameWindow)r.Tag!).ToArray();
            if (selected.Length is 0 or > 10) return;
            var targets = selected.Where(w => w.Responding && !w.Minimized && w.Handle != 0).ToArray();
            if (targets.Length == 0) { Note("没有可排列的正常窗口"); return; }
            var path = scannedPath;
            var area = Screen.FromControl(this).WorkingArea;
            busy = true;
            UpdateButtons();
            try
            {
                int sent = await Task.Run(() => GameWindows.Arrange(path, targets, area));
                if (!ClosingOrDisposed) Note($"排列已派发 {sent} 个，跳过 {selected.Length - sent} 个");
            }
            catch (Exception ex)
            {
                if (!ClosingOrDisposed) Note($"排列失败 · {ex.Message}");
            }
            finally
            {
                busy = false;
                if (!ClosingOrDisposed) UpdateButtons();
            }
        };
        timer.Tick += async (_, _) => await ScanAsync();
        Shown += async (_, _) =>
        {
            if (ClosingOrDisposed) return;
            timer.Start();
            await ScanAsync();
        };
    }
}
