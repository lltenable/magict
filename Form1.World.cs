namespace 魔力脚本;

public partial class Form1
{
    private void InitializeWorld()
    {
        int Px(int n) => LogicalToDeviceUnits(n);
        var ink = Color.FromArgb(32, 54, 76);
        var teal = Color.FromArgb(15, 111, 110);
        var page = new TabPage("角色与地图")
        {
            Name = "worldPage", BackColor = Color.FromArgb(240, 245, 249), Padding = new Padding(Px(5))
        };
        TabControl.TabPages.Add(page);
        components ??= new System.ComponentModel.Container();
        var timer = new System.Windows.Forms.Timer(components) { Interval = 2000 };
        var tips = new ToolTip(components) { AutoPopDelay = 20000 };
        var layout = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 4, ForeColor = ink };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 51));
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 49));
        layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, Font.Height + Px(10)));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, Font.Height + Px(10)));
        page.Controls.Add(layout);

        var bar = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, Margin = Padding.Empty };
        layout.Controls.Add(bar, 0, 0);
        layout.SetColumnSpan(bar, 2);
        Label Line(int column, int row)
        {
            var label = new Label
            {
                Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleLeft, AutoEllipsis = true,
                UseMnemonic = false, Margin = new Padding(3, 0, 3, 0)
            };
            layout.Controls.Add(label, column, row);
            return label;
        }
        void ShowLine(Label line, string text, bool warning = false)
        {
            line.Text = text.ReplaceLineEndings(" ");
            line.ForeColor = warning ? Color.Firebrick : ink;
            tips.SetToolTip(line, line.Text);
        }
        var open = new Button { Text = "选择 JSON", AutoSize = true };
        var source = new Label { AutoSize = true, Anchor = AnchorStyles.Left, ForeColor = teal, Text = "离线快照 · 每 2 秒读取" };
        tips.SetToolTip(source, "以角色更新时间为准。超过 60 秒标为过期，超前 60 秒以上标为异常。");
        bar.Controls.AddRange([open, source]);
        var preview = new ComboBox
        {
            DropDownStyle = ComboBoxStyle.DropDownList, Width = Px(90), Anchor = AnchorStyles.Left,
            AccessibleName = "预览地图"
        };
        preview.Items.AddRange(["地图 9", "地图 31", "地图 35"]);
        preview.SelectedIndex = 2;
        var follow = new CheckBox { Text = "跟随角色", AutoSize = true, Checked = true, Anchor = AnchorStyles.Left };
        var folder = new Button { Text = "地图目录…", AutoSize = true };
        var clear = new Button { Text = "清空路线", AutoSize = true };
        var related = new Button { Name = "worldRelations", Text = "关联资料", AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink };
        tips.SetToolTip(related, "查看当前地图的静态怪物和任务目标，也可切换到没有碰撞图的地图。");
        var algorithm = new ComboBox
        {
            Name = "routeMode", AccessibleName = "寻路算法", DropDownStyle = ComboBoxStyle.DropDownList,
            Width = Px(122), Anchor = AnchorStyles.Left
        };
        algorithm.Items.AddRange(["C#", "原版 JS 优先", "对比 C# / JS"]);
        algorithm.SelectedIndex = 1;
        tips.SetToolTip(algorithm, "仅离线计算。对比时青色实线为 C#，橙色虚线为 JS；悬停下方摘要可查看完整统计。");
        bar.Controls.AddRange([preview, follow, related, folder, algorithm, clear]);
        var snapshotStatus = Line(0, 1);
        var detail = Line(0, 3);
        var mapStatus = Line(1, 1);
        var route = Line(1, 3);
        string Directions() => algorithm.SelectedIndex == 2
            ? "左键选起终点 · 青实线 C# / 橙虚线 JS · 右键清空"
            : "左键选择起点和终点，右键清空路线";
        ShowLine(snapshotStatus, "尚未选择快照，可独立预览地图");
        ShowLine(detail, "快照时间为本地时间，超过 60 秒标为过期");
        ShowLine(route, Directions());
        var list = new ListView
        {
            Dock = DockStyle.Fill, View = View.Details, FullRowSelect = true, MultiSelect = false,
            HideSelection = false, ShowItemToolTips = true, AccessibleName = "本地角色快照"
        };
        list.Columns.Add("角色", Px(92));
        list.Columns.Add("等级", Px(44));
        list.Columns.Add("HP", Px(86));
        list.Columns.Add("地图 · 原始", Px(102));
        list.Columns.Add("时效", Px(58));
        layout.Controls.Add(list, 0, 2);
        var canvas = new WorldCanvas { Dock = DockStyle.Fill, AccessibleName = "地图路线预览" };
        layout.Controls.Add(canvas, 1, 2);
        canvas.Info += text => { if (!ClosingOrDisposed && !page.IsDisposed) ShowLine(route, text); };
        algorithm.SelectedIndexChanged += (_, _) =>
        {
            if (ClosingOrDisposed || algorithm.SelectedIndex < 0) return;
            canvas.SetRouteMode(algorithm.SelectedIndex);
            ShowLine(route, Directions());
        };

        string directory = @"D:\harness工作区\mcgame-ws-probe";
        int[] mapIds = [9, 31, 35];
        int mapId = 35, mapVersion = 0, sourceVersion = 0;
        string? path = null, preferredId = null;
        bool reading = false, updating = false, invalid = false;
        HitGrid? grid = null;
        Point? marker = null;
        RoleSnapshot? selected = null;
        static string Age(RoleSnapshot role)
        {
            double seconds = (DateTimeOffset.UtcNow - role.UpdatedAt).TotalSeconds;
            return seconds > 60 ? "过期" : seconds < -60 ? "异常" : "近期";
        }
        void UpdateMarker()
        {
            if (grid is null) return;
            Point? point = null;
            string message = $"地图 {mapId} · {grid.Width} × {grid.Height}";
            bool warning = false;
            if (selected is { } role && !invalid && role.MapId == mapId)
            {
                if (role.X < 0 || role.Y < 0 || role.X >= grid.Width || role.Y >= grid.Height)
                {
                    message += " · 角色坐标越界";
                    warning = true;
                }
                else
                {
                    point = new Point(role.X, role.Y);
                    message += $" · {role.Name} · {Age(role)}快照";
                    warning = Age(role) != "近期";
                }
            }
            else message += " · 独立预览";
            if (marker != point) canvas.SetPlayer(point);
            marker = point;
            ShowLine(mapStatus, message, warning);
        }
        async Task LoadMapAsync(int id)
        {
            int version = ++mapVersion;
            mapId = id;
            preview.SelectedIndex = Array.IndexOf(mapIds, id);
            grid = null;
            marker = null;
            canvas.SetPlayer(null);
            canvas.SetMap(null);
            ShowLine(route, Directions());
            ShowLine(mapStatus, $"正在读取地图 {id}…");
            string file = Path.Combine(directory, $"hit-{id}.hit");
            tips.SetToolTip(folder, directory);
            try
            {
                var loaded = await Task.Run(() => HitGrid.Load(file));
                if (ClosingOrDisposed || page.IsDisposed || version != mapVersion) return;
                canvas.SetMapSource(loaded, file, id);
                grid = loaded;
                UpdateMarker();
            }
            catch (Exception ex)
            {
                if (!ClosingOrDisposed && !page.IsDisposed && version == mapVersion)
                    ShowLine(mapStatus, $"地图 {id} 无法读取，请选择地图目录 · {ex.Message}", true);
            }
        }
        void LinkRole()
        {
            if (selected is { } role)
            {
                string age = invalid ? "无效来源 · 上次快照" : Age(role);
                ShowLine(detail, $"{age} · {role.UpdatedAt.ToLocalTime():yyyy-MM-dd HH:mm:ss} · {role.Name}", age != "近期");
                if (!invalid && follow.Checked && role.MapId != mapId)
                {
                    _ = LoadMapAsync(role.MapId);
                    return;
                }
            }
            else ShowLine(detail, "未选中角色 · 可手选地图独立预览");
            UpdateMarker();
        }
        void ApplyRoles(RoleSnapshot[] roles)
        {
            updating = true;
            list.BeginUpdate();
            try
            {
                var old = list.Items.Cast<ListViewItem>().Select(i => ((RoleSnapshot)i.Tag!).Id);
                bool rebuild = !old.SequenceEqual(roles.Select(r => r.Id), StringComparer.OrdinalIgnoreCase);
                if (rebuild)
                {
                    list.Items.Clear();
                    foreach (var r in roles)
                        list.Items.Add(new ListViewItem(new[] { r.Name, "", "", "", "" }));
                }
                selected = roles.FirstOrDefault(r => string.Equals(r.Id, preferredId, StringComparison.OrdinalIgnoreCase)) ?? roles.FirstOrDefault();
                if (selected is not null) preferredId = selected.Id;
                for (int i = 0; i < roles.Length; i++)
                {
                    var role = roles[i];
                    var item = list.Items[i];
                    string age = Age(role);
                    if (Equals(item.Tag, role) && item.SubItems[4].Text == age) continue;
                    item.Tag = role;
                    item.Text = role.Name;
                    item.SubItems[1].Text = role.Level.ToString();
                    item.SubItems[2].Text = $"{role.Hp}/{role.MaxHp}";
                    item.SubItems[3].Text = $"{role.MapId} · {role.X},{role.Y}";
                    item.SubItems[4].Text = age;
                    item.ForeColor = age == "近期" ? ink : Color.Firebrick;
                    item.ToolTipText = $"{role.Name} · 等级 {role.Level} · HP {role.Hp}/{role.MaxHp} · 地图 {role.MapId}\n" +
                        $"原始 → 游戏候选÷10（未证实）：{WorldCanvas.Coordinates(new Point(role.X, role.Y))}\n" +
                        $"{role.UpdatedAt.ToLocalTime():yyyy-MM-dd HH:mm:ss} · {age}";
                    item.Selected = role.Id == preferredId;
                }
            }
            finally
            {
                list.EndUpdate();
                updating = false;
            }
            LinkRole();
        }
        async Task RefreshAsync()
        {
            if (ClosingOrDisposed || reading || path is not { } file) return;
            int version = sourceVersion;
            reading = true;
            try
            {
                var roles = await Task.Run(() => SnapshotReader.Load(file));
                if (ClosingOrDisposed || version != sourceVersion) return;
                invalid = false;
                ApplyRoles(roles);
                ShowLine(snapshotStatus, $"{roles.Length} 个角色 · {DateTime.Now:HH:mm:ss} 读取 · {Path.GetFileName(file)}");
                tips.SetToolTip(snapshotStatus, file);
            }
            catch (Exception ex)
            {
                if (ClosingOrDisposed || version != sourceVersion) return;
                invalid = true;
                ShowLine(snapshotStatus, $"快照无效 · {Path.GetFileName(file)} · {ex.Message}", true);
                foreach (ListViewItem item in list.Items)
                {
                    item.SubItems[3].Text = "—";
                    item.SubItems[4].Text = "失效";
                    item.ToolTipText = "来源无效，仅保留上次成功读取的数据";
                    item.ForeColor = Color.Firebrick;
                }
                LinkRole();
            }
            finally { reading = false; }
        }
        list.SelectedIndexChanged += (_, _) =>
        {
            if (updating || ClosingOrDisposed) return;
            if (list.SelectedItems.Count == 0)
            {
                selected = null;
                LinkRole();
                return;
            }
            selected = (RoleSnapshot)list.SelectedItems[0].Tag!;
            preferredId = selected.Id;
            if (follow.Checked) LinkRole(); else follow.Checked = true;
        };
        follow.CheckedChanged += (_, _) => { if (!ClosingOrDisposed) LinkRole(); };
        preview.SelectionChangeCommitted += async (_, _) =>
        {
            follow.Checked = false;
            await LoadMapAsync(mapIds[preview.SelectedIndex]);
        };
        clear.Click += (_, _) => { canvas.ClearRoute(); ShowLine(route, Directions()); };
        related.Click += (_, _) => ShowMapRelations(mapId);
        folder.Click += async (_, _) =>
        {
            using var picker = new FolderBrowserDialog { Description = "选择包含 hit-地图编号.hit 的目录", ShowNewFolderButton = false };
            if (picker.ShowDialog(this) != DialogResult.OK || ClosingOrDisposed) return;
            directory = picker.SelectedPath;
            await LoadMapAsync(mapId);
        };
        open.Click += async (_, _) =>
        {
            using var picker = new OpenFileDialog { Filter = "角色快照 (*.json)|*.json", RestoreDirectory = true };
            if (picker.ShowDialog(this) != DialogResult.OK || ClosingOrDisposed) return;
            path = picker.FileName;
            sourceVersion++;
            ApplyRoles([]);
            ShowLine(snapshotStatus, "正在读取本地快照…");
            timer.Start();
            await RefreshAsync();
        };
        timer.Tick += async (_, _) => await RefreshAsync();
        Shown += async (_, _) => { if (!ClosingOrDisposed) await LoadMapAsync(mapId); };
    }
}
